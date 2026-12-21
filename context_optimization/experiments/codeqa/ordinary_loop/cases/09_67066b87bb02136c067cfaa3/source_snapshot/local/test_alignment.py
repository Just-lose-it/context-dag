import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).parent))
import run


class AlignmentTests(unittest.TestCase):
    def test_dag_context_metadata_uses_same_text_and_message_position(self):
        requests = []
        def model(messages, tools):
            requests.append(run.deepcopy(messages))
            return {'content': '1'}
        metadata = {'context_type': 'str', 'context_total_length': 123, 'context_lengths': [123]}
        run.single('original question', model, None, 2, context_metadata=metadata)
        self.assertEqual([m['role'] for m in requests[0]], ['system', 'user', 'user'])
        self.assertEqual(requests[0][1]['content'],
            'Your context is a str with 123 total characters, and is broken up into chunks of char lengths: [123].')
        self.assertEqual(requests[0][2]['content'], 'original question')

    def test_final_correction_matches_dag_and_disables_tools(self):
        task = 'answer with exactly one number choice using only the choices provided'
        requests = []
        def model(messages, tools):
            requests.append((run.deepcopy(messages), run.deepcopy(tools)))
            return {'content': 'Explanation then 1'} if len(requests) == 1 else {'content': '2'}
        answer, history = run.single(task, model, None, 3)
        self.assertEqual(answer, '2')
        self.assertEqual(requests[1][1], [])
        self.assertEqual(requests[1][0][-1]['content'], run.FINAL_FORMAT_CORRECTION)
        self.assertEqual(history[-1]['content'], '2')
        source = Path(run.runtime.__file__).read_text(encoding='utf-8')
        self.assertIn("'Return exactly one number: 0, 1, 2, or 3, as original_task requests. '", source)

    def test_final_correction_cannot_extend_turn_budget(self):
        with self.assertRaises(run.BudgetExceeded):
            run.single('answer with exactly one number choice using only the choices provided',
                       lambda *_: {'content': 'not a number'}, None, 2)

    def test_single_keeps_history_and_only_requested_tools(self):
        histories = []
        def model(messages, tools):
            histories.append(run.deepcopy(messages))
            self.assertEqual([t['function']['name'] for t in tools], ['repl'])
            if len(histories) == 1:
                return {'content': 'inspect', 'tool_calls': [{'id': 'one', 'type': 'function',
                    'function': {'name': 'repl', 'arguments': '{"code":"print(context)"}'}}]}
            return {'content': '1'}
        def execute(*args):
            pass
        execute.for_node = lambda *args: {'output': 'VectorEngine'}
        answer, _ = run.single('test', model, execute, 3)
        self.assertEqual(answer, '1')
        self.assertTrue(any(m['role'] == 'tool' for m in histories[1]))

    def test_truncation_keeps_content_without_added_recovery_prompt(self):
        calls = []
        def model(messages, tools):
            calls.append(run.deepcopy(messages))
            return {'content': 'partial analysis', '_truncated': True} if len(calls) == 1 else {'content': '1'}
        answer, _ = run.single('test', model, None, 3)
        self.assertEqual(answer, '1')
        self.assertEqual(len(calls), 2)
        self.assertEqual(calls[1][-1], {'role': 'assistant', 'content': 'partial analysis'})
        self.assertEqual(sum(m['role'] == 'user' for m in calls[1]), 1)

    def test_invalid_arguments_return_tool_error_and_continue(self):
        calls = []
        def model(messages, tools):
            calls.append(run.deepcopy(messages))
            if len(calls) == 1:
                return {'content': '', 'tool_calls': [{'id': 'bad', 'type': 'function',
                    'function': {'name': 'repl', 'arguments': 'not json'}}]}
            self.assertFalse(json.loads(messages[-1]['content'])['executed'])
            return {'content': '1'}
        answer, _ = run.single('test', model, None, 3)
        self.assertEqual(answer, '1')

    def test_shared_structured_transport_and_same_model_configuration(self):
        config = json.loads((run.HERE / 'config.json').read_text())
        step = {'content': 'inspect', 'actions': [{'tool': 'repl', 'arguments': {'code': 'print(context[:50])'}}]}
        from unittest.mock import MagicMock
        response = MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps({
            'choices': [{'finish_reason': 'stop', 'message': {'content': json.dumps(step)}}], 'usage': {}}).encode()
        with tempfile.TemporaryDirectory() as tmp, patch('urllib.request.build_opener') as network:
            network.return_value.open.return_value = response
            model = run.Model(config, 'offline-test-only', Path(tmp))
            reply = model([], [run.repl_tool()])
            self.assertEqual(reply['content'], 'inspect')
            self.assertEqual(reply['tool_calls'][0]['function']['name'], 'repl')
            self.assertEqual(json.loads(reply['tool_calls'][0]['function']['arguments']), {'code': 'print(context[:50])'})
            request = network.return_value.open.call_args.args[0]
            payload = json.loads(request.data)
            self.assertNotIn('tools', payload)
            self.assertNotIn('tool_choice', payload)
            self.assertEqual(payload['response_format']['type'], 'json_schema')
            schema = run.work_schema([run.repl_tool()])
            schema['properties']['actions']['minItems'] = 0
            self.assertEqual(payload['response_format']['json_schema']['schema'], schema)
            self.assertEqual(payload['temperature'], 0)
            self.assertEqual(payload['thinking'], {'type': 'disabled'})

    def test_prompt_preserves_original_except_two_repl_substitutions(self):
        original = (run.ROOT / 'context_optimization/experiments/codeqa/common_loop/prompts/system.txt').read_text(encoding='utf-8')
        expected = original.replace(
            'You call execute_bash to search /testbed/input/context.txt for `optimizer` and `OPTIMIZERS`, then read the surrounding code.',
            'You call repl to search the source string context for `optimizer` and `OPTIMIZERS`, then print the surrounding code.').replace(
            'Use execute_bash to run repository commands and str_replace_editor to view or edit repository files.',
            'Use repl to inspect the source string context and execute Python. Variables persist across calls. Use print to inspect results. Model-call helpers are not available.')
        dag = (run.ROOT / 'context_optimization/general_dag_mend/prompts_en.md').read_text(encoding='utf-8')
        block = 'The REPL environment is initialized with:' + dag.split(
            'The REPL environment is initialized with:', 1)[1].split('\n\nReturn a JSON object', 1)[0]
        first, rest = expected.split('\n\n', 1)
        expected = first + '\n\n' + block + '\n\n' + rest
        expected = expected.replace('1. A ‘context‘ variable that contains extremely important information about your query. You should check the content of the ‘context‘ variable to understand what you are working with. Make sure you look through it sufficiently as you answer your query.', '1. A `context` variable that contains extremely important information about your query. You should check the content of the `context` variable to understand what you are working with. Make sure you look through it sufficiently as you answer your query.', 1)
        expected = expected.replace('‘print()‘', '`print()`', 1)
        expected = expected.replace('You will only be able to see truncated outputs from the REPL environment.', 'REPL outputs are truncated when they exceed the per-call output limit.', 1)
        expected = expected.replace('Use these variables as buffers to build up your final answer.', 'Use persistent REPL variables as buffers to build up your final answer.', 1)
        expected = expected.replace('Make sure to explicitly look through the entire context in REPL before answering your query.', 'Make sure to inspect the source passages needed to verify your answer in REPL before answering your query.', 1)
        expected = expected.replace('Within the same node,', 'Within this single loop,', 1)
        expected = expected.replace('A. optimizer.name; B. learning_rate; C. batch_size; D. epochs.', '0. optimizer.name; 1. learning_rate; 2. batch_size; 3. epochs.', 1)
        expected = expected.replace('You return the requested final answer A, citing those code locations.', 'You use those code locations as evidence in your reasoning and put only 0 in the content field of your final-answer candidate.', 1)
        expected = expected.replace('A text-only final response ends the task.', 'While tools are available, return the required JSON object with content and actions; submit a final-answer candidate by setting actions to [] and putting only the requested digit in content. If tools are disabled for final-format correction, return only the requested digit as plain text.', 1)
        self.assertEqual((run.HERE / 'single_prompt.txt').read_text(encoding='utf-8'), expected)

    def test_global_budget_prevents_network_call(self):
        config = json.loads((run.HERE / 'config.json').read_text())
        config['max_model_calls'] = 0
        with tempfile.TemporaryDirectory() as tmp:
            model = run.Model(config, 'unused', Path(tmp))
            with patch('urllib.request.build_opener') as network:
                with self.assertRaises(run.BudgetExceeded):
                    model([], [])
                network.assert_not_called()

    def test_shared_scorer_rejects_conflicting_choices(self):
        self.assertEqual(run.extract('1')[0], 'B')
        self.assertIsNone(run.extract('{"answer":"A"} {"answer":"B"}')[0])

    def test_vendor_is_pinned_and_formal_runs_disabled(self):
        self.assertTrue(run.env.verify_vendor()['commit'])
        config = json.loads((run.HERE / 'config.json').read_text())
        self.assertFalse(config['formal_experiment_enabled'])
        self.assertEqual(config['arms'], ['single_loop'])


if __name__ == '__main__':
    unittest.main()
