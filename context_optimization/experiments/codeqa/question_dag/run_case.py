"""Run one CodeQA case with recorded provider calls and the isolated runtime."""
import argparse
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
import zipfile
from threading import Lock

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import DATA, task_text, build_codeqa, context_metadata
from context_optimization.general_dag_mend import runtime
from context_optimization.general_dag_mend.response_utils import extract_final_json, extract_numeric_choice
from context_optimization.general_dag_mend.request_contract import tool_call_options, decode_reply
from context_optimization.experiments.codeqa.question_dag import repl_environment as environment
from context_optimization.datasets.codeqa.evaluation import score_outcome
from context_optimization.experiments.codeqa.question_dag.client import Client
from context_optimization.general_dag_mend.recovery import RecoveryClient
from context_optimization.general_dag_mend.checkpoint import load_checkpoint

from .source_layout import CORE, source_file

HERE = Path(__file__).resolve().parent


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', default='25_66f3c219821e116aacb2eb4e')
    parser.add_argument('--output-root', type=Path, default=HERE / 'runs')
    recovery_args = parser.add_mutually_exclusive_group()
    recovery_args.add_argument('--resume-from', type=Path)
    recovery_args.add_argument('--continue-from', type=Path)
    parser.add_argument('--image', default='sha256:ccc7089399c8bb65dd1fb3ed6d55efa538a3f5e7fca3f5988ac3b5b87e593bf0')
    args = parser.parse_args(argv)
    config = json.loads((HERE / 'codeqa_config.json').read_text(encoding='utf-8'))
    if args.resume_from and config['max_workers'] > 1:
        raise ValueError('Exact ordered replay requires max_workers=1; parallel runs start fresh')
    key = os.environ.get(config['model']['api_key_env'], '').strip()
    if not key and sys.stdin.isatty():
        key = getpass('Paratera API key (input hidden; not saved): ').strip()
    if not key:
        raise RuntimeError('Missing credential environment variable; no request sent')
    task = task_text(args.case)
    prompts = {'worker': runtime.WORKER_PROMPT, 'summary': runtime.SUMMARY_PROMPT,
               'finalizer': runtime.FINALIZER_PROMPT, 'worker_init': runtime.WORKER_INIT_PROMPT,
               'finalizer_init': runtime.FINALIZER_INIT_PROMPT}
    checkpoint = load_checkpoint(args.continue_from, task, prompts) if args.continue_from else None
    if args.continue_from:
        previous_config = json.loads((args.continue_from / 'config.json').read_text(encoding='utf-8'))
        if previous_config != config:
            raise ValueError('Continuation requires unchanged model and execution settings')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = args.output_root / (args.case + '_' + stamp)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'provider').mkdir()
    snapshot = out / 'source_snapshot'; snapshot.mkdir()
    provenance = {}
    for name in ['run_case.py', 'source_layout.py', 'checkpoint.py', 'codeqa_adapter.py', 'codeqa_config.json', 'request_contract.py', 'repl_environment.py', 'repl_bridge.py', 'general_dag/prompts_en.md', 'general_dag/prompts.py',
                 'general_dag/runtime.py', 'general_dag/findings.py', 'general_dag/legacy_runtime.py', 'general_dag/response_utils.py', 'recovery.py', 'client.py']:
        source = source_file(name); destination = snapshot / name
        destination.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(source, destination)
        provenance[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    vendor = CORE / 'rlm_repl_vendor'
    manifest = json.loads((vendor / 'manifest.json').read_text(encoding='utf-8'))
    (snapshot / 'rlm_repl_vendor').mkdir()
    shutil.copyfile(vendor / 'manifest.json', snapshot / 'rlm_repl_vendor/manifest.json')
    with zipfile.ZipFile(snapshot / 'rlm_repl_vendor.zip', 'w') as archive:
        for name in [*manifest['files'], 'manifest.json']:
            source = vendor / name
            archive.write(source, name)
            provenance[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    for source in [Path(environment.__file__), ROOT / 'context_optimization/datasets/codeqa/environment.py', ROOT / 'context_optimization/experiment_support/client.py',
                   DATA / 'cases' / args.case / 'public/question.json',
                   DATA / 'cases' / args.case / 'public/context.txt']:
        provenance[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    write(out / 'provenance.json', {'sources': provenance, 'model_key_saved': False,
                                   'dataset_root': str(DATA), 'sandbox_code': str(Path(environment.__file__))})
    write(out / 'config.json', config)
    write(out / 'task.json', {'case': args.case, 'original_task': task})
    if checkpoint is not None:
        write(out / 'continuation.json', {
            'source': str(args.continue_from.resolve()), 'mode': 'Restore recorded state; no provider replay or old tool re-execution.',
            'prior_model_calls': checkpoint['prior_model_calls'], 'new_model_call_budget': config['max_model_calls'],
            'pending_summaries': [p['node'] for p in checkpoint['pending_summaries']],
            'pending_nodes': checkpoint['frontier'], 'archived_nodes': list(checkpoint['archives'])})
        write(out / 'checkpoint.json', {k: v for k, v in checkpoint.items() if k != 'trace'})
        # Original tool references retain their relative paths in the joined trace.
        shutil.copytree(args.continue_from / 'repl', out / 'repl')
    if args.resume_from:
        prior_task = json.loads((args.resume_from / 'task.json').read_text(encoding='utf-8'))
        if prior_task != {'case': args.case, 'original_task': task}:
            raise ValueError('Recovery task must match the original run')
        write(out / 'recovery.json', {'source': str(args.resume_from.resolve()),
                                    'mode': 'Exact request prefix replay; old environment actions re-executed for state, recorded observations returned.'})
    write(out / 'prompts.json', {'worker': runtime.WORKER_PROMPT, 'summary': runtime.SUMMARY_PROMPT,
                                'finalizer': runtime.FINALIZER_PROMPT, 'worker_init': runtime.WORKER_INIT_PROMPT, 'finalizer_init': runtime.FINALIZER_INIT_PROMPT})
    # Reuse the current sandbox implementation, pointing this process at final50.
    # Only public inputs, the pinned REPL dependency closure and its transport are mounted.
    environment.DATA = DATA
    sandbox = environment.Sandbox(args.case, args.image, log_dir=out / 'repl')
    client = (RecoveryClient(key, config['model'], out / 'provider', args.resume_from)
              if args.resume_from else Client(key, config['model'], out / 'provider'))
    prior_observations = ([json.loads(p.read_text(encoding='utf-8'))
                           for p in sorted(args.resume_from.glob('observation_[0-9][0-9][0-9].json'))]
                          if args.resume_from else [])
    trace = deepcopy(checkpoint['trace']) if checkpoint is not None else []
    requests = []; observations = []
    record_lock = Lock()
    counts = {'attempted_model_calls': 0, 'summary_calls': 0, 'finalizer_calls': 0}
    result = {'case': args.case, 'status': 'starting', 'error': None, 'answer': None}
    started = time.monotonic()
    print('RUN_DIR', str(out), flush=True)

    def execute_for_node(node_id, name, arguments):
        index = len(observations)
        if index < len(prior_observations):
            old = prior_observations[index]
            if old['tool'] != name or old['arguments'] != arguments:
                raise ValueError('Recovery environment call differs from frozen prefix')
        value = sandbox.execute_for_node(node_id, name, arguments)
        if index < len(prior_observations):
            value = deepcopy(prior_observations[index]['observation'])
        with record_lock:
            observations.append({'node': node_id, 'tool': name, 'arguments': deepcopy(arguments), 'observation': value})
            write(out / ('observation_%03d.json' % len(observations)), observations[-1])
        return value

    def execute(name, arguments):
        raise ValueError('A node-local REPL requires the node ID')
    execute.for_node = execute_for_node
    execute.close_node = sandbox.close_node

    def complete(messages, tools):
        with record_lock:
            counts['attempted_model_calls'] += 1
            counts['summary_calls'] += int(messages[0]['content'] == runtime.SUMMARY_PROMPT)
            counts['finalizer_calls'] += int(messages[0]['content'] == runtime.FINALIZER_PROMPT)
            call_index = counts['attempted_model_calls']
            write(out / 'trajectory.partial.json', {'trace': list(trace), 'counts': dict(counts)})
        payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                   'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'], 'messages': messages}
        payload.update(tool_call_options(tools))
        choice = client.call(payload, 'call_%03d' % call_index)
        reply = decode_reply(choice, tools, 'call_%03d' % call_index)
        with record_lock:
            requests.append({'call_index': call_index, 'messages': deepcopy(messages), 'tools': deepcopy(tools), 'reply': deepcopy(reply)})
            requests.sort(key=lambda row: row['call_index'])
        return reply

    try:
        write(out / 'environment.json', sandbox.start())
        result['status'] = 'running'
        result['answer'] = build_codeqa(execute).run(
            task, complete, trace=trace, context_metadata=context_metadata(args.case), max_nodes=config['max_nodes'],
            max_turns=config['finalizer_turn_limit'], max_workers=config['max_workers'],
            max_model_calls=config['max_model_calls'], worker_turn_limit=config['per_node_turn_limit'], checkpoint=checkpoint)
        result['status'] = 'concluded'
    except Exception as exc:
        result['status'] = 'runtime_error'
        result['error'] = type(exc).__name__ + ': ' + str(exc)
    finally:
        result.update(counts)
        result.update(model_calls=len(client.calls), environment_calls=len(observations),
                      elapsed_seconds=round(time.monotonic() - started, 3),
                      spawn_calls=sum(e['event'] == 'spawn' for e in trace),
                      nodes=[e['node'] for e in trace if e['event'] == 'handoff'])
        result['usage'] = {k: sum((r.get('usage') or {}).get(k, 0) for r in client.calls)
                           for k in ['prompt_tokens', 'completion_tokens', 'total_tokens']}
        result['replayed_model_calls'] = sum('replayed_from' in r for r in client.calls)
        result['new_provider_usage'] = {k: sum((r.get('usage') or {}).get(k, 0)
                                             for r in client.calls if 'replayed_from' not in r)
                                        for k in ['prompt_tokens', 'completion_tokens', 'total_tokens']}
        if checkpoint is not None:
            result['continued_from'] = checkpoint['source']
            result['prior_model_calls'] = checkpoint['prior_model_calls']
            result['cumulative_model_calls'] = checkpoint['prior_model_calls'] + len(client.calls)
        # Host-side scoring happens only after model execution has stopped.
        expected = json.loads((DATA / 'cases' / args.case / 'evaluator_only.json').read_text(encoding='utf-8'))['answer']
        raw_score = score_outcome(result, expected, client.calls)
        normalized = extract_final_json(result['answer'])
        numeric_choice = extract_numeric_choice(result['answer'])
        scoring = dict(result)
        if normalized is not None: scoring['answer'] = normalized
        if numeric_choice is not None:
            scoring['answer'] = 'ABCD'[int(numeric_choice)]
        result.update(score_outcome(scoring, expected, client.calls))
        numeric_task = 'answer with exactly one number choice using only the choices provided' in task
        result['raw_answer_format_valid'] = (numeric_choice is not None if numeric_task else raw_score['answer_format_valid'])
        if numeric_task:
            result['answer_format_valid'] = numeric_choice is not None
            result['numeric_choice'] = numeric_choice
            result['scoring_answer'] = scoring['answer'] if numeric_choice is not None else None
        result['final_json_extracted'] = normalized is not None
        write(out / 'trajectory.json', {**result, 'trace': trace, 'requests': requests})
        write(out / 'result.json', result)
        write(out / 'provider_usage.json', client.calls)
        try: sandbox.close()
        except Exception as exc: write(out / 'cleanup_error.json', {'error': type(exc).__name__ + ': ' + str(exc)})
    print('RESULT', json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'concluded' else 1


if __name__ == '__main__': raise SystemExit(main())
