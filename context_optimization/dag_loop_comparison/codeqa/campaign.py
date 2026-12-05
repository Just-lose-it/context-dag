"""Twenty-case campaign with durable callback replay; policy and prompts unchanged.

Usage: python campaign.py run | report. A failed transport retries the SAME pending
request. On process restart, accepted callbacks replay without new model calls or
repeating environment effects, against the original still-running container.
"""
import argparse
from copy import deepcopy
import html
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import time
import urllib.error
import experiment as e

ROOT = e.HERE / 'runs/campaign_20'
NEW = ROOT / 'continuation'


class Halt(BaseException):
    """Escape policy's normal design-error handling; preserve pending checkpoint."""


def atomic(path, value):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + '.tmp')
    e.write(tmp, value)
    tmp.replace(path)


def canonical():
    # Layout-only lookup: the accepted first 20 pairs now live in the frozen
    # formal package. Do not depend on archived pilot/campaign output paths.
    formal = e.HERE / 'results/results.json'
    if formal.exists():
        e.verify()
        rows = [{'case': row['case'], 'arm': row['arm'],
                 'folder': str(e.HERE / 'results/cases' / row['case'] / row['arm'])}
                for row in e.read(formal) if int(row['case'].split('_', 1)[0]) <= 20]
        assert len(rows) == 40 and len({(r['case'], r['arm']) for r in rows}) == 40
        return rows
    cases = [r['case'] for r in e.verify()['records']]
    old = [('pilot_04_dag_only', 'pilot_03'),
           ('pilot_05_case02_dag_connection_repeat', 'pilot_05_case02'),
           ('pilot_06_random_two', 'pilot_06_random_two'),
           ('pilot_06_random_two', 'pilot_06_random_two')]
    rows = []
    for i, case in enumerate(cases):
        for j, arm in enumerate(('general_dag', 'loop')):
            folder = (e.HERE / 'runs' / old[i][j] / case / arm) if i < 4 else NEW / case / arm
            rows.append({'case': case, 'arm': arm, 'folder': str(folder)})
    assert len(cases) == len(set(cases)) == 20
    return rows


def prepare():
    manifest = e.verify()
    config = e.read(e.HERE / 'config.json')
    ROOT.mkdir(parents=True, exist_ok=True)
    registry = canonical()
    atomic(ROOT / 'canonical_registry.json', registry)
    atomic(ROOT / 'excluded_attempts.json', [
        {'path': 'pilot_01', 'reason': 'HTTP 401 credential typo; no completed response'},
        {'path': 'pilot_02', 'reason': 'Earlier v1 prompt; outside frozen v2 comparison'},
        {'path': 'pilot_03/' + registry[0]['case'] + '/general_dag',
         'reason': 'Provider length anomaly; incomplete historical attempt replaced by pilot_04'},
        {'path': 'pilot_05_case02/' + registry[2]['case'] + '/general_dag',
         'reason': 'SSL connection EOF before any response; replaced by connection_repeat'},
    ])
    image = subprocess.run(['docker', 'image', 'inspect', config['base_image_tag'], '--format', '{{.Id}}'],
                           capture_output=True, text=True, check=True).stdout.strip()
    hashes = {str(p.relative_to(e.REPO)).replace('\\', '/'): e.digest(p)
              for p in [*e.source_paths(), Path(__file__)]}
    lockpath = NEW / 'experiment.lock.json'
    if lockpath.exists():
        lock = e.read(lockpath)
        if lock['source_hashes'] != hashes or lock['image_id'] != image or lock['data_manifest_sha256'] != e.digest(e.DATA / 'manifest.json'):
            raise Halt('Frozen source/data/image changed since campaign initialization')
    else:
        # Verify initial four use identical configuration and model-facing source.
        for name in ('pilot_03', 'pilot_04_dag_only', 'pilot_05_case02',
                     'pilot_05_case02_dag_connection_repeat', 'pilot_06_random_two'):
            before = e.read(e.HERE / 'runs' / name / 'experiment.lock.json')
            assert before['config'] == config and before['image_id'] == image
            for rel, sha in before['source_hashes'].items():
                assert hashes[rel] == sha, 'Cross-run source mismatch: ' + rel
        rng = random.Random(config['order_seed'])
        plan = []
        for record in manifest['records'][4:]:
            arms = list(config['arms']); rng.shuffle(arms)
            plan.extend({'case': record['case'], 'arm': arm} for arm in arms)
        lock = {'config': config, 'plan': plan, 'source_hashes': hashes, 'image_id': image,
                'data_manifest_sha256': e.digest(e.DATA / 'manifest.json'),
                'scope': 'One accepted trajectory per case/arm; no policy budget extensions',
                'transport_retry_policy': {'max_attempts_per_pending_request': 12,
                    'backoff_seconds': [2, 5, 10, 20, 40, 60],
                    'retryable': 'network/timeout/HTTP 408,409,425,429,500,502,503,504',
                    'length_finish_reason': 'design output cap; recorded as outcome, never silently resampled'},
                'checkpoint': 'Exact callback replay; existing sandbox retained on transport halt; no repeated effects',
                'metrics': 'Explicit unique final answer content accuracy plus original strict JSON score; costs separate retries'}
        atomic(lockpath, lock)
        for rel in hashes:
            dst = NEW / 'source_snapshot' / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(e.REPO / rel, dst)
    return lock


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


