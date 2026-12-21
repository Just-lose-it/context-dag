"""Authorized ordered five-case check of the reviewed prompt and shared transport."""
import argparse
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
import sys

import run
from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import DATA
from run import task_text


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--key-stdin', action='store_true')
    args = parser.parse_args()
    review = json.loads((run.HERE / 'review_restore/verification.json').read_text(encoding='utf-8'))
    for name in ('run.py', 'single_prompt.txt', 'config.json'):
        if hashlib.sha256((run.HERE / name).read_bytes()).hexdigest() != review['files'][name]:
            raise ValueError('Reviewed file changed: ' + name)
    config = json.loads((run.HERE / 'config.json').read_text(encoding='utf-8'))
    records = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records'][:5]
    selected = []
    for row in records:
        source = DATA / 'cases' / row['case'] / 'public/context.txt'
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['context_sha256']:
            raise ValueError('Input changed: ' + row['case'])
        selected.append({**row, 'task_sha256': hashlib.sha256(task_text(row['case']).encode()).hexdigest()})
    if args.preflight:
        print(json.dumps({'passed': True, 'questions': 5, 'temperature': config['temperature'],
                          'reviewed_files_match': True, 'transport': config['response_transport']}))
        return
    key = sys.stdin.readline().strip() if args.key_stdin else getpass('API key (not saved): ')
    if not key:
        raise ValueError('Missing API key')
    root = run.HERE / 'runs' / ('review-five-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    config['formal_experiment_enabled'] = True
    run.write(root / 'protocol.json', {'selection': selected, 'config': config,
              'reviewed_source_hashes': review['files'], 'attempts_per_case': 1,
              'order': 'first five frozen manifest cases, sequential',
              'user_authorized': 'five-case functional check, restored full prompt and shared transport'})
    print('RUN_DIR ' + str(root), flush=True)
    results = []
    for row in selected:
        case = row['case']
        print('START ' + case, flush=True)
        context = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
        results.append(run.run_arm('single_loop', config, key, root / case, context,
                                   task_text(case), case=case, dataset=DATA))
        run.write(root / 'summary.json', {'completed': len(results), 'planned': 5,
                  'correct': sum(r['correct'] for r in results), 'results': results})


if __name__ == '__main__':
    main()
