"""Voting@3 on a frozen contiguous CodeQA range, three isolated processes per case."""
import argparse
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from copy import deepcopy
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

from context_optimization.experiments.codeqa.ordinary_loop import runner as base
from context_optimization.experiments.codeqa.ordinary_loop.codeqa_adapter import DATA, task_text

from .loop.runtime import run as frozen_single

HERE = Path(__file__).resolve().parent
LOOP = HERE / 'loop'
USAGE_KEYS = ('prompt_tokens', 'completion_tokens', 'total_tokens')


def aggregate(results):
    """Count parsed choices only; deterministic ties use preassigned sample order."""
    ordered = sorted(results, key=lambda row: row['sample_index'])
    choices = [row.get('predicted') for row in ordered
               if row.get('status') == 'concluded' and row.get('predicted') in ('A', 'B', 'C', 'D')]
    counts = Counter(choices)
    tied = [choice for choice, count in counts.items() if count == max(counts.values())] if counts else []
    winner = next((choice for choice in choices if choice in tied), None)
    return {'predicted': winner, 'counts': dict(counts), 'tie': len(tied) > 1,
            'tied_choices': tied, 'valid_votes': len(choices), 'invalid_votes': len(ordered) - len(choices)}


def worker(sample_index, config, key, output, context, task, case, dataset):
    # Each process has its own module globals, client, budget, container and REPL.
    base.CORE, base.single = LOOP, frozen_single
    result = base.run_case(deepcopy(config), key, Path(output), context, task,
                          case=case, dataset=Path(dataset))
    return {**result, 'sample_index': sample_index, 'worker_pid': os.getpid()}


def select_cases(count=3, start=1):
    if start < 1 or start + count - 1 > 50:
        raise ValueError('Selected range must stay within frozen final50')
    manifest = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))
    selected = []
    for row in manifest['records'][start - 1:start - 1 + count]:
        case = row['case']
        public = DATA / 'cases' / case / 'public'
        digest = hashlib.sha256((public / 'context.txt').read_bytes()).hexdigest()
        if digest != row['context_sha256']:
            raise ValueError('Public input hash differs: ' + case)
        if not (DATA / 'cases' / case / 'evaluator_only.json').is_file():
            raise ValueError('Missing evaluator record: ' + case)
        selected.append({'case': case, 'context_sha256': digest,
                         'task_sha256': hashlib.sha256(task_text(case).encode()).hexdigest()})
    if len(selected) != count:
        raise ValueError('Unexpected frozen case count')
    return selected


def summarize(rows, planned=3):
    return {'method': 'voting@3', 'completed': len(rows), 'planned': planned,
            'correct': sum(row['correct'] for row in rows),
            'accuracy': sum(row['correct'] for row in rows) / len(rows) if rows else None,
            'ties': sum(row['tie'] for row in rows),
            'failed_rollouts': sum(r['status'] != 'concluded' for row in rows for r in row['samples']),
            'model_calls': sum(r['model_calls'] for row in rows for r in row['samples']),
            'environment_calls': sum(r['environment_calls'] for row in rows for r in row['samples']),
            'usage': {k: sum(r['usage'].get(k, 0) for row in rows for r in row['samples']) for k in USAGE_KEYS},
            'cases': rows}