def explicit(answer):
    direct = e.parse_answer(answer)
    if direct:
        return direct, 'strict'
    if isinstance(answer, str):
        values = set()
        for block in re.findall(r'```(?:json)?\s*(.*?)```', answer, re.S):
            parsed = e.parse_answer(block)
            if parsed:
                values.add(parsed)
        if len(values) == 1:
            return values.pop(), 'unique_fenced_final_json'
    return None, 'unparseable'


def report():
    rows = []
    for item in canonical():
        folder = Path(item['folder'])
        if not (folder / 'result.json').exists():
            continue
        r = e.read(folder / 'result.json')
        choice, method = explicit(r.get('answer'))
        rows.append({**r, 'explicit_answer': choice, 'extraction': method,
                     'content_correct': choice == r['expected'], 'source_folder': str(folder)})
    aggregate = {}
    for arm in ('general_dag', 'loop'):
        subset = [r for r in rows if r['arm'] == arm]
        aggregate[arm] = {'completed': len(subset), 'content_correct': sum(r['content_correct'] for r in subset),
            'strict_correct': sum(r['correct'] is True for r in subset),
            'valid_format': sum(r['answer_format_valid'] for r in subset),
            'tasks_with_spawn': sum(r['spawn_calls'] > 0 for r in subset),
            'spawn_calls': sum(r['spawn_calls'] for r in subset),
            'model_calls': sum(r['model_calls'] for r in subset),
            'usage': {k: sum(r['usage'][k] for r in subset) for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
            'transport_retries': sum(r.get('retries', 0) for r in subset)}
    paired = []
    for case in [r['case'] for r in e.verify()['records']]:
        arms = {r['arm']: r for r in rows if r['case'] == case}
        if len(arms) == 2:
            paired.append({'case': case, 'expected': arms['loop']['expected'],
                           **{a: {k: r[k] for k in ('explicit_answer', 'content_correct', 'correct', 'status',
                                                     'spawn_calls', 'model_calls', 'usage')} for a, r in arms.items()}})
    value = {'target_cases': 20, 'completed_pairs': len(paired), 'completed_arms': len(rows),
             'aggregate': aggregate, 'paired': paired, 'results': rows,
             'metrics_note': 'Official labels unchanged. Explicit final-choice accuracy separated from original strict JSON score. No partial/intermediate answer extraction.',
             'limitations': ['First four are exploratory; first case preceded example revision. New 16 randomly frozen before runs.',
                 'Case01 has previously noted option ambiguity; retained with original gold D.',
                 'Transport retry latency included in elapsed_seconds; missing-response billing unknown, not assumed free.',
                 'Design budget/output limits are retained outcomes; infrastructure attempts excluded separately.']}
    atomic(ROOT / 'results.json', value)
    header = '<meta charset="utf-8"><title>CodeQA DAG vs loop — 20 cases</title><style>body{font:16px system-ui;max-width:1500px;margin:30px auto}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #bbb}pre{white-space:pre-wrap}details{margin:12px}</style>'
    parts = [header, '<h1>CodeQA DAG / 普通 loop：20题对照</h1>',
             f'<p>已完成 {len(paired)}/20 题；{len(rows)}/40 次运行。思考关闭，prompt、工具、预算不变。</p>',
             '<pre>' + html.escape(json.dumps(aggregate, ensure_ascii=False, indent=2)) + '</pre>',
             '<p>正确率分开报告：最终明确选择 / 原有严格 JSON 评分。旧调用失败保留原始文件，从正式结果排除。所有原始答案和完整轨迹可展开查看。</p>',
             '<table><tr><th>题号</th><th>标准</th><th>DAG答案</th><th>loop答案</th><th>DAG spawn</th><th>DAG tokens</th><th>loop tokens</th></tr>']
    for p in paired:
        d, l = p['general_dag'], p['loop']
        parts.append(f"<tr><td>{html.escape(p['case'])}</td><td>{p['expected']}</td><td>{d['explicit_answer']} {'✓' if d['content_correct'] else '✗'}</td><td>{l['explicit_answer']} {'✓' if l['content_correct'] else '✗'}</td><td>{d['spawn_calls']}</td><td>{d['usage']['total_tokens']:,}</td><td>{l['usage']['total_tokens']:,}</td></tr>")
    parts.append('</table><h2>逐次完整答案和来源</h2>')
    for r in rows:
        parts.append('<details><summary>' + html.escape(r['case'] + ' / ' + r['arm']) + '</summary><pre>' + html.escape(json.dumps(r, ensure_ascii=False, indent=2)) + '</pre><p>' + html.escape(r['source_folder']) + '</p></details>')
    parts.extend(['<h2>限制与排除记录</h2><pre>', html.escape(json.dumps(value['limitations'], ensure_ascii=False, indent=2)),
                  html.escape((ROOT / 'excluded_attempts.json').read_text(encoding='utf-8')) if (ROOT / 'excluded_attempts.json').exists() else '', '</pre>'])
    (ROOT / 'comparison.html').write_text('\n'.join(parts), encoding='utf-8')
    print(json.dumps({'completed_pairs': len(paired), 'aggregate': aggregate}), flush=True)
    return value


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['run', 'report'])
    args = parser.parse_args()
    if args.command == 'report':
        report(); return
    lock = prepare()
    preflight = e.read(e.DATA / 'environment_preflight.json')
    assert all(any(r['case'] == p['case'] and r['image_id'] == lock['image_id'] for r in preflight['records']) for p in lock['plan'])
    for item in lock['plan']:
        result = run_arm(item, lock)
        done = [e.read(NEW / p['case'] / p['arm'] / 'result.json') for p in lock['plan']
                if (NEW / p['case'] / p['arm'] / 'result.json').exists()]
        atomic(NEW / 'results.json', done)
        print(json.dumps({'event': 'arm_completed', **{k: result[k] for k in ('case', 'arm', 'status', 'spawn_calls', 'usage')}}), flush=True)
        report()
    secret = os.environ[lock['config']['model']['api_key_env']].encode()
    assert all(secret not in f.read_bytes() for f in ROOT.rglob('*') if f.is_file())
    atomic(ROOT / 'credential_check.json', {'credential_persisted': False})
    assert report()['completed_pairs'] == 20


if __name__ == '__main__':
    try:
        main()
    except Halt as exc:
        atomic(ROOT / 'HALTED.json', {'reason': str(exc), 'time_unix': time.time(), 'resume': 'python campaign.py run'})
        raise SystemExit(str(exc))
