"""Recovery must preserve execution boundaries and the global model budget."""
import json
from pathlib import Path
import sys
import unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build, function_tool, run
from context_optimization.general_dag.response_utils import extract_final_json
from context_optimization.general_dag.test_continuation import action, child, summarize


class RecoveryTests(unittest.TestCase):
    def test_model_selected_child_id_is_feedback_then_repaired(self):
        module = build([], None)
        trace = []
        worker_turn = {}
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return {'content': 'done'}
            node = ctx['node']
            worker_turn[node] = worker_turn.get(node, 0) + 1
            turn = worker_turn[node]
            if turn == 1:
                return action('set_subgoal', subgoal='Inspect', reason='Evidence', completion_condition='Finding recorded')
            if node == 'A':
                request = child()
                if turn == 2:
                    request['id'] = 'A'
                return action('spawn', nodes=[request])
            return action('yield')
        self.assertEqual(module.run('task', complete, trace=trace), 'done')
        self.assertEqual([e['node'] for e in trace if e['event'] == 'archive'], ['A', 'B'])
        errors = [e for e in trace if e['event'] == 'tool_error']
        self.assertEqual(len(errors), 1)
        self.assertIn('node IDs are assigned automatically', errors[0]['output']['message'])
        self.assertEqual(sum(e['event'] == 'spawn' for e in trace), 1)

    def test_environment_exception_is_returned_then_model_can_retry(self):
        executed = []
        tool = function_tool('inspect', 'Inspect evidence.', {}, [])
        def execute(name, args):
            executed.append(name)
            if len(executed) == 1:
                raise RuntimeError('temporary tool failure')
            return {'text': 'observed'}
        module = build([tool], execute)
        replies = iter([action('set_subgoal', subgoal='Inspect', reason='Evidence', completion_condition='Finding recorded'),
                        action('inspect'), action('inspect'),
                        action('check_subgoal', complete=True, reason='Observed'), action('yield')])
        saw_error = []
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return {'content': 'done'}
            if messages[-1]['role'] == 'tool':
                result = json.loads(messages[-1]['content'])['result']
                if result.get('error') == 'execution_error':
                    saw_error.append(result)
            return next(replies)
        self.assertEqual(module.run('task', complete), 'done')
        self.assertEqual(len(executed), 2)
        self.assertEqual(len(saw_error), 1)

    def test_truncated_invalid_tool_arguments_never_execute(self):
        module = build([], None)
        turn = 0
        trace = []
        def complete(messages, tools):
            nonlocal turn
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return {'content': 'done'}
            self.assertTrue(all('_truncated' not in m for m in messages))
            turn += 1
            if turn == 1:
                reply = action('set_subgoal')
                reply['tool_calls'][0]['function']['arguments'] = '{"subgoal":'
                reply['_truncated'] = True
                return reply
            if turn == 2:
                return action('set_subgoal', subgoal='Inspect', reason='Evidence', completion_condition='Finding recorded')
            return action('yield')
        self.assertEqual(module.run('task', complete, trace=trace), 'done')
        self.assertEqual(sum(e['event'] == 'subgoal' for e in trace), 1)
        self.assertEqual(sum(e['event'] == 'tool_error' for e in trace), 1)
        self.assertEqual(sum(e['event'] == 'truncated_response' for e in trace), 1)

    def test_truncated_final_text_continues_until_complete(self):
        module = build([], None)
        reviews = []
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                reviews.append(1)
                if len(reviews) == 1:
                    return {'content': '{"answer":"A",', '_truncated': True}
                self.assertEqual(json.loads(messages[-1]['content'])['error'], 'truncated_response')
                return {'content': '{"answer":"A","evidence":"Observed evidence"}'}
            return action('set_subgoal', subgoal='Inspect', reason='Evidence', completion_condition='Finding recorded') if len(messages) == 2 else action('yield')
        self.assertEqual(json.loads(module.run('task', complete))['answer'], 'A')
        self.assertEqual(len(reviews), 2)

    def test_closing_request_cannot_exceed_global_budget(self):
        calls = []
        def complete(messages, tools):
            calls.append(1)
            return {'content': 'Still searching'}
        with self.assertRaisesRegex(RuntimeError, '^model_budget_exhausted$'):
            run('task', complete, max_model_calls=30)
        self.assertEqual(len(calls), 30)

    def test_final_json_extraction_does_not_guess_or_select_between_answers(self):
        valid = '{"answer":"A","evidence":"Observed evidence"}'
        self.assertEqual(json.loads(extract_final_json('Explanation\n```json\n' + valid + '\n```'))['answer'], 'A')
        self.assertIsNone(extract_final_json('{"answer":"A",'))
        self.assertIsNone(extract_final_json('Answer is probably A'))
        self.assertIsNone(extract_final_json(valid + '\n{"answer":"B","evidence":"Other evidence"}'))


if __name__ == '__main__':
    unittest.main()
