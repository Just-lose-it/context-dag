"""Verify one task-wide budget across workers, summaries, and finalizer reviews."""
import json
from pathlib import Path
import sys
import unittest

sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build, run
from context_optimization.general_dag.test_continuation import action, child, summarize


class BudgetTests(unittest.TestCase):
    def test_summary_and_final_answer_share_worker_budget(self):
        for budget in (2, 3, 4):
            with self.subTest(budget=budget):
                phases = []

                def complete(messages, tools):
                    ctx = json.loads(messages[1]['content'])
                    if ctx.get('purpose') == 'subgoal_summary':
                        phases.append('summary')
                        return summarize(ctx)
                    if 'node' not in ctx:
                        phases.append('finalizer')
                        return {'content': 'done'}
                    phases.append('worker')
                    return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if len(messages) == 2 else action('yield')

                if budget < 4:
                    with self.assertRaisesRegex(RuntimeError, '^model_budget_exhausted$'):
                        run('goal', complete, max_model_calls=budget)
                else:
                    self.assertEqual(run('goal', complete, max_model_calls=budget), 'done')
                self.assertEqual(phases, ['worker', 'worker', 'summary', 'finalizer'][:budget])

    def test_default_limit_is_64_actual_calls(self):
        module = build([], None)
        calls = []
        trace = []

        def complete(messages, tools):
            calls.append(1)
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return action('read_dag')
            return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if len(messages) == 2 else action('yield')

        with self.assertRaisesRegex(RuntimeError, '^model_budget_exhausted$'):
            module.run('goal', complete, trace=trace, max_turns=128)
        self.assertEqual(len(calls), 64)
        self.assertEqual(trace[-1], {'event': 'model_budget_exhausted', 'model_calls': 64, 'limit': 64})

    def test_budget_does_not_reset_after_finalizer_spawn(self):
        module = build([], None)
        calls = []
        trace = []

        def complete(messages, tools):
            calls.append(1)
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return action('spawn', nodes=[child('B')]) if ctx['finalizer_round'] == 1 else {'content': 'done'}
            return action('set_subgoal', subgoal='Check', reason='Scope', completion_condition='Done') if len(messages) == 2 else action('yield')

        with self.assertRaisesRegex(RuntimeError, '^model_budget_exhausted$'):
            module.run('goal', complete, trace=trace, max_model_calls=7)
        self.assertEqual(len(calls), 7)
        self.assertEqual([e['node'] for e in trace if e['event'] == 'archive'], ['A', 'B'])
        self.assertFalse(any(e['event'] == 'conclude' for e in trace))

    def test_invalid_budget_never_calls_model(self):
        for budget in (0, -1, True, 1.5, None):
            with self.subTest(budget=budget):
                with self.assertRaisesRegex(ValueError, 'positive integer'):
                    build([], None).run('goal', lambda *args: self.fail('Unexpected model call'), max_model_calls=budget)


if __name__ == '__main__':
    unittest.main()
