"""Run local tests with network disabled and check legacy files stay unchanged."""
import argparse
import hashlib
import io
import unittest
from unittest.mock import patch
from pathlib import Path

from .driver import HERE, ROOT, write_new


def legacy_snapshot():
    files = {}
    for path in ROOT.rglob('*'):
        if not path.is_file() or HERE in path.parents or '__pycache__' in path.parts:
            continue
        files[str(path.relative_to(ROOT))] = hashlib.sha256(path.read_bytes()).hexdigest()
    digest = hashlib.sha256(repr(sorted(files.items())).encode()).hexdigest()
    return files, digest


def verify(out):
    out.mkdir(parents=True, exist_ok=False)
    before, before_hash = legacy_snapshot()
    write_new(out / 'legacy_before.json', before)
    suite = unittest.TestSuite([
        unittest.defaultTestLoader.discover(str(ROOT), pattern='test_*.py'),
        unittest.defaultTestLoader.loadTestsFromName('context_optimization.general_dag.test_runtime'),
    ])
    stream = io.StringIO()
    with patch('socket.socket', side_effect=AssertionError('Offline verification forbids network')):
        result = unittest.TextTestRunner(stream=stream, verbosity=2).run(suite)
    after, after_hash = legacy_snapshot()
    write_new(out / 'legacy_after.json', after)
    report = {'kind': 'offline_scripted_validation_not_model_results',
              'tests_run': result.testsRun, 'failures': len(result.failures),
              'errors': len(result.errors), 'skipped': len(result.skipped),
              'network_disabled_during_tests': True, 'model_api_calls': 0,
              'legacy_file_count': len(before), 'legacy_before_sha256': before_hash,
              'legacy_after_sha256': after_hash, 'legacy_files_unchanged': before == after,
              'success': result.wasSuccessful() and before == after}
    write_new(out / 'report.json', report)
    with (out / 'tests.txt').open('x', encoding='utf-8') as output:
        output.write(stream.getvalue())
    print(stream.getvalue())
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not verify(args.output)['success']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
