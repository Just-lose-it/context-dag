"""Offline behavioral checks for follow-up investigation and repeated reviews."""
import json
from pathlib import Path
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build, function_tool


def action(name, **args):
    return {'content': None, 'tool_calls': [{'id': 'offline', 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}]}


def child(node_id, sources=None, scope='Verify the earlier finding against fresh evidence'):
    return {'id': node_id, 'assigned_scope': scope, 'sources': sources or ['A']}


def summarize(ctx):
    return {'content': json.dumps({'status': 'incomplete',
            'observation': 'Recorded finding for ' + ctx['node'],
            'unresolved': ['Need review'], 'evidence_ids': []})}


class ContinuationTests(unittest.TestCase):
    def test_later_worker_spawns_correction_for_earlier_node(self):
        module = build([], None)
        trace = []

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            turn = sum(m['role'] == 'assistant' for m in messages)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                self.assertEqual([m['node_id'] for m in ctx['history']], ['A', 'B', 'C'])
                return {'content': 'Reviewed corrected finding'}
            if turn == 0:
                return action('set_subgoal', subgoal='Check upstream evidence', reason='Validate earlier finding', completion_condition='Specific issue identified')
            if ctx['node'] == 'A':
                return action('spawn', nodes=[child('B', ['A'], 'Check A for missing evidence')])
            if ctx['node'] == 'B':
                return action('spawn', nodes=[child('C', ['A', 'B'], 'A omitted the optimizer construction path; inspect that path and correct A with code evidence')])
            self.assertIn('correct A', ctx['assigned_scope'])
            self.assertEqual(ctx['sources'], ['A', 'B'])
            return action('yield')

        self.assertEqual(module.run('goal', complete, trace=trace), 'Reviewed corrected finding')
        self.assertEqual([e['node'] for e in trace if e['event'] == 'spawn'], ['A', 'B'])

    def test_finalizer_parallel_followups_preserve_stage_visibility(self):
        module = build([], None)
        trace = []

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            turn = sum(m['role'] == 'assistant' for m in messages)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                if ctx['finalizer_round'] == 1:
                    return action('spawn', nodes=[child('B', scope='Recheck parser evidence'), child('C', scope='Recheck factory evidence')])
                self.assertEqual([m['node_id'] for m in ctx['history']], ['A', 'B', 'C'])
                return {'content': 'Both follow-up branches reviewed'}
            if ctx['node'] == 'C':
                self.assertEqual([m['node_id'] for m in ctx['history']], ['A'])
                if turn == 0:
                    return action('read_dag', node_ids=['B'])
                if turn == 1:
                    self.assertIn('error', json.loads(messages[-2]['content'])['result'])
                    return action('set_subgoal', subgoal='Check factory', reason='Review requested', completion_condition='Evidence checked')
                return action('yield')
            return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if turn == 0 else action('yield')

        self.assertIn('Both', module.run('goal', complete, trace=trace))
        self.assertEqual([(e['node'], e['stage']) for e in trace if e['event'] == 'handoff'], [('A', 0), ('B', 1), ('C', 1)])

    def test_worker_correction_then_two_finalizer_followups(self):
        trace = []
        executed = []
        inspect = function_tool('inspect', 'Check current evidence', {}, [])
        module = build([inspect], lambda name, args: executed.append(name) or {'finding': 'corrected'})
        scope = 'B conflicts with A; verify the selected configuration field with code evidence'

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            turn = sum(m['role'] == 'assistant' for m in messages)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                round_id = ctx['finalizer_round']
                self.assertEqual(len(ctx['history']), round_id + 1)
                self.assertEqual(len(ctx['finalizer_handoffs']), round_id - 1)
                if round_id == 1:
                    return action('read_dag', node_ids=['B']) if turn == 0 else action('spawn', nodes=[child('C', ['A', 'B'], scope)])
                if round_id == 2:
                    return action('spawn', nodes=[child('D', ['C'], 'Independently validate C using the live environment')])
                return {'content': 'Final answer based on corrected and validated evidence'}
            node = ctx['node']
            if node == 'C':
                self.assertEqual(ctx['assigned_scope'], scope)
                self.assertEqual(ctx['sources'], ['A', 'B'])
                self.assertEqual(ctx['finalizer_handoffs'][0]['nodes'][0]['assigned_scope'], scope)
            if node == 'D':
                self.assertEqual([m['node_id'] for m in ctx['history']], ['A', 'B', 'C'])
                self.assertEqual(len(ctx['finalizer_handoffs']), 2)
            if turn == 0:
                return action('set_subgoal', subgoal='Verify finding', reason='Conflicting evidence', completion_condition='Evidence checked')
            if node == 'A':
                return action('spawn', nodes=[child('B')])
            if node == 'D':
                if turn == 1:
                    return action('inspect')
                if turn == 2:
                    return action('check_subgoal', complete=True, reason='Fresh evidence observed')
            return action('yield')

        self.assertIn('corrected', module.run('goal', complete, trace=trace, max_turns=8))
        self.assertEqual(executed, ['inspect'])
        self.assertEqual([(e['node'], e['stage']) for e in trace if e['event'] == 'handoff'],
                         [('A', 0), ('B', 1), ('C', 2), ('D', 3)])
        self.assertEqual([e['node'] for e in trace if e['event'] == 'archive'], ['A', 'B', 'C', 'D'])
        self.assertEqual(len([e for e in trace if e['event'] == 'conclude']), 1)

    def test_rejected_spawn_is_atomic_and_finalizer_can_recover(self):
        bad_batches = [[], [child('A')], [child('B', ['missing'])],
                      [child('B'), child('B')], [child('B'), child('C', ['missing'])],
                      [child('B', scope='')], [child('finalizer')],
                      [{'id': 'B', 'assigned_scope': 'Check', 'sources': ['A'], 'extra': 1}],
                      [None]]
        for children in bad_batches:
            with self.subTest(children=children):
                module = build([], None)
                trace = []

                def complete(messages, tools):
                    ctx = json.loads(messages[1]['content'])
                    if ctx.get('purpose') == 'subgoal_summary':
                        return summarize(ctx)
                    turn = sum(m['role'] == 'assistant' for m in messages)
                    if messages[0]['content'] == module.FINALIZER_PROMPT:
                        if turn == 0:
                            return action('spawn', nodes=children)
                        self.assertIn('error', json.loads(messages[-1]['content'])['result'])
                        return {'content': 'Reported unresolved gap'}
                    return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if turn == 0 else action('yield')

                self.assertEqual(module.run('goal', complete, trace=trace), 'Reported unresolved gap')
                self.assertFalse(any(e['event'] == 'spawn' for e in trace))
                self.assertEqual([e['node'] for e in trace if e['event'] == 'handoff'], ['A'])

    def test_node_budget_feedback_allows_final_answer(self):
        module = build([], None)

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                self.assertEqual(ctx['remaining_node_budget'], 0)
                if messages[-1]['role'] == 'tool':
                    self.assertIn('budget', json.loads(messages[-1]['content'])['result']['error'])
                    return {'content': 'Budget prevents verification; gap remains'}
                return action('spawn', nodes=[child('B')])
            return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if len(messages) == 2 else action('yield')

        self.assertIn('gap remains', module.run('goal', complete, max_nodes=1))

    def test_mixed_control_calls_and_environment_calls_do_not_execute(self):
        executed = []
        inspect = function_tool('inspect', 'Observe', {}, [])
        module = build([inspect], lambda *args: executed.append(args))
        trace = []

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            turn = sum(m['role'] == 'assistant' for m in messages)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                self.assertEqual([t['function']['name'] for t in tools], ['read_dag', 'spawn'])
                if turn == 0:
                    reply = action('spawn', nodes=[child('B')])
                    other = action('inspect')['tool_calls'][0]
                    other['id'] = 'second'
                    reply['tool_calls'].append(other)
                    return reply
                if turn == 1:
                    for message in messages[-2:]:
                        self.assertIn('no actions executed', json.loads(message['content'])['result']['error'])
                    return action('inspect')
                self.assertIn('Only read_dag and spawn', json.loads(messages[-1]['content'])['result']['error'])
                return {'content': 'Finished review'}
            return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if turn == 0 else action('yield')

        self.assertEqual(module.run('goal', complete, trace=trace), 'Finished review')
        self.assertEqual(executed, [])
        self.assertFalse(any(e['event'] == 'spawn' for e in trace))

    def test_review_turn_budget_is_shared_across_rounds(self):
        module = build([], None)
        reviews = []
        trace = []

        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                reviews.append(ctx['finalizer_round'])
                if ctx['finalizer_round'] == 1:
                    return action('spawn', nodes=[child('B')])
                return action('spawn', nodes=[child('C', ['B'])])
            return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if len(messages) == 2 else action('yield')

        with self.assertRaisesRegex(RuntimeError, 'finalizer exceeded'):
            module.run('goal', complete, trace=trace, max_turns=2)
        self.assertEqual(reviews, [1, 2, 2])  # Two review turns plus one non-executing closing request.
        self.assertEqual([e['node'] for e in trace if e['event'] == 'handoff'], ['A', 'B'])
        last_observation = next(e for e in reversed(trace) if e['event'] == 'observation')
        self.assertIn('review budget', last_observation['output']['result']['error'])


if __name__ == '__main__':
    unittest.main()
