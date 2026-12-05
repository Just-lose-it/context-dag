"""Explicitly authorized single-case model run, using the frozen DAG release.

No retries, summary calls, budget extensions, or implicit multi-case campaign.
Credential is read only from PARATERA_API_KEY, never written to any artifact.
"""
import argparse
from datetime import datetime, timezone
import os
import sys
from pathlib import Path
import time

from context_optimization.handoff_study.adapters.swe_gym.live_preflight import Client
from .driver import CASES, ROOT, digest, load_case, read, run_case, write_new


def launch(release, case, out):
    config, _, _ = load_case(release, case)
    key = os.getenv('PARATERA_API_KEY', '').strip()
    if not key:
        raise RuntimeError('Missing PARATERA_API_KEY; no model request sent')
    if out.exists():
        raise FileExistsError('Refusing to overwrite run directory')
    out.parent.mkdir(parents=True, exist_ok=True)
    write_new(out.parent / (out.name + '.launch.json'), {
        'case': case, 'release': str(release.resolve()),
        'release_sha256': digest(release / 'release.lock.json'),
        'launcher_sha256': digest(Path(__file__)),
        'client_sha256': digest(ROOT / 'live_preflight.py'),
        'started_utc': datetime.now(timezone.utc).isoformat(),
        'scope': 'One user-authorized General DAG continuation, no retries or budget extensions.',
        'summary_api_calls': 0,
    })
    client = None
    started = time.monotonic()

    def complete(messages, tools):
        nonlocal client
        if client is None:
            provider = out / 'provider'
            provider.mkdir(exist_ok=False)
            client = Client(key, config['model'], provider)
        if len(client.calls) >= config['max_turns']:
            raise RuntimeError('Global model request limit reached')
        payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                   'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'],
                   'messages': messages, 'tools': tools, 'tool_choice': 'auto'}
        choice = client.call(payload, 'call_%03d' % (len(client.calls) + 1))
        return {'message': choice['message'], 'finish_reason': choice.get('finish_reason'),
                'usage': client.calls[-1].get('usage')}

    try:
        metrics = run_case(release, case, out, complete=complete)
    finally:
        if out.exists():
            write_new(out / 'provider_summary.json', {
                'successful_provider_responses': len(client.calls) if client else 0,
                'calls': client.calls if client else [], 'summary_api_calls': 0,
                'elapsed_seconds': round(time.monotonic() - started, 2),
                'retries': 0, 'credential_persisted': False,
            })
    continuation = read(out / 'continuation.json') if (out / 'continuation.json').exists() else None
    report = {'case': case, 'kind': 'real_model_general_dag_single_case', 'metrics': metrics,
              'dag': None if continuation is None else {
                  'nodes': continuation['nodes'], 'spawn_calls': continuation['spawn_calls'],
                  'dag_reads': continuation['dag_reads'], 'history_calls': continuation['history_calls'],
              },
              'interpretation': 'Task correctness comes from independent scoring; DAG use must be checked separately from task success.'}
    write_new(out / 'result.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--case', choices=CASES, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--key-stdin', action='store_true', help='Read credential from stdin into process memory only')
    args = parser.parse_args()
    if args.key_stdin:
        print('Awaiting API credential on stdin; not persisted.', flush=True)
        if sys.stdin.isatty():
            from getpass import getpass
            os.environ['PARATERA_API_KEY'] = getpass('API credential (hidden): ').strip()
        else:
            os.environ['PARATERA_API_KEY'] = sys.stdin.readline().strip()
    result = launch(args.release, args.case, args.output)
    print(result['metrics'], flush=True)


if __name__ == '__main__':
    main()
