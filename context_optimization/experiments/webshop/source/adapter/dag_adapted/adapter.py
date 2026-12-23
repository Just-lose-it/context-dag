"""WebShop bridge for the frozen question-handoff DAG; no I/O on import."""
from copy import deepcopy
import importlib.util
import json
from pathlib import Path
from threading import RLock
import time
import urllib.request
from jsonschema.exceptions import ValidationError
from core.runtime import build, BudgetExceeded
from core.request_contract import tool_call_options, decode_reply
from core.tool_definition import function_tool
from examples import task_examples
from exploration import Exploration

HERE = Path(__file__).resolve().parent
_budget_spec = importlib.util.spec_from_file_location('webshop_shared_budget', HERE.parent / 'adapted/common.py')
_budget_module = importlib.util.module_from_spec(_budget_spec)
_budget_spec.loader.exec_module(_budget_module)


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def configuration():
    # Shared settings are read directly, not maintained as a divergent copy.
    shared = json.loads((HERE.parent / 'adapted/config.json').read_text(encoding='utf-8'))
    graph = json.loads((HERE / 'dag_config.json').read_text(encoding='utf-8'))
    return {**shared, 'dag': graph}


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError('API redirects are disabled')


class Model:
    def __init__(self, config, key, output, opener=None):
        if config['base_url'] != 'https://llmapi.paratera.com/v1' or not key:
            raise ValueError('Expected configured Paratera endpoint and credential')
        self.config, self.key, self.output = config, key, Path(output)
        self.method = 'dag'
        self.count, self.lock = 0, RLock()
        self.fatal = None
        self.records = []
        self.opener = opener or urllib.request.build_opener(NoRedirect)

    def __call__(self, messages, tools):
        while True:
            with self.lock:
                if self.fatal is not None:
                    raise self.fatal
                if self.count >= self.config['max_model_calls']:
                    raise BudgetExceeded('Global model-call budget exhausted')
                self.count += 1
                number = self.count
                payload = {k: deepcopy(self.config[k]) for k in ('model', 'thinking', 'max_tokens')}
                payload.update(temperature=self.config['react']['temperature'], top_p=self.config['react']['top_p'],
                               messages=_budget_module.budget_messages(self, messages), **tool_call_options(tools))
            request = urllib.request.Request(self.config['base_url'] + '/chat/completions',
                data=json.dumps(payload).encode('utf-8'), headers={
                    'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.key})
            started = time.perf_counter()
            try:
                with self.opener.open(request, timeout=self.config['timeout_seconds']) as response:
                    response = json.load(response)
            except Exception as exc:
                with self.lock:
                    self.fatal = exc
                write(self.output / 'provider' / f'{number:04d}_error.json',
                      {'request': payload, 'error_type': type(exc).__name__})
                raise
            write(self.output / 'provider' / f'{number:04d}.json', {'request': payload,
                  'response': response, 'elapsed_seconds': time.perf_counter() - started})
            with self.lock:
                self.records.append(response)
            try:
                choice = response['choices'][0]
                if choice.get('finish_reason') not in ('stop', 'tool_calls'):
                    raise ValueError('Incomplete/invalid response; no actions executed')
                content = choice['message'].get('content')
                if not choice['message'].get('tool_calls') and (not isinstance(content, str) or not content.strip()):
                    raise ValueError('Incomplete/invalid response; no actions executed')
                for call in choice['message'].get('tool_calls') or []:
                    function = call['function']
                    if not all(isinstance(item, str) for item in (call['id'], function['name'], function['arguments'])):
                        raise ValueError('Tool calls require string IDs, names and serialized arguments')
                return decode_reply(choice, tools, f'call_{number:04d}')
            except (ValueError, KeyError, IndexError, TypeError, AttributeError, ValidationError) as exc:
                write(self.output / 'provider' / f'{number:04d}_error.json',
                      {'request': payload, 'error_type': type(exc).__name__,
                       'recoverable': True, 'action_executed': False})
                messages = _budget_module.response_feedback(payload['messages'], response, exc)

    def usage(self):
        with self.lock:
            usage = {key: sum(_budget_module.response_usage(row).get(key, 0) or 0 for row in self.records)
                     for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
            usage['requests_without_reported_usage'] = self.count - sum(bool(_budget_module.response_usage(row)) for row in self.records)
            return usage


def environment_tools():
    return [function_tool('observe', 'Read the latest public observation and recorded actions, without advancing the environment.', {}, []),
            function_tool('act', 'Finalizer only: execute one command in the REAL task environment against its current revision. Serialized per action. Search-results pagination actions click[Next >] and click[< Prev] are unavailable.',
                {'command': {'type': 'string'}, 'expected_revision': {'type': 'integer', 'minimum': 0}},
                ['command', 'expected_revision']),
            function_tool('explore', 'Try one command in your own exploration copy. First call automatically copies the current real state; later calls continue that copy. Never changes the real environment.',
                {'command': {'type': 'string'}}, ['command'])]


class World:
    def __init__(self, env, observation, task_type, config, output, exploration_factory=None):
        self.env, self.config, self.output = env, config, Path(output)
        self.observation, self.revision, self.owner = observation, 0, None
        self.won, self.done, self.calls = False, False, 0
        self.score = 0.0
        self.records, self.last_seen, self.lock = [], {}, RLock()
        self.task_examples = task_examples(task_type)
        self.initial_observation = observation
        self.fatal = None
        self.exploration_calls, self.replay_calls = 0, 0
        self.exploration = Exploration(self, exploration_factory)

    @staticmethod
    def command(command):
        if not isinstance(command, str) or not command.strip() or '\n' in command or command.startswith('think:'):
            return None
        import re
        return command.strip() if re.fullmatch(r'(?:search|click)\[[^\r\n]+\]', command.strip()) else None

    def reserve_exploration(self, counter):
        with self.lock:
            if self.calls + self.exploration_calls + self.replay_calls >= self.config['max_environment_calls']:
                return False
            setattr(self, counter, getattr(self, counter) + 1)
            return True

    def public_state(self):
        with self.lock:
            return {'environment': 'real', 'authoritative': True,
                    'state_revision': self.revision, 'execution_owner': self.owner,
                    'latest_observation': self.observation, 'won': self.won, 'done': self.done, 'score': self.score}

    def for_node(self, node, name, args):
        with self.lock:
            if self.fatal is not None:
                raise self.fatal
            model_error = getattr(getattr(self, 'complete', None), 'fatal', None)
            if model_error is not None:
                raise model_error
        if (name in ('observe', 'act') and node != 'finalizer') or (name == 'explore' and node == 'finalizer'):
            return {**self.public_state(), 'executed': False, 'error': 'tool_not_available_for_role'}
        if name == 'explore':
            try:
                return self.exploration.for_node(node, name, args)
            except Exception as exc:
                with self.lock:
                    self.fatal = exc
                raise
        with self.lock:
            state = self.public_state()
            if name == 'observe':
                since = self.last_seen.get(node, 0)
                self.last_seen[node] = len(self.records)
                return {**state, 'records_since_last_observe': deepcopy(self.records[since:]), 'executed': False}
            if name != 'act':
                raise ValueError('Unknown environment tool')
            if self.done or self.won:
                return {**state, 'executed': False, 'error': 'episode_finished'}
            if args.get('expected_revision') != self.revision or type(args.get('expected_revision')) is not int:
                return {**state, 'executed': False, 'error': 'stale_revision'}
            if (self.calls >= self.config['max_decisions'] or
                self.calls + self.exploration_calls + self.replay_calls >= self.config['max_environment_calls']):
                return {**state, 'executed': False, 'error': 'environment_budget_exhausted'}
            command = self.command(args.get('command'))
            if command is None:
                return {**state, 'executed': False, 'error': 'one_environment_command_required'}
            self.owner = node
            self.calls += 1
            try:
                obs, reward, done, info = self.env.step([command])
                self.revision += 1
                self.observation, self.won, self.done = obs[0], bool(info['won'][0]), bool(done[0])
                self.score = float(reward[0]) if self.done else 0.0
                record = {'environment': 'real', 'authoritative': True,
                          'node': node, 'command': command, 'state_revision': self.revision,
                          'observation': self.observation, 'reward': reward[0], 'won': self.won, 'done': self.done}
                self.records.append(record)
                write(self.output / 'environment.json', self.records)
            except Exception as exc:
                self.fatal = exc
                raise
            finally:
                self.owner = None
            return {**self.public_state(), 'executed': True, 'command': command}

    def close_node(self, node):
        self.exploration.close_node(node)
        with self.lock:
            if self.owner == node:
                self.owner = None


def run_episode(env, complete, task_type, initial_observation, config, output, exploration_factory=None):
    world = World(env, initial_observation, task_type, config, output, exploration_factory)
    world.complete = complete
    complete.world = world
    module = build(environment_tools(), world)
    trace = []
    graph = config['dag']
    result = {'method': 'question_handoff_dag', 'success': False}
    try:
        answer = module.run(initial_observation, complete, trace=trace,
            max_nodes=graph['max_nodes'], max_turns=graph['finalizer_turn_limit'],
            max_workers=graph['max_workers'], max_model_calls=config['max_model_calls'],
            worker_turn_limit=graph['worker_turn_limit'])
        result.update(status='success' if world.won else 'environment_terminated' if world.done else 'unfinished', finalizer_text=answer)
    except Exception as exc:
        result.update(status='success' if world.won else 'failed', error_type=type(exc).__name__)
    finally:
        world.exploration.close()
    result.update(success=world.won, score=world.score, real_environment_calls=world.calls,
                  exploration_environment_calls=world.exploration_calls, replay_environment_calls=world.replay_calls,
                  environment_calls=world.calls + world.exploration_calls + world.replay_calls,
                  model_calls=getattr(complete, 'count', None),
                  usage=complete.usage() if hasattr(complete, 'usage') else {})
    write(Path(output) / 'dag_trace.json', trace)
    write(Path(output) / 'result.json', result)
    return result
