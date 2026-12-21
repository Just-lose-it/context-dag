"""Offline checks using the real unchanged planner, parser and scheduler."""
import asyncio
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from threading import Barrier
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap import HERE, baseline
import run
from model import EndpointChat, RecordedTransport
from prompts import (COMMON, CONTRACT, PLANNER_EXAMPLES, REPLANNER_EXAMPLES,
                     PLANNER_CONTEXT, EXAMPLE_QUESTION, TASK_REQUIREMENTS,
                     EVIDENCE_REQUIREMENTS, ANSWER_REQUIREMENTS, JOINNER_PROMPT,
                     JOINNER_FINAL_PROMPT, organize_planner_prompt)
from prompts import (OUTPUT_GUIDANCE, OUTPUT_LIMIT, PLANNER_READING_ROUNDS,
                     JOINNER_READING_ROUNDS, JOINNER_REPLAN_EXAMPLE, JOINNER_EXAMPLE)
from context_optimization.experiments.codeqa.rlm.prompt_adapter import (
    build_system_prompt, add_output_guidance, TEMPLATE_PATH)
from repl_tool import ReplResource
from src.llm_compiler.output_parser import LLMCompilerPlanParser
from src.llm_compiler.task_fetching_unit import TaskFetchingUnit
from src.llm_compiler.planner import generate_llm_compiler_prompt
from src.tools.base import Tool
from src.utils.logger_utils import enable_logging


class FakeSandbox:
    def __init__(self):
        self.namespace = {'context': 'configuration: optimizer.name selects the optimizer'}

    def execute_for_node(self, node, tool, args):
        out = io.StringIO()
        namespace = dict(self.namespace)
        namespace['print'] = lambda *values, **kwargs: print(*values, **dict(kwargs, file=out))
        exec(args['code'], namespace)
        return {'output': out.getvalue(), 'raw_trajectory_ref': 'synthetic/' + node}


class ScriptedTransport:
    def __init__(self, responses):
        self.responses = iter(responses)
        self.messages = []

    def call(self, messages, stop=None):
        self.messages.append(messages)
        return next(self.responses)


class AdapterTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        enable_logging(False)

    async def test_real_core_replans_using_observations_without_shared_state(self):
        transport = ScriptedTransport([
            '1. repl("saved = 41; print(context[:13])")\n2. join()',
            'Thought: Need one more computation.\nAction: Replan(Inspect saved state)',
            '1. repl("print(41 + 1); print(\'saved\' in globals())")\n2. join()',
            'Thought: The evidence selects option 1.\nAction: Finish(1)',
        ])
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(FakeSandbox(), run.configuration(), Path(tmp))
            compiler = run.build(transport, resource, run.configuration())
            answer = await asyncio.wait_for(compiler.arun('Synthetic question; choose 0 to 3.'), timeout=10)
            self.assertEqual(answer, '1')
            self.assertEqual(resource.count, 2)
            self.assertEqual(resource.rows[-1]['observation']['output'], '42\nFalse\n')
            self.assertNotEqual(resource.rows[0]['node'], resource.rows[1]['node'])
            self.assertEqual(len(transport.messages), 4)
            self.assertIn('Previous Plan:', transport.messages[2][-1]['content'])
            self.assertIn('configuration', transport.messages[2][-1]['content'])

    async def test_upstream_scheduler_runs_independent_tools_concurrently(self):
        entered = set()
        barrier = asyncio.Event()
        async def probe(value):
            entered.add(value)
            if len(entered) == 2:
                barrier.set()
            await asyncio.wait_for(barrier.wait(), timeout=2)
            return value
        parser = LLMCompilerPlanParser([Tool('probe', probe, 'probe(value: str) -> str')])
        tasks = parser.parse('1. probe("left")\n2. probe("right")\n3. join()')
        unit = TaskFetchingUnit()
        unit.set_tasks(tasks)
        await asyncio.wait_for(unit.schedule(), timeout=3)
        self.assertEqual(entered, {'left', 'right'})
        self.assertEqual(set(tasks[3].dependencies), {1, 2})

    async def test_repl_resource_does_not_serialize_independent_tasks(self):
        barrier = Barrier(2, timeout=2)
        class ParallelSandbox:
            def execute_for_node(self, node, tool, args):
                barrier.wait()
                return {'output': node, 'raw_trajectory_ref': node}
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(ParallelSandbox(), run.configuration(), Path(tmp))
            tasks = LLMCompilerPlanParser([resource.tool()]).parse('1. repl("left")\n2. repl("right")\n3. join()')
            unit = TaskFetchingUnit()
            unit.set_tasks(tasks)
            await asyncio.wait_for(unit.schedule(), 4)
            self.assertEqual(resource.peak_active, 2)
            self.assertEqual({row['node'] for row in resource.rows}, {'A', 'B'})
            self.assertFalse(resource.fatal)

    async def test_native_dependency_substitution_between_isolated_repls(self):
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(FakeSandbox(), run.configuration(), Path(tmp))
            parser = LLMCompilerPlanParser([resource.tool()])
            tasks = parser.parse('1. repl("saved = 7; print(saved)")\n'
                                 '2. repl("prior = $1; print(int(prior[\'output\']) + 1); print(\'saved\' in globals())")\n3. join()')
            unit = TaskFetchingUnit()
            unit.set_tasks(tasks)
            await asyncio.wait_for(unit.schedule(), timeout=3)
            self.assertEqual(tasks[2].dependencies, [1])
            self.assertEqual(resource.rows[-1]['observation']['output'], '8\nFalse\n')

    def test_shared_wording_and_all_tasks_are_exact_and_upstream_unmodified(self):
        checks = run.verify_sources()
        self.assertEqual(run.configuration()['max_replans'], run.configuration()['max_model_calls'] // 2)
        self.assertEqual(checks['tasks_verified'], 50)
        for block in CONTRACT['shared_blocks']:
            self.assertIn(block, COMMON)
        self.assertEqual(CONTRACT['final_format_correction'], baseline().FINAL_FORMAT_CORRECTION)

    def test_bounded_output_guidance_is_identical_across_current_methods(self):
        from bootstrap import PROJECT
        core = PROJECT / 'context_optimization'
        from context_optimization.general_dag_mend.prompts import WORKER_PROMPT
        ordinary = (core / 'ordinary_loop/worker_prompt.txt').read_text(encoding='utf-8')
        for prompt in (ordinary, WORKER_PROMPT, PLANNER_CONTEXT, build_system_prompt('synthetic')):
            self.assertEqual(prompt.count(OUTPUT_GUIDANCE), 1)
        published = TEMPLATE_PATH.read_text(encoding='utf-8')
        self.assertEqual(add_output_guidance(published).replace('\n\n' + OUTPUT_GUIDANCE, '', 1), published)
        self.assertIn('str with 9 total characters', build_system_prompt('synthetic'))
        self.assertEqual(ordinary.replace(OUTPUT_GUIDANCE + '\n\n', '', 1),
                         (baseline().HERE / 'single_prompt.txt').read_text(encoding='utf-8'))

    def test_examples_follow_task_before_evidence_and_native_rules_are_unchanged(self):
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(FakeSandbox(), run.configuration(), Path(tmp))
            for replanning, examples in ((False, PLANNER_EXAMPLES), (True, REPLANNER_EXAMPLES)):
                original = generate_llm_compiler_prompt([resource.tool()], examples, replanning)
                actual = organize_planner_prompt(original, examples)
                marker = 'Here are some examples:\n\n'
                native_prefix = original.split(marker)[0]
                self.assertTrue(actual.startswith(native_prefix))
                self.assertLess(actual.index(TASK_REQUIREMENTS), actual.index(EXAMPLE_QUESTION))
                self.assertLess(actual.index(EXAMPLE_QUESTION), actual.index(EVIDENCE_REQUIREMENTS))
                self.assertIn(paragraph_start := 'The REPL environment is initialized with:', actual.split(marker)[0])
                self.assertNotIn(paragraph_start, actual.split(marker)[1])
                self.assertTrue(actual.split(marker)[1].startswith(EXAMPLE_QUESTION))
            self.assertLess(JOINNER_PROMPT.index(TASK_REQUIREMENTS), JOINNER_PROMPT.index(EXAMPLE_QUESTION))
            self.assertLess(JOINNER_PROMPT.index(EXAMPLE_QUESTION), JOINNER_PROMPT.index(EVIDENCE_REQUIREMENTS))
            self.assertNotIn('The REPL environment is initialized with:', JOINNER_PROMPT)
            self.assertNotIn('Within this single loop', PLANNER_CONTEXT)

    async def test_optimizer_example_parses_and_reads_the_shared_evidence(self):
        sandbox = FakeSandbox()
        sandbox.namespace['context'] = ('# config.py\ncfg.optimizer.name = args.optimizer\n'
                                        '# optim.py\nreturn OPTIMIZERS[cfg.optimizer.name](params)\n')
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(sandbox, run.configuration(), Path(tmp))
            tasks = LLMCompilerPlanParser([resource.tool()]).parse(PLANNER_EXAMPLES)
            unit = TaskFetchingUnit()
            unit.set_tasks(tasks)
            await asyncio.wait_for(unit.schedule(), timeout=3)
            self.assertEqual(resource.count, 3)
            outputs = ''.join(row['observation']['output'] for row in resource.rows)
            self.assertIn('cfg.optimizer.name = args.optimizer', outputs)
            self.assertIn('return OPTIMIZERS[cfg.optimizer.name](params)', outputs)

    def test_reading_round_instructions_and_examples_are_in_their_role_sections(self):
        self.assertLess(PLANNER_CONTEXT.index(PLANNER_READING_ROUNDS), PLANNER_CONTEXT.index(TASK_REQUIREMENTS))
        self.assertLess(JOINNER_PROMPT.index(OUTPUT_LIMIT), JOINNER_PROMPT.index(TASK_REQUIREMENTS))
        self.assertLess(JOINNER_PROMPT.index(JOINNER_READING_ROUNDS), JOINNER_PROMPT.index(TASK_REQUIREMENTS))
        self.assertLess(JOINNER_PROMPT.index(TASK_REQUIREMENTS), JOINNER_PROMPT.index(JOINNER_REPLAN_EXAMPLE))
        self.assertLess(JOINNER_PROMPT.index(JOINNER_REPLAN_EXAMPLE), JOINNER_PROMPT.index(JOINNER_EXAMPLE))
        self.assertLess(JOINNER_PROMPT.index(JOINNER_EXAMPLE), JOINNER_PROMPT.index(EVIDENCE_REQUIREMENTS))
        with tempfile.TemporaryDirectory() as tmp:
            description = ReplResource(FakeSandbox(), run.configuration(), Path(tmp)).tool().description
            self.assertNotIn('persistent RLM REPL', description)
            self.assertNotIn('Variables persist within this node', description)
            self.assertIn('full source is the str variable context', description)
            self.assertIn('imports and variables do not persist between calls', description)
            self.assertIn('Model-call helpers are not available.', description)

    async def test_supplied_replan_example_runs_through_unchanged_core(self):
        sandbox = FakeSandbox()
        sandbox.namespace['context'] = ('def build_optimizer(cfg):\n'
            'cfg.optimizer.name = args.optimizer\nreturn OPTIMIZERS[cfg.optimizer.name](params)\n')
        first_call = JOINNER_REPLAN_EXAMPLE.splitlines()[1]
        transport = ScriptedTransport([
            '1. ' + first_call + '\n2. join()',
            'Thought:' + JOINNER_REPLAN_EXAMPLE.rsplit('Thought:', 1)[1],
            REPLANNER_EXAMPLES.split('Current Plan:\n\n', 1)[1],
            'Thought:' + JOINNER_EXAMPLE.rsplit('Thought:', 1)[1],
        ])
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(sandbox, run.configuration(), Path(tmp))
            answer = await asyncio.wait_for(run.build(transport, resource, run.configuration()).arun('Synthetic optimizer question'), 5)
            self.assertEqual(answer, '0')
            self.assertEqual(resource.count, 4)
            self.assertIn('def build_optimizer(cfg):', transport.messages[2][-1]['content'])
            self.assertIn('Previous Plan:', transport.messages[2][-1]['content'])

    def test_exhausted_replan_cannot_be_coerced_into_a_digit(self):
        with self.assertRaises(baseline().BudgetExceeded):
            run.check_native_completion('Thought: Missing evidence.\nAction: Replan(Read the factory)')
        with self.assertRaises(ValueError):
            run.check_native_completion('No control action')
        run.check_native_completion('Thought: Verified.\nAction: Finish(0)')
        self.assertEqual(JOINNER_PROMPT, JOINNER_FINAL_PROMPT)
        self.assertNotIn('last permitted planning round', JOINNER_FINAL_PROMPT)

    def test_model_payload_uses_native_text_and_common_sampling(self):
        captured = []
        class Opener:
            def open(self, request, timeout):
                captured.append(json.loads(request.data))
                return io.StringIO(json.dumps({'choices': [{'finish_reason': 'stop',
                    'message': {'content': 'Thought: verified.\nAction: Finish(2)'}}],
                    'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}))
        with tempfile.TemporaryDirectory() as tmp:
            transport = RecordedTransport(run.configuration(), 'fake-key', Path(tmp))
            with patch('urllib.request.build_opener', return_value=Opener()):
                response = transport.call([{'role': 'user', 'content': 'synthetic'}], stop=['<END_OF_PLAN>'])
            self.assertIn('Finish(2)', response)
            self.assertNotIn('response_format', captured[0])
            self.assertEqual(captured[0]['temperature'], CONTRACT['config']['temperature'])
            self.assertEqual(captured[0]['thinking'], CONTRACT['config']['thinking'])
            self.assertEqual(captured[0]['stop'], ['<END_OF_PLAN>'])
            self.assertNotIn('fake-key', next((Path(tmp) / 'provider').glob('*.json')).read_text())

    def test_model_and_environment_budgets_do_not_reset_per_round(self):
        config = run.configuration()
        config.update(max_model_calls=0, max_environment_calls=0)
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(FakeSandbox(), config, Path(tmp))
            self.assertFalse(json.loads(resource.execute('print(1)'))['executed'])
            transport = RecordedTransport(config, 'fake-key', Path(tmp))
            with patch('urllib.request.build_opener') as network:
                with self.assertRaises(baseline().BudgetExceeded):
                    transport.call([])
                network.assert_not_called()


if __name__ == '__main__':
    unittest.main()
