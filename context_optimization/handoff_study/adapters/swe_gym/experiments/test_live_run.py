"""Verify the authorized-run wrapper without contacting a provider."""
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from context_optimization.handoff_study.adapters.swe_gym.experiments import driver, live_run


class LiveWrapperTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.addCleanup(self.temp.cleanup)
        self.release = Path(self.temp.name) / 'release'
        driver.prepare(self.release)

    def test_missing_credential_sends_nothing_and_creates_no_run(self):
        release = self.release
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'PARATERA_API_KEY': ''}), patch.object(live_run, 'Client') as client:
            out = Path(folder) / 'run'
            with self.assertRaisesRegex(RuntimeError, 'Missing PARATERA_API_KEY'):
                live_run.launch(release, driver.CASES[2], out)
            self.assertFalse(out.exists())
            client.assert_not_called()

    def test_callback_uses_exact_frozen_request_and_preserves_usage(self):
        release = self.release
        frozen = driver.read(release / driver.CASES[2] / 'first_request.offline.json')
        received = []
        class Client:
            def __init__(self, key, config, out):
                self.calls = []
            def call(self, payload, label):
                received.append(payload)
                self.calls.append({'usage': {'prompt_tokens': 10, 'completion_tokens': 2, 'total_tokens': 12}})
                return {'message': {'role': 'assistant', 'content': 'test'}, 'finish_reason': 'stop'}
        def fake_run(release, case, out, complete):
            out.mkdir()
            response = complete(frozen['messages'], frozen['tools'])
            self.assertEqual(response['usage']['total_tokens'], 12)
            return {'status': 'scripted_wrapper_test'}
        with tempfile.TemporaryDirectory() as folder, patch.dict(os.environ, {'PARATERA_API_KEY': 'offline-test-placeholder'}), patch.object(live_run, 'Client', Client), patch.object(live_run, 'run_case', fake_run), patch('socket.socket', side_effect=AssertionError('No network')):
            out = Path(folder) / 'run'
            live_run.launch(release, driver.CASES[2], out)
            self.assertEqual(received, [frozen])
            for path in Path(folder).rglob('*.json'):
                self.assertNotIn('offline-test-placeholder', path.read_text(encoding='utf-8'))


if __name__ == '__main__':
    unittest.main()
