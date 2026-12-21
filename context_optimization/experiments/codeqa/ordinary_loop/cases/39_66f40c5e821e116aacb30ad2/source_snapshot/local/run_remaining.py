"""Sequential cases 11-50 using the exact validated first-ten implementation."""
import argparse
import hashlib
import json
from pathlib import Path
import sys
from datetime import datetime, timezone
from getpass import getpass

import run
from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import DATA
from run import task_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--key-stdin', action='store_true')
    args = parser.parse_args()
    first = run.HERE / 'runs/20261221T100543978696Z'
    previous = json.loads((first / 'protocol.json').read_text(encoding='utf-8'))
    config = json.loads((run.HERE / 'config.json').read_text(encoding='utf-8'))
    config['formal_experiment_enabled'] = True
    if config != previous['config']:
        raise ValueError('Configuration differs from completed first ten')
    snapshot = first / previous['selection'][0]['case'] / 'source_snapshot/local'
    for name in ('run.py', 'single_prompt.txt'):
        if (run.HERE / name).read_bytes() != (snapshot / name).read_bytes():
            raise ValueError('Implementation differs from completed first ten: ' + name)
    records = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records'][10:50]
    selected = []
    for row in records:
        source = DATA / 'cases' / row['case'] / 'public/context.txt'
        digest = hashlib.sha256(source.read_bytes()).hexdigest()
        if digest != row['context_sha256']:
            raise ValueError('Source hash mismatch: ' + row['case'])
        if not (DATA / 'cases' / row['case'] / 'evaluator_only.json').is_file():
            raise ValueError('Missing scoring record: ' + row['case'])
        selected.append({'case': row['case'], 'context_sha256': digest,
                         'task_sha256': hashlib.sha256(task_text(row['case']).encode()).hexdigest()})
    if len(selected) != 40:
        raise ValueError('Expected exactly forty remaining cases')
    if args.preflight:
        print(json.dumps({'preflight_passed': True, 'cases': len(selected),
                          'first': selected[0]['case'], 'last': selected[-1]['case'],
                          'same_config_and_implementation': True, 'temperature': config['temperature']}))
        return
    key = sys.stdin.readline().strip() if args.key_stdin else getpass('API key (not saved): ')
    if not key:
        raise ValueError('API key required')
    root = run.HERE / 'runs' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    run.write(root / 'protocol.json', {'selection': selected, 'config': config,
              'first_ten_run': str(first), 'order': 'frozen manifest cases 11-50, sequential',
              'attempts_per_case': 1, 'same_first_ten_implementation': True,
              'user_authorized': 'remaining forty single-loop cases, unchanged configuration, temperature zero'})
    print('RUN_DIR ' + str(root), flush=True)
    results = []
    for row in selected:
        case = row['case']
        print('START ' + case, flush=True)
        context = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
        results.append(run.run_arm('single_loop', config, key, root / case, context,
                                   task_text(case), case=case, dataset=DATA))
        run.write(root / 'summary.json', {'completed': len(results), 'planned': 40,
                  'correct': sum(r['correct'] for r in results), 'results': results})


if __name__ == '__main__':
    main()
