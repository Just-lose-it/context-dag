"""Offline regression checks for nested history references and re-expansion."""
from copy import deepcopy
import json
import unittest
from pathlib import Path
import sys
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build, function_tool, trajectory_with_node_refs


def action(name, **args):
    return {'content': None, 'tool_calls': [{'id': 'offline', 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}]}


class ReferenceTests(unittest.TestCase):
    def test_nested_history_is_a_reference_and_source_is_untouched(self):
        nested = {'observation_id': 'B:0:r', 'result': {
            'nodes': [{'id': 'A'}], 'summaries': [{'node_id': 'A'}],
            'trajectories': {'A': [{'role': 'tool', 'content': 'raw source code'}]}}}
        messages = [{'role': 'assistant', **action('read_dag', node_ids=['A'])},
                    {'role': 'tool', 'tool_call_id': 'offline', 'content': json.dumps(nested)}]
        original = deepcopy(messages)
        view = trajectory_with_node_refs(messages)
        result = json.loads(view[-1]['content'])
        self.assertEqual(result['observation_id'], nested['observation_id'])
        self.assertEqual(result['result']['trajectory_refs'], ['A'])
        self.assertEqual(result['result']['summaries'], nested['result']['summaries'])
        self.assertNotIn('trajectories', result['result'])
        self.assertEqual(messages, original)

    def test_environment_json_and_retrieval_errors_are_preserved(self):
        unusual = json.dumps({'result': {'trajectories': {'actual_data': [1, 2]}}})
        messages = [{'role': 'assistant', **action('read_dag', node_ids=['missing'])},
                    {'role': 'tool', 'tool_call_id': 'offline', 'content': '{"result":{"error":"missing"}}'},
                    {'role': 'assistant', **action('execute_bash', command='show a data field')},
                    {'role': 'tool', 'tool_call_id': 'offline', 'content': unusual}]
        self.assertEqual(trajectory_with_node_refs(messages), messages)

    def test_live_three_node_handoff_can_read_the_referenced_source(self):
        trace = []
        tool = function_tool('execute_bash', 'Read source', {'command': {'type': 'string'}}, ['command'])
        module = build([tool], lambda *_: {'stdout': 'SOURCE_MARKER', 'exit_code': 0})
        seen = set()

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return {'content': json.dumps({'status': 'incomplete', 'observation': 'Local finding',
                        'unresolved': ['Final comparison'], 'evidence_ids': []})}
            turn = sum(m['role'] == 'assistant' for m in messages)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                if turn == 0:
                    return action('read_dag', verbose=True)
                return {'content': '{"answer":"A","evidence":"SOURCE_MARKER"}'}
            node = ctx['node']
            if node == 'A':
                if turn == 0:return action('set_subgoal', subgoal='Inspect code', reason='Evidence', completion_condition='Source read')
                if turn == 1:return action('execute_bash', command='read source')
                if turn == 2:return action('check_subgoal', complete=True, reason='Source observed')
                return action('spawn', nodes=[{'assigned_scope': 'Inspect A', 'sources': ['A']}])
            if turn == 0:return action('read_dag', node_ids=['A' if node == 'B' else 'B'])
            if turn == 1:
                returned = json.loads(next(m['content'] for m in reversed(messages) if m['role'] == 'tool'))['result']
                if node == 'C':
                    b_history = returned['trajectories']['B']
                    historical_read = next(m for m in b_history if m['role'] == 'tool')
                    nested = json.loads(historical_read['content'])['result']
                    self.assertEqual(nested['trajectory_refs'], ['A'])
                    self.assertNotIn('trajectories', nested)
                    seen.add('folded_B')
                return action('set_subgoal', subgoal='Check source', reason='Verify', completion_condition='Finding compared')
            if node == 'B':return action('spawn', nodes=[{'assigned_scope': 'Compare B with original A', 'sources': ['A', 'B']}])
            if turn == 2:return action('read_dag', node_ids=['A'])
            latest = json.loads(next(m['content'] for m in reversed(messages) if m['role'] == 'tool'))['result']
            self.assertIn('SOURCE_MARKER', json.dumps(latest['trajectories']['A']))
            seen.add('reopened_A')
            return action('yield')

        answer = module.run('Offline CodeQA-shaped goal', complete, trace=trace)
        self.assertEqual(json.loads(answer)['answer'], 'A')
        self.assertEqual(seen, {'folded_B', 'reopened_A'})
        archived_b = next(e for e in trace if e['event'] == 'archive' and e['node'] == 'B')
        raw_read = next(m for m in archived_b['trajectory'] if m['role'] == 'tool')
        self.assertIn('trajectories', json.loads(raw_read['content'])['result'])


if __name__ == '__main__':
    unittest.main()
