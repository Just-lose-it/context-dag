"""Native LLMCompiler Planner/TaskFetchingUnit/join/replanning on observed history."""
import asyncio
from pathlib import Path
import json
import itertools
import re
from common import BudgetExceeded, write
from native import load_compiler
from method_prompts import compiler_prompts, organize_compiler_prompt, COMPILER_CONTRACT


class CompilerStrategy:
    def __init__(self, client, config, output):
        self.client, self.config, self.output = client, config, Path(output)
        self.world = None
        self.compiler = None
        self.scratchpad = ''
        self.last_joinner = []
        self.planning_rounds = 0
        self.decision_index = 0

    def decide(self, history, task_type, index):
        return asyncio.run(self._decide(history, task_type, index))

    async def _decide(self, history, task_type, index):
        self.decision_index = index
        if self.compiler is not None:
            query = COMPILER_CONTRACT + '\n\nCurrent observed history:\n' + history
            thought, answer, is_replan = await self.compiler.join(
                query, agent_scratchpad=self.scratchpad, is_final=False)
            self.client.check()
            write(self.output / 'llmcompiler' / f'decision_{index:03d}' / 'continuation.json',
                  {'mode': 'native_joinner_continuation', 'replanning_requested': is_replan})
            if is_replan:
                self.planning_rounds = 0
                from branch_support.session import RESOURCE_LIMIT
                self.tool_slots = asyncio.Semaphore(RESOURCE_LIMIT)
                answer = await self.compiler.arun(query + '\n\nReplanning requested: ' + thought)
            return self._submission(answer)
        native = load_compiler()
        from langchain.chat_models.base import BaseChatModel
        from langchain.pydantic_v1 import PrivateAttr
        from langchain.schema import AIMessage, ChatGeneration, ChatResult
        from src.llm_compiler.constants import END_OF_PLAN
        from src.tools.base import Tool
        from src.utils.logger_utils import enable_logging
        client, config = self.client, self.config
        output = self.output
        out = output / 'llmcompiler' / f'decision_{index:03d}'
        planner_examples, joinner, records = compiler_prompts(task_type, config)
        write(out / 'examples.json', records)
        last_joinner = self.last_joinner
        tool_ids = itertools.count(1)
        world = self.world
        from branch_support.session import RESOURCE_LIMIT
        self.tool_slots = asyncio.Semaphore(RESOURCE_LIMIT)

        class EndpointChat(BaseChatModel):
            _client = PrivateAttr()

            def __init__(self):
                super().__init__()
                self._client = client

            @property
            def _llm_type(self):
                return 'shared-paratera-webshop'

            def invoke_native(self, messages, stop, role):
                if role == 'planner':
                    self_strategy.planning_rounds += 1
                client.budget_details = {'planning_rounds_remaining': max(0, config['llmcompiler']['max_replans'] - self_strategy.planning_rounds)}
                roles = {'human': 'user', 'ai': 'assistant', 'system': 'system'}
                wire = [{'role': roles[m.type], 'content': m.content} for m in messages]
                text = self._client.request(wire, stop=stop, role='compiler_' + role)
                if role == 'joinner':
                    last_joinner.append(text)
                return text

            def _generate(self, messages, stop=None, run_manager=None, **kwargs):
                return ChatResult(generations=[ChatGeneration(message=AIMessage(
                    content=self.invoke_native(messages, stop, 'joinner')))])

            async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
                return await asyncio.to_thread(self._generate, messages, stop, run_manager, **kwargs)

            async def _call_async(self, messages, callbacks=None, stop=None, **kwargs):
                return AIMessage(content=await asyncio.to_thread(self.invoke_native, messages, stop, 'planner'))

        async def execute_tool(name, *arguments):
            from branch_support.session import HelperScope
            scope = HelperScope(world, f'compiler:{self.decision_index}:tool:{next(tool_ids)}')
            observations = []
            try:
                client.analysis_call()
                if name == 'search':
                    if len(arguments) != 1 or not isinstance(arguments[0], str):
                        raise ValueError('search requires a query string')
                    query = arguments[0]
                    item = None
                else:
                    if len(arguments) != 2 or type(arguments[1]) is not int:
                        raise ValueError('explore requires a search result and a zero-based item index')
                    listing = json.loads(arguments[0])
                    query = listing['query']
                    if not 0 <= arguments[1] < len(listing['items']):
                        return json.dumps({'authoritative': False, 'executed': False,
                                           'error': 'no_item_at_index'})
                    item = listing['items'][arguments[1]]

                def execute():
                    def step(command):
                        feedback = scope.call('explore', {'command': command})
                        observations.append(feedback)
                        return feedback

                    # Use public feedback to navigate; never read simulator internals.
                    current = world.observation
                    if current == 'Invalid action!':
                        current = next((r['observation'] for r in reversed(world.records)
                                        if r['observation'] != 'Invalid action!'), world.initial_observation)
                    if item is None:
                        recorded = next((r for r in reversed(world.records)
                                         if r['command'] == 'search[' + query + ']'
                                         and r['observation'] != 'Invalid action!'), None)
                        if recorded and current == recorded['observation']:
                            return {'query': query, 'items': re.findall(r'\[([A-Z0-9]{10})\]', current),
                                    'authoritative': False, 'observations': [recorded]}
                    same_listing = item is not None and current == listing['observations'][-1].get(
                        'latest_observation', listing['observations'][-1].get('observation'))
                    commands = [] if same_listing else (
                        ([] if '[Search]' in current else ['click[Back to Search]']) + ['search[' + query + ']'])
                    if item is not None:
                        commands.append('click[' + item + ']')
                    for command in commands:
                        feedback = step(command)
                        if not feedback.get('executed') or feedback.get('latest_observation') == 'Invalid action!':
                            return {'query': query, 'items': [], 'authoritative': False,
                                    'observations': observations, 'error': feedback.get('error', 'invalid_action')}
                    page = feedback['latest_observation']
                    if item is None:
                        return {'query': query, 'items': re.findall(r'\[([A-Z0-9]{10})\]', page),
                                'authoritative': False, 'observations': observations}
                    for section in ('Description', 'Attributes', 'Features'):
                        if '[' + section + ']' not in page:
                            continue
                        for command in ('click[' + section + ']', 'click[< Prev]'):
                            feedback = step(command)
                            if not feedback.get('executed') or feedback.get('latest_observation') == 'Invalid action!':
                                return {'item': item, 'authoritative': False, 'observations': observations,
                                        'error': feedback.get('error', 'invalid_action')}
                    return {'item': item, 'authoritative': False, 'observations': observations}

                return json.dumps(await asyncio.to_thread(execute), ensure_ascii=False)
            except (ValueError, KeyError, TypeError) as exc:
                return json.dumps({'error_type': type(exc).__name__, 'executed': False,
                                   'authoritative': False, 'observations': observations})
            except Exception as exc:
                # Native scheduler must finish its event; the shared fatal check
                # then fails the episode before any subsequent model/env action.
                client.fatal = exc
                return json.dumps({'error_type': type(exc).__name__, 'executed': False})
            finally:
                try:
                    await asyncio.to_thread(scope.close)
                except Exception as exc:
                    # Return to the native scheduler so its task event is set;
                    # the next client/host check raises the original failure.
                    client.fatal = client.fatal or exc

        async def search(*arguments):
            async with self.tool_slots:
                return await execute_tool('search', *arguments)

        async def explore(*arguments):
            async with self.tool_slots:
                return await execute_tool('explore', *arguments)

        tools = [Tool(name='search', func=search, description=(
            'search(query: str) -> str: Send the query to WebShop in a private copy and return '
            'a JSON search result with query, up to ten item IDs, and the actual listing observations. '
            'Repeating the same search does not provide new information.'),
            stringify_rule=lambda args: 'search(' + repr(args[0]) + ')'),
            Tool(name='explore', func=explore, description=(
            'explore(search_result: str, item_index: int) -> str: Inspect one zero-based item from '
            'the search JSON (use native $id dependency). In an independent private copy, open '
            'the item detail page and its visible Description, Attributes, and Features links; '
            'return actual observations including available options and price. Calls for different '
            'items can run concurrently. Never buys or transfers private selections. '
            'Search-results pagination actions click[Next >] and click[< Prev] are unavailable.'),
            stringify_rule=lambda args: 'explore(' + repr(args[0]) + ', ' + repr(args[1]) + ')')]
        self_strategy = self
        llm = EndpointChat()
        enable_logging(False)
        class EpisodeCompiler(native.LLMCompiler):
            async def join(compiler_self, input_query, agent_scratchpad, is_final):
                self.scratchpad = agent_scratchpad
                return await super().join(input_query, agent_scratchpad, is_final)

        compiler = self.compiler = EpisodeCompiler(tools=tools, planner_llm=llm,
            planner_example_prompt=planner_examples, planner_example_prompt_replan=planner_examples,
            planner_stop=[END_OF_PLAN], planner_stream=config['llmcompiler']['planner_stream'],
            agent_llm=llm, joinner_prompt=joinner, joinner_prompt_final=joinner,
            max_replans=config['llmcompiler']['max_replans'], benchmark=False)
        compiler.planner.system_prompt = organize_compiler_prompt(compiler.planner.system_prompt, planner_examples)
        compiler.planner.system_prompt_replan = organize_compiler_prompt(compiler.planner.system_prompt_replan, planner_examples)
        write(out / 'prompts.json', {'planner': compiler.planner.system_prompt,
              'replanner': compiler.planner.system_prompt_replan, 'joinner': joinner})
        # Context contains all and only observed input, identical to other arms.
        answer = await compiler.arun(COMPILER_CONTRACT + '\n\nCurrent observed history:\n' + history)
        return self._submission(answer)

    def _submission(self, answer):
        self.client.check()
        if not self.last_joinner:
            raise ValueError('Missing native joinner output')
        _, _, is_replan = self.compiler._parse_joinner_output(self.last_joinner[-1])
        if is_replan:
            raise BudgetExceeded('Native replanning limit exhausted; no command submitted')
        # Preserve the complete command after the native joinner has finished.
        submitted = re.search(r'^Action:\s*Finish\((.*)\)\s*$', self.last_joinner[-1], re.MULTILINE)
        if submitted is not None:
            answer = submitted.group(1).strip()
        return {'action': answer, 'thought_suffix': ''}, {'method': 'llmcompiler', 'submitted': answer}
