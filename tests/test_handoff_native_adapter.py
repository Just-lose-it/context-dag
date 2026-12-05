"""Offline scheduler checks: scripted replies only, no API or containers."""
import json
from pathlib import Path
import sys
import unittest
from types import SimpleNamespace

ROOT = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from context_optimization.handoff_study.adapters.swe_gym.experiments.native_run import (
    ROOT_TASK, SOURCE, extend_original,
)
from context_optimization.handoff_study.adapters.swe_gym.experiments.intent_probe import declares_no_delegation
from context_optimization.handoff_study.adapters.swe_gym.experiments.intent_gated_run import configure


def action(name, **args):
    return {'content': None, 'tool_calls': [{
        'id': 'offline', 'type': 'function',
        'function': {'name': name, 'arguments': json.dumps(args)},
    }]}


class NativeAdapterTests(unittest.TestCase):
    def test_direct_split_assignments_sources_and_finalizer(self):
        original_source = SOURCE.read_bytes()
        module, _, _ = extend_original([], None)
        trace = []
        goal = 'Resolve the reported failure while preserving public behavior.'
        assignments = {'B': 'Investigate the cause only.', 'C': 'Verify the observed behavior only.'}

        def complete(messages, tools):
            context = json.loads(messages[1]['content'])
            if not tools:
                self.assertEqual(context['task'], goal)
                self.assertEqual(context['results'], {'A': 'initial observations', 'B': 'B findings', 'C': 'C findings'})
                return {'content': 'Combined findings; unresolved work identified.'}
            self.assertEqual(context['original_task'], goal)
            self.assertEqual(messages[0]['content'], module.WORKER_PROMPT)
            node = context['node']
            if node == 'A':
                self.assertEqual(context['task'], ROOT_TASK)
                return action('spawn', result='initial observations', nodes=[
                    {'id': i, 'prompt': task, 'sources': ['A']} for i, task in assignments.items()
                ])
            self.assertEqual(context['task'], assignments[node])
            if len(messages) == 2:
                return action('read_dag', verbose=True)
            observation = json.loads(messages[-1]['content'])
            self.assertEqual(observation['source_results'], {'A': 'initial observations'})
            self.assertEqual({n['id']: n['task'] for n in observation['nodes']},
                             {'A': ROOT_TASK, **assignments})
            return action('yield', result=node + ' findings')

        module.run(goal, complete, trace=trace)
        self.assertEqual(sum(e['event'] == 'spawn' for e in trace), 1)
        self.assertEqual(sum(e['event'] == 'yield' for e in trace), 2)
        self.assertEqual(SOURCE.read_bytes(), original_source)

    def test_progress_text_continues_same_context_until_explicit_end(self):
        module, _, _ = extend_original([], None)
        calls = []

        def complete(messages, tools):
            if not tools:
                calls.append('finalizer')
                return {'content': 'Summary'}
            calls.append('A')
            if len(messages) == 2:
                return {'content': 'Initial observations only; work remains.'}
            self.assertEqual(messages[-2]['role'], 'assistant')
            self.assertEqual(messages[-2]['content'], 'Initial observations only; work remains.')
            return action('yield', result='Observed facts and unresolved gaps')

        self.assertEqual(module.run('Overall goal', complete), 'Summary')
        self.assertEqual(calls, ['A', 'A', 'finalizer'])

    def test_repeated_text_hits_budget_instead_of_silent_success(self):
        module, _, _ = extend_original([], None)
        calls = []

        def complete(messages, tools):
            self.assertTrue(tools, 'Incomplete progress must not reach finalizer')
            calls.append(1)
            return {'content': 'Not finished.'}

        with self.assertRaisesRegex(RuntimeError, 'ReAct turn limit'):
            module.run('Overall goal', complete, max_turns=2)
        self.assertEqual(len(calls), 2)

    def test_yield_ends_node_and_does_not_resume(self):
        module, _, _ = extend_original([], None)
        seen = []

        def complete(messages, tools):
            seen.append('A' if tools else 'finalizer')
            return action('yield', result='Unresolved blocker') if tools else {'content': 'Blocked; gap remains'}

        self.assertEqual(module.run('Overall goal', complete), 'Blocked; gap remains')
        self.assertEqual(seen, ['A', 'finalizer'])

    def test_environment_dispatch_retains_observed_result(self):
        from context_optimization.general_dag.runtime import function_tool
        calls = []
        tool = function_tool('execute_bash', 'Offline stub', {'command': {'type': 'string'}}, ['command'])
        module, _, _ = extend_original([tool], lambda name, args: calls.append((name, args)) or {'stdout': 'observed'})

        def complete(messages, tools):
            if not tools:
                return {'content': 'Summary'}
            if len(messages) == 2:
                return action('execute_bash', command='offline-only')
            self.assertEqual(json.loads(messages[-1]['content']), {'stdout': 'observed'})
            return action('yield', result='observed')

        module.run('Overall goal', complete)
        self.assertEqual(calls, [('execute_bash', {'command': 'offline-only'})])

    def test_no_delegation_marker_does_not_match_quoted_instruction(self):
        for content in ['DELEGATION: NO', '**DELEGATION: NO**', 'scope\ndelegation: no\nreason']:
            self.assertTrue(declares_no_delegation({'content': content}))
        for content in ['DELEGATION: YES', 'DELEGATION: UNDECIDED',
                        'If I write DELEGATION: NO then stop.', None]:
            self.assertFalse(declares_no_delegation({'content': content}))

    def test_diagnostic_uses_current_root_scope_without_historical_plan(self):
        native = configure(SimpleNamespace(load_inputs=lambda *a: None,
                                            extend_original=extend_original, run=lambda *a: None))
        module, _, _ = native.extend_original([], None)
        seen = []

        def complete(messages, tools):
            if not tools:
                return {'content': 'Summary'}
            context = json.loads(messages[1]['content'])
            seen.append(context['task'])
            self.assertEqual(context['task'], ROOT_TASK)
            self.assertIn('Before initial observations, do not invent a settled milestone', messages[0]['content'])
            self.assertNotIn('Your previously stated plan', messages[1]['content'])
            return action('yield', result='Initial observations and gaps')

        module.run('Overall goal', complete)
        self.assertEqual(seen, [ROOT_TASK])

    def test_diagnostic_stops_before_pending_tools_and_ignores_finalizer_text(self):
        executed = []

        def base_run(bundle, summary, complete, execute, **limits):
            reply = complete([], [{'type': 'function'}] if bundle['worker'] else [])
            if reply.get('tool_calls'):
                execute('execute_bash', {})
            return reply

        native = configure(SimpleNamespace(load_inputs=lambda *a: None,
                                            extend_original=extend_original, run=base_run))
        def no_reply(*args):
            reply = action('execute_bash', command='must-not-execute')
            reply['content'] = 'DELEGATION: NO'
            return reply

        with self.assertRaisesRegex(RuntimeError, 'pending tools not executed'):
            native.run({'worker': True}, None, no_reply, lambda *a: executed.append(a))
        self.assertEqual(executed, [])
        reply = native.run({'worker': False}, None, lambda *a: {'content': 'DELEGATION: NO'}, None)
        self.assertEqual(reply['content'], 'DELEGATION: NO')


if __name__ == '__main__':
    unittest.main()
