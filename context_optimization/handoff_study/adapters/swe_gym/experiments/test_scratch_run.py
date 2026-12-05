"""Fresh-start isolation checks; no model or Docker calls."""
import json
import tempfile
from pathlib import Path
import unittest

from . import driver, runtime, scratch_run


class ScratchTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.release = Path(self.temp.name) / 'release'
        driver.prepare(self.release)

    def test_no_handoff_information_or_history_tool(self):
        config, bundle, summary = scratch_run.fresh_inputs(self.release, scratch_run.CASE)
        messages = scratch_run.fresh_messages(bundle, summary, runtime.Node('A', 'ignored handoff wording'))
        context = json.loads(messages[1]['content'])
        self.assertEqual(bundle['history_nodes'], [])
        self.assertEqual(bundle['cut'], 0)
        self.assertNotIn('handoff', context)
        self.assertNotIn('summary', context)
        self.assertNotIn('history_nodes', context)
        self.assertNotIn('read_history', [t['function']['name'] for t in scratch_run.fresh_tools(bundle)])
        self.assertEqual(config['max_turns'], 24)
        self.assertEqual(config['max_environment_calls'], 30)

    def test_isolated_hooks_do_not_modify_frozen_runtime(self):
        original = runtime.initial_messages
        isolated = scratch_run.isolated_module('runtime.py', '_test_fresh_runtime')
        isolated.initial_messages = scratch_run.fresh_messages
        isolated.toolset = scratch_run.fresh_tools
        config, bundle, summary = scratch_run.fresh_inputs(self.release, scratch_run.CASE)
        seen = []
        def complete(messages, tools):
            seen.append(messages)
            return {'role': 'assistant', 'content': 'offline test answer'}
        result = isolated.run(bundle, summary, complete, None, environment_verified=True)
        self.assertEqual(result['model_calls'], 1)
        self.assertIs(runtime.initial_messages, original)
        self.assertEqual(json.loads(seen[0][1]['content'])['start_mode'], 'original_base_without_handoff')


if __name__ == '__main__':
    unittest.main()