def comparison_sources():
    result = {}
    for module in list(sys.modules.values()):
        filename = getattr(module, '__file__', None)
        if filename and Path(filename).suffix == '.py':
            source = Path(filename).resolve()
            if source.is_relative_to(base.ROOT.resolve()):
                result[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    result[str(LOOP / 'worker_prompt.txt')] = hashlib.sha256((LOOP / 'worker_prompt.txt').read_bytes()).hexdigest()
    return result


def reference_digest(source):
    """Verify original bytes after reversing only recorded import/path relocation."""
    data = source.read_bytes()
    if source.resolve() == Path(base.__file__).resolve():
        for original, relocated in [('from context_optimization.ordinary_loop.runtime import', 'from .loop.runtime import'), ('from context_optimization.ordinary_loop.request_contract import', 'from .loop.request_contract import'), ("CORE = ROOT / 'context_optimization/ordinary_loop'", "CORE = HERE / 'loop'")]:
            data = data.replace(relocated.encode(), original.encode())
    return hashlib.sha256(data).hexdigest()


def check_sources(expected):
    changed = [name for name, digest in expected.items()
               if not Path(name).is_file() or hashlib.sha256(Path(name).read_bytes()).hexdigest() != digest]
    if changed:
        raise RuntimeError('Comparison-affecting source drift: ' + ', '.join(changed))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--first', type=int, choices=[3, 10, 37], required=True, help='Number of consecutive cases')
    parser.add_argument('--start', type=int, default=1, help='One-based frozen-manifest start position')
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--run', action='store_true')
    parser.add_argument('--key-stdin', action='store_true')
    parser.add_argument('--key-file', type=Path, help='Existing user-provided key file; contents are never logged')
    args = parser.parse_args()
    selected = select_cases(args.first, args.start)
    config = json.loads((base.HERE / 'config.json').read_text(encoding='utf-8'))
    config.update(temperature=1.0, top_p=0.9, arms=['single_loop'], formal_experiment_enabled=True)
    config['voting'] = {'samples': 3, 'parallel_processes_per_case': 3,
                        'case_order': f'frozen positions {args.start}-{args.start + args.first - 1}, sequential',
                        'tie_break': 'earliest sample among maximum-count valid choices',
                        'invalid_answer': 'abstain; all invalid is incorrect', 'network_retries': 0}
    # Extend only the range; compare the executed single-loop code and effective settings.
    if args.first == 37:
        reference = json.loads((HERE / 'runs/voting3_20261221T121230661934Z/protocol.json').read_text(encoding='utf-8'))
        previous = deepcopy(reference['config'])
        current = deepcopy(config)
        previous['voting'].pop('case_order')
        current['voting'].pop('case_order')
        if current != previous:
            raise ValueError('Comparison-affecting configuration differs from previous ten cases')
        paths = [Path(base.__file__), base.HERE / 'client.py', base.HERE / 'codeqa_adapter.py',
                 base.HERE / 'config.json', LOOP / 'runtime.py', LOOP / 'worker_prompt.txt']
        for source in paths:
            if reference_digest(source) != reference['source_hashes'][source.name]:
                raise ValueError('Comparison-affecting source differs from previous ten cases: ' + str(source))
    frozen_sources = comparison_sources()
    if args.preflight:
        print(json.dumps({'passed': True, 'selection': selected, 'config': config}, ensure_ascii=True))
        return
    key = (getpass('API key (not saved): ').strip() if sys.stdin.isatty() else sys.stdin.readline().strip()) if args.key_stdin else (args.key_file.read_text(encoding='utf-8').strip() if args.key_file else os.environ.get('PARATERA_API_KEY', '').strip())
    if not key:
        raise ValueError('Set PARATERA_API_KEY or pass an existing --key-file; no requests made')
    if config['base_url'] != 'https://llmapi.paratera.com/v1':
        raise ValueError('Unexpected endpoint')
    # Check Docker before any model requests.
    import subprocess
    subprocess.run(['docker', 'info', '--format', '{{.ServerVersion}}'], check=True, capture_output=True, timeout=20)
    root = HERE / 'runs' / ('voting3_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    root.mkdir(parents=True, exist_ok=False)
    code_files = [Path(__file__), Path(base.__file__), base.HERE / 'client.py', base.HERE / 'codeqa_adapter.py', base.HERE / 'config.json', LOOP / 'runtime.py', LOOP / 'worker_prompt.txt']
    snapshot_names = {source: ('voting_runner.py' if source == Path(__file__) else source.name) for source in code_files}
    for source in code_files:
        shutil.copy2(source, root / snapshot_names[source])
    base.write(root / 'protocol.json', {'method': 'voting@3', 'selection': selected, 'config': config,
        'user_authorized': f'frozen positions {args.start}-{args.start + args.first - 1}; three independent single loops per case in parallel; latest 27/50 implementation',
        'dependency_hashes': frozen_sources,
        'source_hashes': {snapshot_names[p]: hashlib.sha256(p.read_bytes()).hexdigest() for p in code_files}})
    print('RUN_DIR ' + str(root), flush=True)
    started = time.perf_counter()
    rows = []
    # Fresh processes for every case prevent state from surviving across tasks.
    for row in selected:
        case = row['case']
        try:
            check_sources(frozen_sources)
            if hashlib.sha256((DATA / 'cases' / case / 'public/context.txt').read_bytes()).hexdigest() != row['context_sha256']:
                raise RuntimeError('Public input changed: ' + case)
            if hashlib.sha256(task_text(case).encode()).hexdigest() != row['task_sha256']:
                raise RuntimeError('Task wording changed: ' + case)
        except Exception as exc:
            base.write(root / 'STOPPED.json', {'case': case, 'reason': str(exc)})
            raise
        print('START ' + case, flush=True)
        context = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
        task = task_text(case)
        with ProcessPoolExecutor(max_workers=3) as pool:
            futures = [pool.submit(worker, index, config, key, str(root / case / ('sample_%02d' % index)),
                                   context, task, case, str(DATA)) for index in (1, 2, 3)]
            samples = [future.result() for future in futures]
        voted = aggregate(samples)
        # Only evaluate the chosen answer after aggregation; gold cannot break ties.
        expected = json.loads((DATA / 'cases' / case / 'evaluator_only.json').read_text(encoding='utf-8'))['answer']
        voted.update(case=case, expected=expected,
                     correct=voted['predicted'] is not None and voted['predicted'] == expected, samples=samples)
        rows.append(voted)
        base.write(root / case / 'vote.json', voted)
        summary = summarize(rows, args.first)
        summary['elapsed_seconds'] = time.perf_counter() - started
        base.write(root / 'summary.json', summary)
        print(json.dumps({'completed': len(rows), 'case': case, 'counts': voted['counts'],
                          'predicted': voted['predicted'], 'tie': voted['tie'],
                          'correct': voted['correct'], 'total_tokens': summary['usage']['total_tokens']}), flush=True)
        problems = []
        try:
            check_sources(frozen_sources)
        except RuntimeError as exc:
            problems.append(str(exc))
        for sample in samples:
            if (sample['status'] != 'concluded' and sample.get('error_type') != 'BudgetExceeded') or sample.get('cleanup_error'):
                problems.append('Execution or infrastructure failure in sample ' + str(sample['sample_index']))
            directory = root / case / ('sample_%02d' % sample['sample_index']) / 'provider'
            for path in directory.glob('*.json'):
                recorded = json.loads(path.read_text(encoding='utf-8'))
                request = recorded['request']
                if any(request.get(name) != config.get(name) for name in ('model', 'thinking', 'temperature', 'top_p', 'max_tokens')):
                    problems.append('Request parameter drift in ' + str(path))
                if 'response' not in recorded or recorded['response'].get('model') != config['model']:
                    problems.append('Provider failure or model drift in ' + str(path))
        if problems:
            base.write(root / 'STOPPED.json', {'case': case, 'problems': problems})
            raise RuntimeError('Stopped for comparison-affecting anomalies; see STOPPED.json')
    print('DONE ' + str(root), flush=True)


if __name__ == '__main__':
    main()
