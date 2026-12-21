"""Authorized sequential cases 16-50 with comparison-integrity stop checks."""
import argparse
from datetime import datetime, timezone
from getpass import getpass
from pathlib import Path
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
    previous = json.loads((run.HERE / 'runs/review-ten-20261221T112258416816Z/protocol.json').read_text(encoding='utf-8'))
    for name in ('run.py', 'single_prompt.txt', 'config.json'):
        if hashlib.sha256((run.HERE / name).read_bytes()).hexdigest() != previous['reviewed_source_hashes'][name]:
            raise ValueError('Comparison-affecting source drift: ' + name)
    dependency_hashes = {}
    for module in list(sys.modules.values()):
        file = getattr(module, '__file__', None)
        if file and Path(file).suffix == '.py' and Path(file).resolve().is_relative_to(run.ROOT.resolve()):
            dependency_hashes[str(Path(file).resolve())] = hashlib.sha256(Path(file).read_bytes()).hexdigest()
    config = json.loads((run.HERE / 'config.json').read_text(encoding='utf-8'))
    effective = dict(config, formal_experiment_enabled=True)
    if effective != previous['config']:
        raise ValueError('Comparison-affecting configuration drift')
    records = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records'][15:50]
    selected = []
    for row in records:
        source = DATA / 'cases' / row['case'] / 'public/context.txt'
        if hashlib.sha256(source.read_bytes()).hexdigest() != row['context_sha256']:
            raise ValueError('Input changed: ' + row['case'])
        selected.append({**row, 'task_sha256': hashlib.sha256(task_text(row['case']).encode()).hexdigest()})
    if args.preflight:
        print(json.dumps({'passed': True, 'questions': 35, 'temperature': config['temperature'],
                          'reviewed_files_match': True, 'transport': config['response_transport']}))
        return
    key = sys.stdin.readline().strip() if args.key_stdin else getpass('API key (not saved): ')
    if not key:
        raise ValueError('Missing API key')
    root = run.HERE / 'runs' / ('review-last35-' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    config['formal_experiment_enabled'] = True
    run.write(root / 'protocol.json', {'selection': selected, 'config': config,
              'reviewed_source_hashes': review['files'], 'dependency_hashes': dependency_hashes, 'attempts_per_case': 1,
              'order': 'frozen manifest cases 16-50, sequential',
              'user_authorized': 'remaining 35 cases; unchanged implementation and settings; stop and ask on comparison-affecting anomalies'})
    print('RUN_DIR ' + str(root), flush=True)
    results = []
    for row in selected:
        case = row['case']
        for name in ('run.py', 'single_prompt.txt', 'config.json'):
            if hashlib.sha256((run.HERE / name).read_bytes()).hexdigest() != previous['reviewed_source_hashes'][name]:
                run.write(root / 'STOPPED.json', {'reason': 'source drift', 'file': name, 'before_case': case})
                raise SystemExit('STOPPED: comparison-affecting source drift; ask user before continuing')
        for file, digest in dependency_hashes.items():
            if hashlib.sha256(Path(file).read_bytes()).hexdigest() != digest:
                run.write(root / 'STOPPED.json', {'reason': 'dependency drift', 'file': file, 'before_case': case})
                raise SystemExit('STOPPED: dependency drift; ask user before continuing')
        if hashlib.sha256((DATA / 'cases' / case / 'public/context.txt').read_bytes()).hexdigest() != row['context_sha256']:
            run.write(root / 'STOPPED.json', {'reason': 'input drift', 'before_case': case})
            raise SystemExit('STOPPED: input drift; ask user before continuing')
        print('START ' + case, flush=True)
        context = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
        results.append(run.run_arm('single_loop', config, key, root / case, context,
                                   task_text(case), case=case, dataset=DATA))
        run.write(root / 'summary.json', {'completed': len(results), 'planned': 35,
                  'correct': sum(r['correct'] for r in results), 'results': results})
        last = results[-1]
        if (last['status'] != 'concluded' and last.get('error_type') != 'BudgetExceeded') or last.get('cleanup_error'):
            run.write(root / 'STOPPED.json', {'reason': 'execution or infrastructure anomaly', 'case': case, 'result': last})
            raise SystemExit('STOPPED: execution anomaly; ask user before continuing')
        for record in (root / case / 'provider').glob('*.json'):
            call = json.loads(record.read_text(encoding='utf-8'))
            if 'response' not in call:
                continue
            request = call['request']
            if (request['temperature'] != 0 or request['thinking'] != {'type': 'disabled'}
                    or call['response'].get('model') != config['model']):
                run.write(root / 'STOPPED.json', {'reason': 'model parameter or identity drift', 'case': case, 'record': record.name})
                raise SystemExit('STOPPED: model drift; ask user before continuing')


if __name__ == '__main__':
    main()
