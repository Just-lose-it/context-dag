"""Audit old 20 + official Lite candidates; qualify fresh-start environments.

No model calls. Gold patches are used ONLY for evaluator positive controls.
Task payloads contain original issue text, never trajectories or solutions.
"""
import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))
from context_optimization.dag_loop_comparison.sym.harness import DATA, Docker, digest, evaluate, read, write

SWE = DATA.parent
# New tasks selected before observing either experimental arm's performance.
NEW = ['pydantic__pydantic-8500', 'pydantic__pydantic-8525',
       'pydantic__pydantic-8567', 'pydantic__pydantic-8583',
       'getmoto__moto-5885', 'getmoto__moto-5699']
EXISTING = ['06_dask__dask-6749', '07_Project-MONAI__MONAI-5686',
            '09_pydantic__pydantic-8316', '10_pydantic__pydantic-8511',
            '15_getmoto__moto-5960', '20_conan-io__conan-15121']


def collect(d, name, selectors):
    p = d.exec(name, ['timeout', '-k', '5s', '120s', 'python', '-m', 'pytest',
                      '--collect-only', '-q', '-o', 'addopts=', *selectors], check=False, timeout=140)
    ids = list(dict.fromkeys(s.strip() for s in p.stdout.splitlines()
                            if '.py::' in s and not s.startswith((' ', '<', 'ERROR'))))
    if p.returncode or not ids:
        raise RuntimeError('Collection failed: ' + (p.stdout + p.stderr)[-5000:])
    return ids


