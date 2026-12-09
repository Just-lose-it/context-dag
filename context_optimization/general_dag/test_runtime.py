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
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                self.assertEqual([t['function']['name'] for t in tools], ['read_dag', 'spawn'])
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
                return action('read_dag', verbose=True) if node == 'A' else action('read_dag', node_ids=['A'])
            if turn == 1:
                self.assertEqual([t['function']['name'] for t in tools], ['set_subgoal'])
                if node == 'B':
                    self.assertTrue(json.loads(next(m['content'] for m in reversed(messages) if m['role'] == 'tool'))['result']['trajectories']['A'])
                return action('set_subgoal', subgoal='Inspect state', reason='Find available evidence', completion_condition='State read')
            return action('spawn', nodes=[{'id': 'B', 'assigned_scope': '', 'sources': ['A']}]) if node == 'A' else action('yield')
        self.assertEqual(module.run('goal', complete), 'complete')

    def test_read_modes_and_finalizer_retrieval(self):
        module = build([], None)
        queries = [({}, ['A', 'B', 'C'], False),
                   ({'node_ids': ['B']}, ['B'], True),
                   ({'verbose': True}, ['A', 'B', 'C'], True),
                   ({'verbose': True, 'node_ids': ['B']}, ['B'], True),
                   ({'node_ids': ['missing']}, None, False),
                   ({'node_ids': []}, None, False),
                   ({'node_ids': ['B', 'B']}, None, False),
                   ({'verbose': 'true'}, None, False)]
        observed = []
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return {'content': json.dumps({'status': 'incomplete', 'observation': 'Recorded local work',
                        'unresolved': ['task'], 'evidence_ids': []})}
            turn = sum(m['role'] == 'assistant' for m in messages)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                self.assertEqual([t['function']['name'] for t in tools], ['read_dag', 'spawn'])
                self.assertEqual(len(ctx['history']), 3)
                if turn:
                    args, ids, expanded = queries[turn - 1]
                    result = json.loads(messages[-1]['content'])['result']
                    if ids is None:
                        self.assertIn('error', result)
                    else:
                        self.assertEqual([a['node_id'] for a in result['summaries']], ids)
                        self.assertEqual([n['id'] for n in result['nodes']], ids)
                        self.assertEqual('trajectories' in result, expanded)
                        if expanded:
                            self.assertEqual(list(result['trajectories']), ids)
                            for i in ids:
                                archived = next(e['trajectory'] for e in trace if e['event'] == 'archive' and e['node'] == i)
                                self.assertEqual(result['trajectories'][i], archived)
                    observed.append(result)
                return action('read_dag', **queries[turn][0]) if turn < len(queries) else {'content': 'resolved'}
            node = ctx['node']
            if node == 'C':
                # B has ended in this stage, but its archive must remain hidden from C.
                if turn == 0:
                    self.assertEqual([a['node_id'] for a in ctx['history']], ['A'])
                    return action('read_dag', node_ids=['B'])
                if turn == 1:
                    self.assertIn('error', json.loads(messages[-2]['content'])['result'])
                    return action('set_subgoal', subgoal='Local', reason='Scope', completion_condition='Done')
                return action('yield')
            if turn == 0:
                return action('set_subgoal', subgoal='Local', reason='Scope', completion_condition='Done')
            if node == 'A':
                return action('spawn', nodes=[{'id': i, 'assigned_scope': i, 'sources': ['A']} for i in ['B', 'C']])
            return action('yield')
        trace = []
        self.assertEqual(module.run('goal', complete, trace=trace), 'resolved')
        self.assertEqual(len(observed), len(queries))
        self.assertNotIn('read_trajectory', [t['function']['name'] for t in module.TOOLS])

    def test_finalizer_cannot_execute_and_has_turn_limit(self):
        module = build([], None)
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return {'content': json.dumps({'status': 'incomplete', 'observation': 'No evidence',
                        'unresolved': ['task'], 'evidence_ids': []})}
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                if messages[-1]['role'] == 'tool':
                    self.assertIn('error', json.loads(messages[-1]['content'])['result'])
                return action('spawn', nodes=[])
            return action('set_subgoal', subgoal='Local', reason='Scope', completion_condition='Done') if len(messages) == 2 else action('yield')
        with self.assertRaisesRegex(RuntimeError, 'finalizer exceeded'):
            module.run('goal', complete, max_turns=2)

    def test_undeclared_work_is_blocked_before_execution(self):
        from context_optimization.general_dag.runtime import function_tool
        executed = []
        tool = function_tool('inspect', 'Generic environment observation', {}, [])
        replies = iter([action('inspect'), action('inspect'), {'content': 'Partial finding'},
                        {'content': json.dumps({'status': 'incomplete', 'observation': 'Partial finding', 'unresolved': ['Need review'], 'evidence_ids': []})}, {'content': 'done'}])
        self.assertEqual(build([tool], lambda *a: executed.append(a)).run('A generic non-coding goal', lambda *a: next(replies), max_turns=2), 'done')
        self.assertEqual(len(executed), 1)

    def test_completed_subgoal_cannot_execute_more_work(self):
        from context_optimization.general_dag.runtime import function_tool
        executed = []
        tool = function_tool('inspect', 'Generic observation', {}, [])
        replies = iter([action('set_subgoal', subgoal='Inspect', reason='Observe', completion_condition='Observation returned'),
                        action('inspect'), action('check_subgoal', complete=True, reason='Observed'), action('inspect'),
                        {'content': 'Partial finding'},
                        {'content': json.dumps({'status': 'incomplete', 'observation': 'Partial finding', 'unresolved': ['Need review'], 'evidence_ids': []})}, {'content': 'done'}])
        self.assertEqual(build([tool], lambda *a: executed.append(a)).run('Generic goal', lambda *a: next(replies), max_turns=4), 'done')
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
                if pattern == 'Declare':
                    replies = replies + [select, action('yield')]
                elif pattern == 'Cannot replace':
                    replies = replies + [action('yield')]
                replies = replies + [{'content': json.dumps({'status': 'incomplete', 'observation': 'Recorded finding', 'unresolved': ['Need review'], 'evidence_ids': []})}, {'content': 'done'}]
                queue = iter(replies)
                trace = []
                self.assertEqual(build([], None).run('goal', lambda *a: next(queue), trace=trace), 'done')
                errors = [e['output']['message'] for e in trace if e['event'] == 'tool_error']
                errors += [e['error'] for e in trace if e['event'] == 'summary_error']
                self.assertTrue(any(pattern in error for error in errors))

if __name__ == '__main__': unittest.main()
