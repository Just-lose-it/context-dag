"""Empty argument strings are tolerated only for tools with no declared parameters."""
import json
from pathlib import Path
import sys
import unittest
sys.path[:0] = [str(Path(__file__).resolve().parents[2]),
                str(Path(__file__).resolve().parents[2] / 'src')]
from context_optimization.general_dag.runtime import build, function_tool
from context_optimization.general_dag.test_continuation import action, summarize


def raw_action(name, raw):
    reply = action(name)
    reply['tool_calls'][0]['function']['arguments'] = raw
    return reply


class EmptyArgumentTests(unittest.TestCase):
    def test_empty_yield_completes_summary_and_finalizer(self):
        for raw in ('', ' \n\t'):
            with self.subTest(raw=raw):
                module = build([], None)
                def complete(messages, tools):
                    ctx = json.loads(messages[1]['content'])
                    if ctx.get('purpose') == 'subgoal_summary':
                        return summarize(ctx)
                    if messages[0]['content'] == module.FINALIZER_PROMPT:
                        return {'content': 'done'}
                    if len(messages) == 2:
                        return action('set_subgoal', subgoal='Inspect', reason='Question', completion_condition='Evidence found')
                    return raw_action('yield', raw)
                self.assertEqual(module.run('task', complete), 'done')

    def test_required_parameter_tool_still_rejects_empty_string(self):
        module = build([], None)
        errors = []
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return {'content': 'done'}
            if len(messages) == 2:
                return raw_action('set_subgoal', '')
            if len(messages) == 5:
                errors.append(json.loads(messages[-2]['content'])['result'])
                return action('set_subgoal', subgoal='Inspect', reason='Question', completion_condition='Evidence found')
            return action('yield')
        self.assertEqual(module.run('task', complete), 'done')
        self.assertEqual(errors[0]['error'], 'invalid_arguments')
        self.assertFalse(errors[0]['execution_started'])

    def test_optional_parameter_tool_still_rejects_empty_string(self):
        module = build([], None)
        seen = []
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                if len(messages) == 2:
                    return raw_action('read_dag', '')
                error = json.loads(messages[-1]['content'])['result']['error']
                seen.append(error)
                return {'content': 'done'}
            if len(messages) == 2:
                return action('set_subgoal', subgoal='Inspect', reason='Question', completion_condition='Evidence found')
            return action('yield')
        self.assertEqual(module.run('task', complete), 'done')
        self.assertIn('Expecting value', seen[0])

    def test_parameterless_environment_tool_receives_empty_object(self):
        received = []
        module = build([function_tool('ping', 'Check environment.', {}, [])],
                       lambda name, args: received.append((name, args)) or {'ok': True})
        def complete(messages, tools):
            ctx = json.loads(messages[1]['content'])
            if ctx.get('purpose') == 'subgoal_summary':
                return summarize(ctx)
            if messages[0]['content'] == module.FINALIZER_PROMPT:
                return {'content': 'done'}
            if len(messages) == 2:
                return raw_action('ping', '')
            if not ctx.get('node'):
                raise AssertionError('Expected worker context')
            if not any(m.get('tool_calls', [{}])[0].get('function', {}).get('name') == 'set_subgoal'
                       for m in messages if m['role'] == 'assistant'):
                return action('set_subgoal', subgoal='Inspect', reason='Question', completion_condition='Evidence found')
            return action('yield')
        self.assertEqual(module.run('task', complete), 'done')
        self.assertEqual(received, [('ping', {})])


if __name__ == '__main__':
    unittest.main()