def qualify(case, task, evaluator, image_record, *, historical):
    folder = DATA / 'validation' / case
    if folder.exists():
        raise FileExistsError('Use --resume to keep existing validations: ' + case)
    folder.mkdir(parents=True)
    d = Docker(image_record['image_id'])
    record = {'case': case, 'historical': historical, 'ready': False}
    try:
        # Network is enabled ONLY in the owned preparation container to retrieve
        # an exact original base commit. Agent and evaluator containers are offline.
        name = d.start(network='bridge')
        commit = task['base_commit']
        has = d.exec(name, ['git', 'cat-file', '-e', commit + '^{commit}'], check=False)
        if has.returncode:
            fetch = d.exec(name, ['git', 'fetch', '--depth=1',
                                 'https://github.com/' + task['repo'] + '.git', commit],
                           check=False, timeout=180)
            (folder / 'fetch.txt').write_text(fetch.stdout + fetch.stderr, encoding='utf-8')
            if fetch.returncode:
                raise RuntimeError('Exact original base could not be fetched')
        state = d.clean(name, commit)
        d.isolate_history(name, commit)
        state['git_history'] = 'Only detached original base commit and tree; later refs, reflogs and unreachable objects removed'
        smoke = d.exec(name, ['python', '-m', 'pip', 'check'], check=False)
        (folder / 'pip_check.txt').write_text(smoke.stdout + smoke.stderr, encoding='utf-8')
        if smoke.returncode:
            raise RuntimeError('Dependency consistency check failed')
        editor = '/opt/editor.py'
        if d.exec(name, ['test', '-f', editor], check=False).returncode:
            editor = '/opt/pilot-editor.py'
        # Commit only this clean disposable repository; no hidden evaluation files.
        tag = 'context-dag-loop-' + case.lower().replace('_', '-').replace('--', '-') + ':fresh-v1'
        d.call(['commit', name, tag])
        image = json.loads(d.call(['image', 'inspect', tag]).stdout)[0]['Id']
        qualified = Docker(image)
        try:
            probe = qualified.start()
            qualified.clean(probe, commit)
            p = qualified.exec(probe, ['git', 'apply', '--whitespace=nowarn', '-'],
                               input=evaluator['test_patch'], check=False)
            if p.returncode:
                raise RuntimeError('Official test patch does not apply: ' + p.stderr)
            targets = collect(qualified, probe, evaluator['FAIL_TO_PASS'])
            regression = []
            regression_expanded = False
            if evaluator['PASS_TO_PASS']:
                try:
                    regression = collect(qualified, probe, evaluator['PASS_TO_PASS'])
                except RuntimeError:
                    # Python/pytest versions can change parameter reprs. Broaden
                    # regression selectors to their full original test function,
                    # keep target selectors exact, and freeze the expansion.
                    selectors = list(dict.fromkeys(s.split('[', 1)[0] for s in evaluator['PASS_TO_PASS']))
                    regression = collect(qualified, probe, selectors)
                    regression_expanded = True
            tests = list(dict.fromkeys(targets + regression))
            task.update(case=case, image_id=image, editor=editor,
                        product_paths=[task['repo'].split('/')[-1].lower()],
                        test_ids=tests, target_test_ids=targets, historical_development_case=historical,
                        regression_selector_expansion=regression_expanded)
            if task['repo'] == 'Project-MONAI/MONAI':
                task['product_paths'] = ['monai']
            # conan package predates its repository rename.
            if task['repo'] == 'conan-io/conan':
                task['product_paths'] = ['conans']
            baseline = evaluate(qualified, task, evaluator, '', folder / 'baseline')
            positive = evaluate(qualified, task, evaluator, evaluator['patch'], folder / 'reference_control')
            expected = {i.split('::')[-1] for i in targets}
            ready = (baseline['status'] == 'scored' and set(baseline['failed_names']) == expected
                     and baseline['regression_passed'] and positive.get('task_completed') is True)
            record.update(ready=ready, image_id=image, base_commit=commit, baseline=baseline,
                          reference_control=positive, clean_state=state,
                          reason='qualified' if ready else 'Baseline/positive-control contract failed')
            if ready:
                write(DATA / 'cases' / case / 'task.json', task)
                write(DATA / 'cases' / case / 'evaluator_only.json', evaluator)
        finally:
            qualified.close()
    except Exception as e:
        record.update(reason=str(e), error_type=type(e).__name__)
    finally:
        d.close()
    write(folder / 'readiness.json', record)
    return record


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--resume', action='store_true')
    p.add_argument('--retry-failed', action='store_true', help='Archive unsuccessful preparation attempts and revalidate')
    p.add_argument('--only', nargs='+')
    args = p.parse_args()
    ready = read(SWE / 'environment_readiness/priority_six.lock.json')['records']
    by_case = {x['case']: x for x in ready}
    by_repo = {'dask/dask': by_case['06_dask__dask-6749'],
               'Project-MONAI/MONAI': by_case['07_Project-MONAI__MONAI-5686'],
               'pydantic/pydantic': by_case['10_pydantic__pydantic-8511'],
               'getmoto/moto': by_case['15_getmoto__moto-5960'],
               'conan-io/conan': by_case['20_conan-io__conan-15121']}
    rows = []
    for f in sorted((DATA / 'sources').glob('lite_rows_*.json')):
        batch = read(f)
        rows.extend(x['row'] for x in batch['rows'] if not x.get('truncated_cells'))
    if len({x['instance_id'] for x in rows}) != 230:
        raise ValueError('Expected all 230 untruncated official Lite rows')
    old = {}
    audit = []
    for folder in sorted((SWE / 'selection/cases').iterdir()):
        task = read(folder / 'task_environment.json')
        evaluator = read(folder / 'evaluator_only/reference_and_tests.json')
        old[folder.name] = (task, evaluator)
        reason = 'Candidate for fresh-base validation' if folder.name in EXISTING else 'No compatible prepared local image; reserve'
        if folder.name.startswith('11_'):
            reason = 'Quarantined: historical original reproduction timeout and supplemental skipped test; requires dedicated repair'
        audit.append({'case': folder.name, 'instance_id': task['instance_id'], 'repo': task['repo'],
                      'prior_source_success': True, 'reason': reason, 'included_from_old20': folder.name in EXISTING})
    write(DATA / 'old20_audit.json', audit)
    old_ids = {t['instance_id'] for t, _ in old.values()}
    write(DATA / 'candidate_index.json', [{'instance_id': r['instance_id'], 'repo': r['repo'],
          'base_commit': r['base_commit'], 'version': r['version'], 'already_in_old20': r['instance_id'] in old_ids,
          'selected_for_validation': r['instance_id'] in NEW,
          'reason': 'Selected without arm results' if r['instance_id'] in NEW else 'Reserve; not environment-qualified'} for r in rows])
    candidates = [(case, *old[case], True) for case in EXISTING]
    for row in rows:
        if row['instance_id'] in NEW:
            task = {k: row[k] for k in ('instance_id', 'repo', 'base_commit', 'version', 'problem_statement')}
            evaluator = {k: row[k] for k in ('patch', 'test_patch', 'FAIL_TO_PASS', 'PASS_TO_PASS')}
            candidates.append(('new_' + row['instance_id'], task, evaluator, False))
    for case, task, evaluator, historical in candidates:
        if args.only and case not in args.only:
            continue
        path = DATA / 'validation' / case / 'readiness.json'
        if args.retry_failed and path.parent.exists() and (not path.exists() or not read(path)['ready']):
            archive = DATA / 'preparation_attempts' / (case + '_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%f'))
            archive.parent.mkdir(parents=True, exist_ok=True)
            path.parent.rename(archive)
        if args.resume and path.exists():
            result = read(path)
        else:
            result = qualify(case, task, evaluator, by_repo[task['repo']], historical=historical)
        print(json.dumps({'case': case, 'ready': result['ready'], 'reason': result['reason']}, ensure_ascii=False), flush=True)
        records = [read(f) for f in sorted((DATA / 'validation').glob('*/readiness.json'))]
        artifacts = {str(f.relative_to(DATA)).replace('\\', '/'): digest(f)
                     for f in sorted((DATA / 'cases').rglob('*.json'))}
        for f in [*sorted((DATA / 'sources').glob('*.json')), DATA / 'candidate_index.json', DATA / 'old20_audit.json']:
            artifacts[str(f.relative_to(DATA)).replace('\\', '/')] = digest(f)
        for f in [*sorted((DATA / 'validation').glob('*/baseline/score.json')),
                  *sorted((DATA / 'validation').glob('*/reference_control/score.json')),
                  *sorted((DATA / 'validation').glob('*/readiness.json'))]:
            artifacts[str(f.relative_to(DATA)).replace('\\', '/')] = digest(f)
        write(DATA / 'release.lock.json', {'version': 'dag-loop-fresh-v1',
              'prepared_utc': datetime.now(timezone.utc).isoformat(),
              'source': read(DATA / 'sources/lite_hub_metadata.json'), 'official_lite_candidates': len(rows),
              'old20_reviewed': len(audit), 'ready_cases': [r['case'] for r in records if r['ready']],
              'excluded_or_pending': [r for r in records if not r['ready']],
              'artifacts': artifacts, 'model_api_calls': 0,
              'gold_patch_policy': 'Reference patches used only for independent positive-control tests; never model inputs'})


if __name__ == '__main__':
    main()
