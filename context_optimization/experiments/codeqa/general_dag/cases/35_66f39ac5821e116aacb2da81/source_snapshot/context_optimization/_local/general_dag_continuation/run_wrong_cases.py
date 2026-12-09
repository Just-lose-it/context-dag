"""Run selected previously wrong DAG cases once each, preserving comparison evidence."""
from pathlib import Path
import argparse
import getpass
import json
import os
import sys
import time
sys.path.insert(0, str(Path(__file__).resolve().parent))
import run_codeqa_retry as runner


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--run', action='store_true')
    parser.add_argument('--remaining', action='store_true', help='All frozen failures except the three already rerun')
    args = parser.parse_args()
    e = runner.experiment
    previous = sorted((e.HERE / 'results/cases').glob('*/general_dag/result.json'))
    if args.remaining:
        completed = e.read(runner.HERE / 'wrong_case_runs/20261209_175532/comparison.json')
        excluded = {row['current']['case'] for row in completed}
        selected = [e.read(p) for p in previous if e.read(p).get('correct') is False and e.read(p)['case'] not in excluded]
        selection = 'All frozen DAG wrong/failed cases, excluding the three already rerun; one attempt each'
    else:
        selected = [e.read(p) for p in previous if e.read(p).get('correct') is False and e.read(p)['status'] == 'concluded'][:3]
        selection = 'First three frozen concluded-but-wrong DAG cases in case-number order, one attempt each'
    out = runner.HERE / 'wrong_case_runs' / time.strftime('%Y%m%d_%H%M%S')
    out.mkdir(parents=True, exist_ok=False)
    e.write(out / 'plan.json', {'selection': selection, 'runner_sha256': e.digest(Path(__file__)),
            'cases': [r['case'] for r in selected], 'previous': selected,
            'config': e.read(runner.HERE / 'codeqa_config.json')})
    print('BATCH_OUTPUT=' + str(out), flush=True)
    print('CASES=' + ','.join(row['case'] for row in selected), flush=True)
    if not args.run:
        return
    if not os.environ.get('PARATERA_API_KEY'):
        os.environ['PARATERA_API_KEY'] = getpass.getpass('Paratera API key (hidden): ')
    rows = []
    for old in selected:
        result = runner.run_case(old['case'], out / 'cases' / old['case'])
        rows.append({'previous': {k: old.get(k) for k in ('case', 'predicted', 'expected', 'model_calls')}, 'current': result})
        e.write(out / 'comparison.json', rows)
        if result['status'] == 'infrastructure_failure' or result.get('infrastructure_status') not in (None, 'ok'):
            break
    print(json.dumps({'output': str(out), 'attempted': len(rows), 'correct': sum(r['current'].get('correct') is True for r in rows)}, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
