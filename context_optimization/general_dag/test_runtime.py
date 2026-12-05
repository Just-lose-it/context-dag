import json
from pathlib import Path
import sys
import unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[2]), str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build

def action(name, **args):
    return {'content': None, 'tool_calls': [{'id': 'offline', 'type': 'function', 'function': {'name': name, 'arguments': json.dumps(args)}}]}

class MemoryTests(unittest.TestCase):
    def test_handoff_and_expansion(self):
        module = build([], None)
        def complete(messages, tools):
            if not tools and json.loads(messages[1]['content']).get('purpose') == 'subgoal_summary':
                ctx = json.loads(messages[1]['content'])
                self.assertTrue(ctx['trajectory'])
                return {'content': json.dumps({'status': 'achieved', 'observation': 'State inspected',
                        'unresolved': [], 'evidence_ids': [ctx['node'] + ':0:offline']})}
            if not tools:
                self.assertEqual(len(json.loads(messages[1]['content'])['history']), 2)
                return {'content': 'complete'}
            ctx = json.loads(messages[1]['content'])
            node = ctx['node']
            turn = sum(m['role'] == 'assistant' for m in messages)
            if node == 'B':
                self.assertEqual(ctx['assigned_scope'], '')
                self.assertEqual(len(ctx['history']), 1)
                self.assertNotIn('trajectory', ctx['history'][0])
            if turn == 0:
                return action('read_dag', verbose=True) if node == 'A' else action('read_trajectory', node_id='A')
            if turn == 1:
                self.assertEqual([t['function']['name'] for t in tools], ['set_subgoal'])
                if node == 'B':
                    self.assertTrue(json.loads(next(m['content'] for m in reversed(messages) if m['role'] == 'tool'))['result']['trajectory'])
                return action('set_subgoal', subgoal='Inspect state', reason='Find available evidence', completion_condition='State read')
            return action('spawn', nodes=[{'id': 'B', 'assigned_scope': '', 'sources': ['A']}]) if node == 'A' else action('yield')
        self.assertEqual(module.run('goal', complete), 'complete')

    def test_undeclared_work_is_blocked_before_execution(self):
        from context_optimization.general_dag.runtime import function_tool
        executed = []
        tool = function_tool('inspect', 'Generic environment observation', {}, [])
        replies = iter([action('inspect'), action('inspect')])
        with self.assertRaisesRegex(RuntimeError, 'ReAct turn limit'):
            build([tool], lambda *a: executed.append(a)).run('A generic non-coding goal', lambda *a: next(replies), max_turns=2)
        self.assertEqual(len(executed), 1)

    def test_completed_subgoal_cannot_execute_more_work(self):
        from context_optimization.general_dag.runtime import function_tool
        executed = []
        tool = function_tool('inspect', 'Generic observation', {}, [])
        replies = iter([action('set_subgoal', subgoal='Inspect', reason='Observe', completion_condition='Observation returned'),
                        action('inspect'), action('check_subgoal', complete=True, reason='Observed'), action('inspect')])
        with self.assertRaisesRegex(RuntimeError, 'ReAct turn limit'):
            build([tool], lambda *a: executed.append(a)).run('Generic goal', lambda *a: next(replies), max_turns=4)
        self.assertEqual(len(executed), 1)

    def test_invalid_lifecycle_and_evidence(self):
        select = action('set_subgoal', subgoal='Inspect', reason='Need evidence', completion_condition='Observed')
        for replies, pattern in [
            ([action('yield')], 'Declare'),
            ([select, select], 'Cannot replace'),
            ([select, action('yield'), {'content': json.dumps({'status': 'achieved', 'observation': 'Claim', 'unresolved': [], 'evidence_ids': ['fake']})}], 'unknown observations'),
            ([select, action('yield'), {'content': json.dumps({'status': 'achieved', 'observation': 'Claim', 'unresolved': [], 'evidence_ids': []})}], 'requires observed evidence'),
        ]:
            with self.subTest(pattern=pattern):
                queue = iter(replies)
                with self.assertRaisesRegex(ValueError, pattern):
                    build([], None).run('goal', lambda *a: next(queue))

if __name__ == '__main__': unittest.main()
