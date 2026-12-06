"""CodeQA interrupted-request recovery and exact callback replay.

Policy, prompts and budgets are defined by experiment.py. This module has no
historical campaign launch or result-selection CLI.
"""
from copy import deepcopy
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import time
import urllib.error

sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from context_optimization.experiments.codeqa import experiment as e

NEW = e.HERE / 'runs/continuation'


def canonical():
    """Read all accepted formal runs, never infer replacements from retries."""
    # Reading saved results must not require the live runtime to match old prompts.
    e.verify_data(e.DATA)
    rows = e.read(e.HERE / 'results/results.json')
    return [{'case': row['case'], 'arm': row['arm'],
             'folder': str(e.HERE / 'results/cases' / row['case'] / row['arm'])}
            for row in rows]



class Halt(BaseException):
    """Escape policy's normal design-error handling; preserve pending checkpoint."""


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    e.write(tmp, value)
    tmp.replace(path)


def retryable(exc):
    return isinstance(exc, (urllib.error.URLError, TimeoutError, ConnectionError)) or any(
        ('HTTP ' + str(code)) in str(exc) for code in (408, 409, 425, 429, 500, 502, 503, 504))


def short_length_anomaly(choice, tools):
    """Only retry the observed short, fully structured tool-call anomaly.

    Real long/truncated output remains a design/output-cap outcome. The original
    response is retained separately, with its provider-reported token cost.
    """
    message = choice.get('message', {})
    calls = message.get('tool_calls') or []
    names = {t['function']['name'] for t in tools}
    if choice.get('finish_reason') != 'length' or not calls or len(json.dumps(message, ensure_ascii=False)) >= 2000:
        return False
    try:
        return all(t['function']['name'] in names and isinstance(json.loads(t['function']['arguments']), dict) for t in calls)
    except (KeyError, ValueError, TypeError):
        return False


