"""Offline verification of exact replay and interrupted-call recovery."""
import json
import importlib.util
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import checkpoint as c


class ReplayTests(unittest.TestCase):
    def test_short_length_anomaly_distinguished_from_real_truncation(self):
        tools = [{'function': {'name': 'execute_bash'}}]
        choice = {'finish_reason': 'length', 'message': {'tool_calls': [
            {'function': {'name': 'execute_bash', 'arguments': '{"command":"pwd"}'}}]}}
        self.assertTrue(c.short_length_anomaly(choice, tools))
        choice['message']['content'] = 'x' * 3000
        self.assertFalse(c.short_length_anomaly(choice, tools))
        choice['message']['content'] = ''
        choice['message']['tool_calls'][0]['function']['arguments'] = '{"command":'
        self.assertFalse(c.short_length_anomaly(choice, tools))

    def test_historical_policy_replay_identical(self):
        source = c.e.HERE / 'results/source_snapshot/context_optimization/general_dag/runtime.py'
        spec = importlib.util.spec_from_file_location(
            'context_optimization.general_dag._codeqa_frozen_runtime', source)
        frozen_dag = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(frozen_dag)
        # Historical calls must replay the historical implementation, including
        # its original tool schema and single-call finalizer.
        with patch.object(c.e, 'dag', frozen_dag):
            self._replay_saved_policies()

    def _replay_saved_policies(self):
        for item in c.canonical():
            folder = Path(item['folder'])
            old = c.e.read(folder / 'trajectory.json')
            calls = iter(old['requests'])
            observations = iter(c.e.read(p) for p in sorted(folder.glob('observation_*.json')))

            def complete(messages, tools):
                expected = next(calls)
                self.assertEqual(messages, expected['messages'])
                self.assertEqual(tools, expected['tools'])
                return expected['reply']

            def execute(name, args):
                expected = next(observations)
                self.assertEqual(name, expected['tool'])
                self.assertEqual(args, expected['arguments'])
                return expected['observation']

            result = c.e.policy(item['arm'], c.e.task_text(item['case']), complete, execute,
                                c.e.read(c.e.HERE / 'config.json'))
            self.assertEqual(result, old)
            self.assertIsNone(next(calls, None))
            self.assertIsNone(next(observations, None))

    def test_restart_does_not_repeat_model_or_tool(self):
        effects = []
        attempts = []
        interrupted = [False]
        class Box:
            def __init__(self, *args): self.name = 'codeqa-pair-test'
            def start(self): return {'test': True}
            def call(self, *args, **kwargs): return type('Result', (), {'stdout': 'true'})()
            def execute(self, name, args): effects.append(args); return {'stdout': 'ok', 'exit_code': 0}
            def close(self): pass
        class Client:
            def __init__(self, key, config, out): self.out, self.calls = out, []
            def call(self, payload, label):
                attempts.append(label)
                if label == 'call_002' and not interrupted[0]:
                    interrupted[0] = True
                    raise c.Halt('simulated process interruption')
                reply = ({'role': 'assistant', 'content': None, 'tool_calls': [{'id': 'tool1', 'type': 'function',
                    'function': {'name': 'execute_bash', 'arguments': json.dumps({'command': 'echo ok'})}}]}
                    if label == 'call_001' else {'role': 'assistant', 'content': '{"answer":"D","evidence":"fixture"}'})
                response = {'model': 'DeepSeek-V4.1-Flash', 'choices': [{'message': reply, 'finish_reason': 'stop'}],
                            'usage': {'prompt_tokens': 1, 'completion_tokens': 1, 'total_tokens': 2}}
                c.atomic(self.out / (label + '.json'), {'request': payload, 'response': response, 'elapsed_seconds': 0})
                self.calls.append({'label': label, 'model': response['model'], 'usage': response['usage'], 'finish_reason': 'stop'})
                c.atomic(self.out / 'usage.json', self.calls)
                return response['choices'][0]
        with tempfile.TemporaryDirectory() as tmp, patch.object(c, 'NEW', Path(tmp)), \
                patch.object(c.e, 'Sandbox', Box), patch.object(c.e, 'Client', Client), \
                patch.dict(c.os.environ, {'PARATERA_API_KEY': 'offline-fixture'}):
            item = {'case': c.canonical()[1]['case'], 'arm': 'loop'}
            lock = {'config': c.e.read(c.e.HERE / 'config.json'), 'image_id': 'fixture'}
            with self.assertRaises(c.Halt): c.run_arm(item, lock)
            result = c.run_arm(item, lock)
            self.assertEqual(len(effects), 1)
            self.assertEqual(attempts, ['call_001', 'call_002', 'call_002'])
            self.assertEqual(result['model_calls'], 2)
            self.assertEqual(result['environment_calls'], 1)
            self.assertEqual(result['usage']['total_tokens'], 4)


if __name__ == '__main__': unittest.main()
