"""Extend the committed Voting@3 pool to Voting@5, generating only samples 4 and 5."""
import argparse
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time

from . import runner

HERE = Path(__file__).resolve().parent


def summary(rows):
    combined = runner.summarize(rows, 50)
    combined['method'] = 'voting@5'
    extras = [s for row in rows for s in row['samples'] if s['sample_index'] in (4, 5)]
    combined['incremental_model_calls'] = sum(s['model_calls'] for s in extras)
    combined['incremental_environment_calls'] = sum(s['environment_calls'] for s in extras)
    combined['incremental_usage'] = {k: sum(s['usage'].get(k, 0) for s in extras) for k in runner.USAGE_KEYS}
    superseded = [s for row in rows for s in row.get('superseded_samples', [])]
    combined['superseded_usage'] = {k: sum(s['usage'].get(k, 0) for s in superseded) for k in runner.USAGE_KEYS}
    combined['actual_incremental_usage'] = {k: combined['incremental_usage'][k] + combined['superseded_usage'][k] for k in runner.USAGE_KEYS}
    combined['replacement_attempts'] = len(superseded)
    combined['actual_incremental_model_calls'] = combined['incremental_model_calls'] + sum(s['model_calls'] for s in superseded)
    return combined


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--run', action='store_true')
    parser.add_argument('--key-stdin', action='store_true')
    parser.add_argument('--resume', type=Path, help='Continue an existing partial extension without repeating completed tasks')
    args = parser.parse_args()
    reference_path = HERE / 'results.json'
    reference = json.loads(reference_path.read_text(encoding='utf-8'))
    if reference['completed'] != 50 or reference['method'] != 'voting@3':
        raise ValueError('Expected the completed committed Voting@3 pool')
    selected = runner.select_cases(50, 1)
    if [row['case'] for row in selected] != [row['case'] for row in reference['cases']]:
        raise ValueError('Reference does not match the frozen sample order')
    previous = json.loads((HERE / 'runs' / reference['batches'][-1] / 'protocol.json').read_text(encoding='utf-8'))
    config = deepcopy(previous['config'])
    # Execution parameters stay exactly as used in Voting@3; the protocol stores the new aggregation separately.
    paths = [Path(runner.base.__file__), runner.base.HERE / 'client.py', runner.base.HERE / 'codeqa_adapter.py',
             runner.base.HERE / 'config.json', runner.base.CORE / 'runtime.py', runner.base.CORE / 'worker_prompt.txt']
    for source in paths:
        if hashlib.sha256(source.read_bytes()).hexdigest() != previous['source_hashes'][source.name]:
            raise ValueError('Single-loop implementation changed: ' + str(source))
    frozen = runner.comparison_sources()
    frozen[str(reference_path)] = hashlib.sha256(reference_path.read_bytes()).hexdigest()
    saved_rows, saved_elapsed = [], 0.0
    if args.resume:
        saved_protocol = json.loads((args.resume / 'protocol.json').read_text(encoding='utf-8'))
        if saved_protocol['per_rollout_config'] != config or saved_protocol['reference_sha256'] != frozen[str(reference_path)]:
            raise ValueError('Resume would change configuration or original candidate pool')
        runner.check_sources({name: digest for name, digest in saved_protocol['dependencies'].items()
                              if Path(name).resolve() != Path(__file__).resolve()})
        saved = json.loads((args.resume / 'summary.json').read_text(encoding='utf-8'))
        saved_rows, saved_elapsed = saved['cases'], saved['elapsed_seconds']
        if [row['case'] for row in saved_rows] != [row['case'] for row in selected[:len(saved_rows)]]:
            raise ValueError('Completed cases are not a frozen prefix')
        for row in saved_rows:
            if json.loads((args.resume / row['case'] / 'vote.json').read_text(encoding='utf-8')) != row:
                raise ValueError('Saved vote changed: ' + row['case'])
    if args.preflight:
        print(json.dumps({'passed': True, 'questions': 50, 'reused_rollouts': 150, 'new_rollouts': 100,
                          'new_sample_indices': [4, 5], 'temperature': config['temperature'], 'top_p': config['top_p'],
                          'already_completed': len(saved_rows), 'remaining_cases': 50 - len(saved_rows)}))
        return
    key = (getpass('API key (not saved): ').strip() if sys.stdin.isatty() else sys.stdin.readline().strip()) if args.key_stdin else os.environ.get('PARATERA_API_KEY', '').strip()
    if not key:
        raise ValueError('Missing API credential; no requests made')
    if config['base_url'] != 'https://llmapi.paratera.com/v1':
        raise ValueError('Unexpected endpoint')
    subprocess.run(['docker', 'info', '--format', '{{.ServerVersion}}'], check=True, capture_output=True, timeout=20)
    root = args.resume or HERE / 'runs' / ('voting5_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    if args.resume:
        shutil.copy2(root / 'summary.json', root / 'summary_before_resume.json')
        shutil.copy2(__file__, root / 'resume_extend.py')
        runner.base.write(root / 'RESUMED.json', {'completed_cases_preserved': len(saved_rows),
            'continue_at': selected[len(saved_rows)]['case'], 'configuration_unchanged': True,
            'user_authorized': 'Continue after the user-authorized single replacement of case 07 sample 5; preserve the original timeout record and all completed tasks.',
            'controller_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(), 'dependencies': frozen})
    else:
        root.mkdir(parents=True, exist_ok=False)
        shutil.copy2(__file__, root / 'extend.py')
        runner.base.write(root / 'protocol.json', {'method': 'voting@5', 'selection': selected,
        'per_rollout_config': config, 'aggregation_samples': 5, 'new_sample_indices': [4, 5],
        'parallel_processes_per_case': 2, 'reference': '../../results.json',
        'reference_sha256': frozen[str(reference_path)], 'dependencies': frozen,
        'source_sha256': hashlib.sha256(Path(__file__).read_bytes()).hexdigest(),
        'tie_break': 'earliest sample among maximum-count valid choices',
            'user_authorized': 'After committing and merging Voting@3, add two independent samples to every task; retain original three.'})
    print('RUN_DIR ' + str(root), flush=True)
    started = time.perf_counter()
    rows = deepcopy(saved_rows)
    for item, old in list(zip(selected, reference['cases']))[len(saved_rows):]:
        case = item['case']
        try:
            runner.check_sources(frozen)
            context_path = runner.DATA / 'cases' / case / 'public/context.txt'
            if hashlib.sha256(context_path.read_bytes()).hexdigest() != item['context_sha256']:
                raise RuntimeError('Public input changed: ' + case)
            if hashlib.sha256(runner.task_text(case).encode()).hexdigest() != item['task_sha256']:
                raise RuntimeError('Task wording changed: ' + case)
        except Exception as exc:
            runner.base.write(root / 'STOPPED.json', {'case': case, 'reason': str(exc)})
            raise
        print('START ' + case, flush=True)
        context, task = context_path.read_text(encoding='utf-8'), runner.task_text(case)
        with ProcessPoolExecutor(max_workers=2) as pool:
            futures = [pool.submit(runner.worker, i, config, key, str(root / case / ('sample_%02d' % i)),
                                   context, task, case, str(runner.DATA)) for i in (4, 5)]
            extra = [future.result() for future in futures]
        samples = deepcopy(old['samples']) + extra
        voted = runner.aggregate(samples)
        voted.update(case=case, expected=old['expected'], correct=voted['predicted'] is not None and voted['predicted'] == old['expected'],
                     samples=samples, voting3_predicted=old['predicted'], voting3_correct=old['correct'], reference_record=old['record'])
        rows.append(voted)
        runner.base.write(root / case / 'vote.json', voted)
        totals = summary(rows)
        totals['elapsed_seconds'] = saved_elapsed + time.perf_counter() - started
        runner.base.write(root / 'summary.json', totals)
        print(json.dumps({'completed': len(rows), 'case': case, 'votes': voted['counts'],
                          'correct': voted['correct'], 'tie': voted['tie'],
                          'cumulative_correct': totals['correct'], 'incremental_tokens': totals['incremental_usage']['total_tokens']}), flush=True)
        problems = []
        try:
            runner.check_sources(frozen)
        except RuntimeError as exc:
            problems.append(str(exc))
        for sample in extra:
            if (sample['status'] != 'concluded' and sample.get('error_type') != 'BudgetExceeded') or sample.get('cleanup_error'):
                problems.append('Execution/infrastructure failure in sample ' + str(sample['sample_index']))
            folder = root / case / ('sample_%02d' % sample['sample_index']) / 'provider'
            for path in folder.glob('*.json'):
                call = json.loads(path.read_text(encoding='utf-8'))
                if any(call['request'].get(k) != config.get(k) for k in ('model', 'thinking', 'temperature', 'top_p', 'max_tokens')):
                    problems.append('Request parameter drift: ' + str(path))
                if 'response' not in call or call['response'].get('model') != config['model']:
                    problems.append('Provider failure/model drift: ' + str(path))
        if problems:
            runner.base.write(root / 'STOPPED.json', {'case': case, 'problems': problems})
            raise RuntimeError('Stopped for comparison-affecting anomalies')
    print('DONE ' + str(root), flush=True)


if __name__ == '__main__':
    main()
