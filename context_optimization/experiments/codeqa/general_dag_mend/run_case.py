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

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]
from context_optimization.experiments.codeqa.general_dag_mend.codeqa_adapter import DATA, task_text, build_codeqa, context_metadata
from context_optimization.general_dag_mend import runtime
from context_optimization.general_dag_mend.response_utils import extract_final_json
from context_optimization.general_dag_mend.request_contract import tool_call_options, decode_reply
from context_optimization.datasets.codeqa import environment
from context_optimization.datasets.codeqa.evaluation import score_outcome
from context_optimization.experiment_support.client import Client
from context_optimization.general_dag_mend.recovery import RecoveryClient

HERE = Path(__file__).resolve().parent


def write(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', default='32_66ec3644821e116aacb1c312')
    parser.add_argument('--output-root', type=Path, default=HERE / 'runs')
    parser.add_argument('--resume-from', type=Path)
    parser.add_argument('--image', default='sha256:ccc7089399c8bb65dd1fb3ed6d55efa538a3f5e7fca3f5988ac3b5b87e593bf0')
    args = parser.parse_args()
    config = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    key = os.environ.get(config['model']['api_key_env'], '').strip()
    if not key and sys.stdin.isatty():
        key = getpass('Paratera API key (input hidden; not saved): ').strip()
    if not key:
        raise RuntimeError('Missing credential environment variable; no request sent')
    task = task_text(args.case)
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    out = args.output_root / (args.case + '_' + stamp)
    out.mkdir(parents=True, exist_ok=False)
    (out / 'provider').mkdir()
    snapshot = out / 'source_snapshot'; snapshot.mkdir()
    provenance = {}
    snapshot_sources = {name: HERE / name for name in ['run_case.py', 'codeqa_adapter.py', 'config.json']}
    implementation = ROOT / 'context_optimization/general_dag_mend'
    snapshot_sources.update({name: implementation / name for name in ['request_contract.py', 'prompts_en.md', 'prompts.py', 'runtime.py', 'findings.py', 'legacy_runtime.py', 'response_utils.py', 'recovery.py']})
    for name, source in snapshot_sources.items():
        destination = snapshot / name
        destination.parent.mkdir(parents=True, exist_ok=True); shutil.copyfile(source, destination)
        provenance[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    for source in [Path(environment.__file__), ROOT / 'context_optimization/experiment_support/client.py',
                   DATA / 'tools.json', DATA / 'editor.py', DATA / 'cases' / args.case / 'public/question.json',
                   DATA / 'cases' / args.case / 'public/context.txt']:
        provenance[str(source)] = hashlib.sha256(source.read_bytes()).hexdigest()
    write(out / 'provenance.json', {'sources': provenance, 'model_key_saved': False,
                                   'dataset_root': str(DATA), 'sandbox_code': str(Path(environment.__file__))})
    write(out / 'config.json', config)
    write(out / 'task.json', {'case': args.case, 'original_task': task})
    if args.resume_from:
        prior_task = json.loads((args.resume_from / 'task.json').read_text(encoding='utf-8'))
        if prior_task != {'case': args.case, 'original_task': task}:
            raise ValueError('Recovery task must match the original run')
        write(out / 'recovery.json', {'source': str(args.resume_from.resolve()),
                                    'mode': 'Exact request prefix replay; old environment actions re-executed for state, recorded observations returned.'})
    write(out / 'prompts.json', {'worker': runtime.WORKER_PROMPT, 'summary': runtime.SUMMARY_PROMPT,
                                'finalizer': runtime.FINALIZER_PROMPT, 'worker_init': runtime.WORKER_INIT_PROMPT, 'finalizer_init': runtime.FINALIZER_INIT_PROMPT})
    # Reuse the current sandbox implementation, pointing this process at final50.
    # Only its public directory and editor are mounted; evaluator-only is not mounted.
    environment.DATA = DATA
    sandbox = environment.Sandbox(args.case, args.image)
    client = (RecoveryClient(key, config['model'], out / 'provider', args.resume_from)
              if args.resume_from else Client(key, config['model'], out / 'provider'))
    prior_observations = ([json.loads(p.read_text(encoding='utf-8'))
                           for p in sorted(args.resume_from.glob('observation_[0-9][0-9][0-9].json'))]
                          if args.resume_from else [])
    trace = []; requests = []; observations = []
    counts = {'attempted_model_calls': 0, 'summary_calls': 0, 'finalizer_calls': 0}
    result = {'case': args.case, 'status': 'starting', 'error': None, 'answer': None}
    started = time.monotonic()
    print('RUN_DIR', str(out), flush=True)

    def execute(name, arguments):
        index = len(observations)
        if index < len(prior_observations):
            old = prior_observations[index]
            if old['tool'] != name or old['arguments'] != arguments:
                raise ValueError('Recovery environment call differs from frozen prefix')
        value = sandbox.execute(name, arguments)
        if index < len(prior_observations):
            value = deepcopy(prior_observations[index]['observation'])
        observations.append({'tool': name, 'arguments': deepcopy(arguments), 'observation': value})
        write(out / ('observation_%03d.json' % len(observations)), observations[-1])
        return value

    def complete(messages, tools):
        counts['attempted_model_calls'] += 1
        counts['summary_calls'] += int(messages[0]['content'] == runtime.SUMMARY_PROMPT)
        counts['finalizer_calls'] += int(messages[0]['content'] == runtime.FINALIZER_PROMPT)
        payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                   'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'], 'messages': messages}
        payload.update(tool_call_options(tools))
        write(out / 'trajectory.partial.json', {'trace': trace, 'counts': counts})
        choice = client.call(payload, 'call_%03d' % counts['attempted_model_calls'])
        reply = decode_reply(choice, tools, 'subgoal_%03d' % counts['attempted_model_calls'])
        requests.append({'messages': deepcopy(messages), 'tools': deepcopy(tools), 'reply': deepcopy(reply)})
        return reply

    try:
        write(out / 'environment.json', sandbox.start())
        result['status'] = 'running'
        result['answer'] = build_codeqa(execute).run(
            task, complete, trace=trace, context_metadata=context_metadata(args.case), max_nodes=config['max_nodes'],
            max_turns=config['finalizer_turn_limit'], max_workers=1,
            max_model_calls=config['max_model_calls'], worker_turn_limit=config['per_node_turn_limit'])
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
        # Host-side scoring happens only after model execution has stopped.
        expected = json.loads((DATA / 'cases' / args.case / 'evaluator_only.json').read_text(encoding='utf-8'))['answer']
        raw_score = score_outcome(result, expected, client.calls)
        normalized = extract_final_json(result['answer'])
        scoring = dict(result)
        if normalized is not None: scoring['answer'] = normalized
        result.update(score_outcome(scoring, expected, client.calls))
        result['raw_answer_format_valid'] = raw_score['answer_format_valid']
        result['final_json_extracted'] = normalized is not None
        write(out / 'trajectory.json', {**result, 'trace': trace, 'requests': requests})
        write(out / 'result.json', result)
        write(out / 'provider_usage.json', client.calls)
        try: sandbox.close()
        except Exception as exc: write(out / 'cleanup_error.json', {'error': type(exc).__name__ + ': ' + str(exc)})
    print('RESULT', json.dumps(result, ensure_ascii=False), flush=True)
    return 0 if result['status'] == 'concluded' else 1


if __name__ == '__main__': raise SystemExit(main())
