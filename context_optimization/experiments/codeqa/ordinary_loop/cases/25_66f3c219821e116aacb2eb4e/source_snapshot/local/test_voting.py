import io
import json
from pathlib import Path
import tempfile
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
import run
import run_voting


class VotingTests(unittest.TestCase):
    def test_tie_uses_sample_order_not_arrival_order(self):
        samples = [{'sample_index': i, 'status': 'concluded', 'predicted': p}
                   for i, p in [(3, 'C'), (2, 'B'), (1, 'A')]]
        vote = run_voting.aggregate(samples)
        self.assertTrue(vote['tie'])
        self.assertEqual(vote['predicted'], 'A')

    def test_invalid_votes_abstain_and_all_invalid_fails(self):
        samples = [{'sample_index': 1, 'status': 'concluded', 'predicted': 'B'},
                   {'sample_index': 2, 'status': 'failed', 'predicted': None},
                   {'sample_index': 3, 'status': 'concluded', 'predicted': None}]
        self.assertEqual(run_voting.aggregate(samples)['counts'], {'B': 1})
        self.assertIsNone(run_voting.aggregate(samples[1:])['predicted'])

    def test_top_p_is_sent_and_old_configuration_remains_unchanged(self):
        original = json.loads((run.HERE / 'config.json').read_text(encoding='utf-8'))
        for top_p in (None, 0.9):
            config = dict(original)
            if top_p is not None:
                config['top_p'] = top_p
            captured = []
            class Opener:
                def open(self, request, timeout):
                    captured.append(json.loads(request.data))
                    return io.StringIO(json.dumps({'choices': [{'finish_reason': 'stop', 'message': {'content': '1'}}]}))
            with tempfile.TemporaryDirectory() as tmp, patch('urllib.request.build_opener', return_value=Opener()):
                run.Model(config, 'not-a-real-key', Path(tmp))([{'role': 'user', 'content': 'test'}], [])
            self.assertEqual(captured[0].get('top_p'), top_p)
            self.assertEqual('top_p' in captured[0], top_p is not None)


if __name__ == '__main__':
    unittest.main()
