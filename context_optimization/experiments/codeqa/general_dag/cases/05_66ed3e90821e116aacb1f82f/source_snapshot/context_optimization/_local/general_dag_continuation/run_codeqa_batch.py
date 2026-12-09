"""Ten-case batch matching the frozen local RLM selection; preview by default."""
import argparse
import json
from pathlib import Path
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_codeqa_retry as runner
from codeqa_policy import policy

HERE = Path(__file__).resolve().parent


def prepare(out):
    e = runner.experiment
    manifest = e.verify_data(e.DATA)
    rlm_plan = HERE.parent / 'codeqa_rlm_20261209/rlm_batch10/plan.json'
    reference = e.read(rlm_plan)
    cases = [r['case'] for r in reference['cases']]
    assert len(cases) == 10 and len(set(cases)) == 10
    records = {r['case']: r for r in manifest['records']}
    for row in reference['cases']:
        assert records[row['case']]['context_sha256'] == row['context_sha256']
    config = e.read(HERE / 'codeqa_config.json')
    sources = [HERE / name for name in ('run_codeqa_batch.py', 'run_codeqa_retry.py', 'codeqa_policy.py', 'codeqa_config.json')]
    sources += [Path(runner.continuation.__file__), Path(runner.continuation.__file__).with_name('legacy_runtime.py')]
    sources += e.source_paths()
    plan = {'cases': cases, 'config': config, 'rlm_plan_sha256': e.digest(rlm_plan),
            'source_sha256': {str(p.relative_to(runner.REPO)): e.digest(p) for p in dict.fromkeys(sources)},
            'selection': 'Exactly the same ten cases as the frozen local RLM batch',
            'data_manifest_sha256': e.digest(e.DATA / 'manifest.json')}
    out.mkdir(parents=True, exist_ok=True)
    lock = out / 'plan.json'
    if lock.exists() and e.read(lock) != plan:
        raise RuntimeError('Batch source/config changed; use a new output directory')
    e.write(lock, plan)
    for case in cases:
        captured = []
        def preview(messages, tools):
            captured.append({'messages': messages, 'tools': tools})
            raise e.BudgetEnd('preview_only')
        result = policy('general_dag', e.task_text(case), preview, lambda *_: {}, config)
        assert result['status'] == 'preview_only' and len(captured) == 1
        e.write(out / 'previews' / (case + '.json'), captured[0])
    return plan


def aggregate(out, plan):
    rows = [runner.experiment.read(out / 'cases' / case / 'summary.json')
            for case in plan['cases'] if (out / 'cases' / case / 'summary.json').exists()]
    result = {'planned': len(plan['cases']), 'attempted': len(rows),
              'concluded': sum(r['status'] == 'concluded' for r in rows),
              'correct': sum(r.get('correct') is True for r in rows), 'cases': rows}
    runner.experiment.write(out / 'summary.json', result)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    out = args.output or HERE / 'batch_runs' / time.strftime('%Y%m%d_%H%M%S')
    plan = prepare(out)
    print(json.dumps({'output': str(out), 'cases': plan['cases'], 'model_requests_enabled': args.run}), flush=True)
    if not args.run:
        return
    for case in plan['cases']:
        target = out / 'cases' / case
        if target.exists():
            summary = target / 'summary.json'
            if not summary.exists():
                raise RuntimeError('Incomplete attempt retained; review before continuing: ' + case)
            previous = runner.experiment.read(summary)
            if previous['status'] != 'concluded':
                raise RuntimeError('Failed attempt retained; no automatic retry: ' + case)
            continue
        result = runner.run_case(case, target)
        aggregate(out, plan)
        if result['status'] != 'concluded':
            raise RuntimeError('Batch stopped on failure; evidence retained: ' + case)
    print(json.dumps(aggregate(out, plan), ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
