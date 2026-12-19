"""Run selected CodeQA cases concurrently with isolated nodes and recorded evidence."""
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
from getpass import getpass
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import sys
import time

from .source_layout import source_file

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from context_optimization.experiments.codeqa.question_dag import run_case
from context_optimization.experiments.codeqa.question_dag.audit_run import audit
from context_optimization.experiments.codeqa.question_dag.analyze_repetition import analyze


def save(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--selection', type=Path, required=True)
    parser.add_argument('--label', default='batch')
    parser.add_argument('--gate-count', type=int, default=0)
    args = parser.parse_args()
    if not args.label or any(not (c.isalnum() or c in '_-') for c in args.label):
        parser.error('label must contain only letters, digits, underscores or hyphens')
    selection_path = args.selection if args.selection.is_absolute() else HERE / args.selection
    selection = json.loads(selection_path.read_text(encoding='utf-8'))
    cases = selection['cases']
    if not 0 <= args.gate_count <= len(cases):
        parser.error('gate-count must be between zero and the selected case count')
    for name, expected in selection.get('source_sha256', {}).items():
        if hashlib.sha256((source_file(name)).read_bytes()).hexdigest() != expected:
            raise ValueError('Selection source hash mismatch: ' + name)
    key = os.environ.get('PARATERA_API_KEY') or getpass('Paratera API key (hidden; not saved): ')
    if not key.strip():
        raise RuntimeError('Missing credential; no requests sent')
    batch = HERE / 'batches' / (args.label + '_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    batch.mkdir(parents=True)
    for name in ['run_batch.py', 'audit_run.py', 'analyze_repetition.py']:
        shutil.copyfile(source_file(name), batch / name)
    save(batch / 'selection.json', selection)
    save(batch / 'protocol.json', {
        'cases': cases, 'case_workers': selection['case_workers'], 'node_workers': selection['node_workers'],
        'initial_review_cohort': args.gate_count,
        'retries': 0, 'invalid_mixed_actions': 'Runtime rejects every action, explains error, same node corrects within normal turn/model budget.',
        'authorization': selection.get('authorization', 'User authorized selected tasks/code to prior Paratera endpoint; thinking disabled; all artifacts local.'),
        'source_sha256': {name: hashlib.sha256((source_file(name)).read_bytes()).hexdigest() for name in
            ['source_layout.py', 'general_dag/runtime.py', 'general_dag/findings.py', 'general_dag/prompts_en.md', 'request_contract.py', 'run_case.py', 'checkpoint.py', 'client.py', 'codeqa_config.json', 'codeqa_adapter.py', 'repl_environment.py', 'repl_bridge.py', 'rlm_repl_vendor/manifest.json']},
        'credential_saved': False, 'historical_answers_sent_to_model': False})
    save(batch / 'results.json', [])
    print('BATCH_DIR', batch, flush=True)
    old_key = os.environ.get('PARATERA_API_KEY')
    os.environ['PARATERA_API_KEY'] = key.strip()
    rows = []

    def work(case):
        if (batch / 'STOP').exists():
            return {'case': case, 'status': 'not_started', 'reason': 'Stopped before starting this case; no model request.'}
        print('START_CASE', case, flush=True)
        row = {'case': case}
        try:
            for name, expected in selection.get('source_sha256', {}).items():
                if hashlib.sha256((source_file(name)).read_bytes()).hexdigest() != expected:
                    raise ValueError('Frozen batch source changed: ' + name)
            row['exit_code'] = run_case.main(['--case', case, '--output-root', str(batch / 'cases')])
            folders = list((batch / 'cases').glob(case + '_*'))
            if len(folders) != 1:
                raise RuntimeError('Expected exactly one run per selected case')
            row.update(json.loads((folders[0] / 'result.json').read_text(encoding='utf-8')))
            row['run'] = str(folders[0].resolve())
            value = audit(folders[0])
            save(folders[0] / 'handoff_audit.json', value)
            row.update(value)
            repetition = analyze(folders[0])
            save(folders[0] / 'repetition_analysis.json', repetition)
            row['repetition'] = {k: repetition[k] for k in ['exact_duplicate_executions', 'largest_same_call_count', 'turn_limited_nodes', 'finalizer_state_edit_attempts', 'finalizer_state_edits']}
        except Exception as exc:
            row['batch_error'] = type(exc).__name__ + ': ' + str(exc)
        print('END_CASE', case, json.dumps({k: row.get(k) for k in ['status', 'predicted', 'correct', 'split_and_answer_confirmed', 'mixed_control_rejections', 'batch_error']}), flush=True)
        return row

    stopped = False
    try:
        if args.gate_count:
            with ThreadPoolExecutor(max_workers=selection['case_workers']) as pool:
                futures = [pool.submit(work, case) for case in cases[:args.gate_count]]
                for future in as_completed(futures):
                    rows.append(future.result())
                    rows.sort(key=lambda r: cases.index(r['case']))
                    save(batch / 'results.json', rows)
            save(batch / 'gate_first3.json', rows)
            print('GATE_REVIEW_FIRST_COHORT', flush=True)
            while not (batch / 'CONTINUE_FIRST3').exists():
                if (batch / 'STOP').exists():
                    stopped = True
                    break
                time.sleep(0.5)
        if not stopped:
            with ThreadPoolExecutor(max_workers=selection['case_workers']) as pool:
                futures = [pool.submit(work, case) for case in cases[args.gate_count:]]
                for future in as_completed(futures):
                    rows.append(future.result())
                    rows.sort(key=lambda r: cases.index(r['case']))
                    save(batch / 'results.json', rows)
    finally:
        if old_key is None:
            os.environ.pop('PARATERA_API_KEY', None)
        else:
            os.environ['PARATERA_API_KEY'] = old_key
    print('BATCH_STOPPED' if stopped else 'BATCH_COMPLETE', batch, flush=True)


if __name__ == '__main__':
    main()
