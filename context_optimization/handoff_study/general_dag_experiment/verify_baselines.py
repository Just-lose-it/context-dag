"""Verify five real frozen container baselines without any model callback."""
import argparse
from pathlib import Path

from .driver import CASES, run_case, write_new
from .verify_offline import legacy_snapshot


def verify(release, out):
    out.mkdir(parents=True, exist_ok=False)
    before, before_hash = legacy_snapshot()
    write_new(out / 'legacy_before.json', before)
    results = []
    for case in CASES:
        print('START ' + case, flush=True)
        try:
            result = run_case(release, case, out / case)
            results.append({'case': case, **result})
            print('DONE ' + case + ' ' + result['status'], flush=True)
        except Exception as error:
            results.append({'case': case, 'status': 'environment_validation_error',
                            'error': str(error), 'model_api_calls': 0})
            print('ERROR ' + case + ' ' + str(error), flush=True)
    after, after_hash = legacy_snapshot()
    write_new(out / 'legacy_after.json', after)
    report = {'kind': 'real_container_baseline_only', 'model_api_calls': 0, 'results': results,
              'all_baselines_verified': all(r['status'] == 'baseline_verified_no_model_called' for r in results),
              'legacy_files_unchanged': before == after, 'legacy_before_sha256': before_hash,
              'legacy_after_sha256': after_hash}
    report['changed_legacy_paths'] = [p for p in sorted(set(before) | set(after)) if before.get(p) != after.get(p)]
    write_new(out / 'report.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    report = verify(args.release, args.output)
    if not report['all_baselines_verified'] or not report['legacy_files_unchanged']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