def run_arm(item, lock):
    case, arm = item['case'], item['arm']
    out = NEW / case / arm
    if (out / 'result.json').exists():
        return e.read(out / 'result.json')
    out.mkdir(parents=True, exist_ok=True)
    config = lock['config']
    key = os.environ[config['model']['api_key_env']].strip()
    statepath = out / 'checkpoint.json'
    journal = out / 'journal'
    journal.mkdir(exist_ok=True)
    box = e.Sandbox(case, lock['image_id'])
    if statepath.exists():
        state = e.read(statepath)
        box.name = state['container_name']
        alive = box.call(['inspect', '--format', '{{.State.Running}}', box.name], check=False).stdout.strip()
        if alive != 'true' and state.get('allow_verified_environment_restore'):
            # Used only to recover a container already closed by the earlier
            # transport handler. Replay tools into a NEW sandbox, not the old one.
            environment = box.start()
            restore = []
            for path in sorted(journal.glob('event_*.json')):
                event = e.read(path)
                if event['kind'] == 'environment':
                    req = event['request']
                    actual = box.execute(req['tool'], req['arguments'])
                    if actual != event['response']:
                        raise Halt('Restored sandbox differs from checkpoint observations')
                    restore.append({'event': path.name, 'observation_equal': True})
            atomic(out / 'environment_restore.json', {'new_environment': environment, 'verified_operations': restore,
                'model_api_calls': 0, 'prior_model_replies_reused': True})
            state.update(container_name=box.name, allow_verified_environment_restore=False, phase='running')
            atomic(statepath, state)
            alive = 'true'
        if alive != 'true':
            raise Halt('Checkpoint sandbox unavailable; refuse to reconstruct uncertain environment effects')
        if state.get('pending_environment'):
            raise Halt('Interrupted environment operation has uncertain effects; manual audit required')
    else:
        environment = box.start()
        atomic(out / 'environment.json', environment)
        state = {'case': case, 'arm': arm, 'container_name': box.name, 'started_unix': time.time(),
                 'pending_environment': None, 'phase': 'running'}
        atomic(statepath, state)
    saved = [e.read(p) for p in sorted(journal.glob('event_*.json'))]
    cursor = 0
    env_index = 0
    model_index = 0
    provider = out / 'provider'
    provider.mkdir(exist_ok=True)
    client = e.Client(key, config['model'], provider)
    client.calls = e.read(provider / 'usage.json') if (provider / 'usage.json').exists() else []

    def replay(kind, request):
        nonlocal cursor
        if cursor < len(saved):
            record = saved[cursor]
            if record['kind'] != kind or record['request'] != request:
                raise Halt('Checkpoint replay divergence at event ' + str(cursor + 1))
            cursor += 1
            return True, deepcopy(record['response'])
        return False, None

    def commit(kind, request, response):
        nonlocal cursor
        record = {'kind': kind, 'request': deepcopy(request), 'response': deepcopy(response)}
        atomic(journal / ('event_%04d.json' % (cursor + 1)), record)
        saved.append(record)
        cursor += 1

    def execute(name, args):
        nonlocal env_index
        env_index += 1
        request = {'tool': name, 'arguments': args}
        found, result = replay('environment', request)
        if found:
            return result
        state['pending_environment'] = request
        atomic(statepath, state)
        try:
            result = box.execute(name, args)
        except Exception as exc:
            raise Halt('Sandbox execution failed; pending operation retained: ' + str(exc)) from exc
        commit('environment', request, result)
        atomic(out / ('observation_%03d.json' % env_index), {**request, 'observation': result})
        state['pending_environment'] = None
        atomic(statepath, state)
        return result

    def complete(messages, tools):
        nonlocal model_index
        model_index += 1
        request = {'messages': messages, 'tools': tools}
        found, response = replay('model', request)
        if not found:
            payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                       'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'], 'messages': messages}
            if tools:
                payload.update(tools=tools, tool_choice='auto')
            atomic(out / ('request_%03d.json' % model_index), payload)
            state.update(pending_model=model_index, phase='awaiting_provider')
            atomic(statepath, state)
            # Recover a durable complete response if process died before journal commit.
            accepted_path = provider / ('call_%03d.json' % model_index)
            if accepted_path.exists():
                wire = e.read(accepted_path)
                if wire['request'] != payload:
                    raise Halt('Durable pending response request mismatch')
                response = wire['response']['choices'][0]
                if not any(c['label'] == accepted_path.stem for c in client.calls):
                    raw = wire['response']
                    client.calls.append({'label': accepted_path.stem, 'model': raw.get('model'),
                        'usage': raw.get('usage'), 'finish_reason': response.get('finish_reason'),
                        'elapsed_seconds': wire['elapsed_seconds']})
                    atomic(provider / 'usage.json', client.calls)
            else:
                attempt_dir = out / 'transport_attempts' / ('request_%03d' % model_index)
                attempt_dir.mkdir(parents=True, exist_ok=True)
                attempt_start = len(list(attempt_dir.glob('attempt_*.json'))) + 1
                for attempt in range(attempt_start, attempt_start + 12):
                    started = time.time()
                    try:
                        response = client.call(payload, 'call_%03d' % model_index)
                        if short_length_anomaly(response, tools):
                            wirepath = provider / ('call_%03d.json' % model_index)
                            shutil.move(str(wirepath), str(attempt_dir / ('attempt_%03d_rejected_response.json' % attempt)))
                            rejected = client.calls.pop()
                            atomic(provider / 'usage.json', client.calls)
                            atomic(attempt_dir / ('attempt_%03d.json' % attempt), {'ok': False,
                                'started_unix': started, 'error': 'short_complete_tool_call_with_length_flag',
                                'usage': rejected['usage'], 'usage_note': 'Provider-reported rejected response tokens retained separately'})
                            print(json.dumps({'event': 'retry_short_length_anomaly', 'case': case,
                                              'arm': arm, 'model_index': model_index, 'attempt': attempt}), flush=True)
                            time.sleep(2)
                            continue
                        atomic(attempt_dir / ('attempt_%03d.json' % attempt), {'ok': True, 'started_unix': started})
                        break
                    except Exception as exc:
                        atomic(attempt_dir / ('attempt_%03d.json' % attempt),
                               {'ok': False, 'started_unix': started, 'error': type(exc).__name__ + ': ' + str(exc),
                                'usage': None, 'usage_note': 'No complete response; billing unknown'})
                        errorpath = provider / ('call_%03d_error.json' % model_index)
                        if errorpath.exists():
                            shutil.move(str(errorpath), str(attempt_dir / ('attempt_%03d_provider_error.json' % attempt)))
                        if not retryable(exc):
                            raise Halt('Non-retryable provider failure; checkpoint retained: ' + str(exc)) from exc
                        print(json.dumps({'event': 'retry_same_pending_request', 'case': case, 'arm': arm,
                                          'model_index': model_index, 'attempt': attempt, 'error': str(exc)}), flush=True)
                        time.sleep([2, 5, 10, 20, 40, 60][min(attempt - attempt_start, 5)])
                else:
                    raise Halt('Provider unavailable after 12 attempts; checkpoint retained')
            raw = e.read(accepted_path)['response']
            if raw.get('model') != config['model']['requested_model']:
                raise Halt('Unexpected provider model; comparison invalid')
            reasoning = (raw.get('usage') or {}).get('completion_tokens_details', {}).get('reasoning_tokens', 0)
            if reasoning:
                raise Halt('Provider reported reasoning tokens despite disabled thinking')
            commit('model', request, response)
            state.update(pending_model=None, phase='running')
            atomic(statepath, state)
        if response.get('finish_reason') == 'length':
            raise RuntimeError('Truncated reply; no partial tools executed')
        return response['message']

    result = e.policy(arm, e.task_text(case), complete, execute, config)
    if cursor != len(saved):
        raise Halt('Replay ended before consuming all durable events')
    atomic(out / 'trajectory.json', result)
    expected = e.read(e.DATA / 'cases' / case / 'evaluator_only.json')['answer']
    usage = {k: sum((r.get('usage') or {}).get(k, 0) for r in client.calls)
             for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
    summary = {k: v for k, v in result.items() if k not in ('trace', 'requests')}
    failures = [e.read(p) for p in out.glob('transport_attempts/*/attempt_[0-9][0-9][0-9].json') if not e.read(p)['ok']]
    summary.update(case=case, arm=arm, **e.score_outcome(result, expected, client.calls), usage=usage,
                   elapsed_seconds=round(time.time() - state['started_unix'], 3), retries=len(failures),
                   provider_models=sorted({c.get('model', '') for c in client.calls}))
    atomic(out / 'provider_usage.json', client.calls)
    atomic(out / 'result.json', summary)
    state['phase'] = 'completed'
    atomic(statepath, state)
    box.close()
    return summary
