"""CodeQA paired adapter. Original DAG prompt is used without changes."""
import argparse
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import random
import re
import shutil
import subprocess
import sys
import time
import uuid

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO), str(REPO / 'src')]
HERE = Path(__file__).resolve().parent
DATA = REPO / 'context_optimization/datasets/codeqa'
from context_optimization.general_dag import runtime as dag
from context_optimization.ordinary_loop import runtime as ordinary
from context_optimization.handoff_study.common.client import Client


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def write(p, value):
    p = Path(p); p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


def verify():
    manifest = read(DATA / 'manifest.json')
    for rel, sha in manifest['artifacts'].items():
        if digest(DATA / rel) != sha:
            raise RuntimeError('Prepared data changed: ' + rel)
    lock = read(HERE / 'prompt.lock.json')
    for name, text in [('dag_worker', dag.WORKER_PROMPT), ('dag_summary', dag.SUMMARY_PROMPT),
                       ('dag_finalizer', dag.FINALIZER_PROMPT), ('dag_root', dag.ROOT_TASK),
                       ('loop_worker', ordinary.PROMPT_PATH.read_text(encoding='utf-8'))]:
        if hashlib.sha256(text.encode()).hexdigest() != lock['prompt_sha256'][name]:
            raise RuntimeError('Frozen prompt changed: ' + name)
    if digest(REPO / 'context_optimization/general_dag/runtime.py') != lock['original_dag_runtime_sha256']:
        raise RuntimeError('Original DAG runtime changed since preparation')
    return manifest


def task_text(case):
    public = DATA / 'cases' / case / 'public'
    q = read(public / 'question.json')
    choices = '\n'.join(letter + '. ' + q['choice_' + letter] for letter in 'ABCD')
    return ('Answer the following CodeQA multiple-choice question using only the supplied original code context.\n'
            'The complete original context is stored at /testbed/input/context.txt; it is not an executable repository checkout.\n'
            'The question and choices are also stored at /testbed/input/question.json. Input files are read-only.\n'
            'Use the available environment tools to inspect the text. Commands start in /testbed; '
            'you may create scratch files there. Network access is disabled.\n'
            'Return a final JSON object with answer (exactly one of A, B, C, D) and evidence '
            '(a concise explanation citing relevant code locations or identifiers).\n\n'
            'Question: ' + q['question'] + '\nOptions:\n' + choices)


def parse_answer(answer):
    if not isinstance(answer, str):
        return None
    text = answer.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
    try:
        parsed = json.loads(text)
        value = parsed.get('answer') if isinstance(parsed, dict) else parsed
    except ValueError:
        value = text
    return value if isinstance(value, str) and value in 'ABCD' and len(value) == 1 else None


def score_outcome(result, expected, provider_calls):
    error = result.get('error') or ''
    provider_failure = result['status'] == 'runtime_error' and any(
        marker in error for marker in ('HTTP ', 'URLError', 'TimeoutError', 'RemoteDisconnected', 'ConnectionError'))
    eligible = not provider_failure
    predicted = parse_answer(result.get('answer'))
    return {'predicted': predicted, 'expected': expected,
            'correct': predicted == expected if eligible else None,
            'answer_format_valid': predicted is not None,
            'evaluation_eligible': eligible,
            'infrastructure_status': ('authentication_failed' if 'HTTP 401' in error else 'provider_failed') if provider_failure else 'ok',
            'successful_provider_responses': len(provider_calls),
            'usage_reported': any(c.get('usage') is not None for c in provider_calls)}


class BudgetEnd(RuntimeError):
    pass


def policy(arm, task, complete, execute, config):
    counts = {'model_calls': 0, 'environment_calls': 0, 'summary_calls': 0, 'finalizer_calls': 0}
    requests, trace = [], []
    def model(messages, tools):
        if counts['model_calls'] >= config['max_model_calls']:
            raise BudgetEnd('model_budget_exhausted')
        counts['model_calls'] += 1
        counts['summary_calls'] += int(messages[0]['content'] == dag.SUMMARY_PROMPT)
        counts['finalizer_calls'] += int(arm == 'general_dag' and messages[0]['content'] == dag.FINALIZER_PROMPT)
        reply = complete(deepcopy(messages), deepcopy(tools))
        requests.append({'messages': deepcopy(messages), 'tools': deepcopy(tools), 'reply': deepcopy(reply)})
        return reply
    def environment(name, args):
        if counts['environment_calls'] >= config['max_environment_calls']:
            raise BudgetEnd('environment_budget_exhausted')
        counts['environment_calls'] += 1
        return execute(name, args)
    answer, status, error = None, 'concluded', None
    tools = read(HERE / 'tools.json')
    try:
        if arm == 'general_dag':
            module = dag.build(tools, environment)
            assert module.WORKER_PROMPT == dag.WORKER_PROMPT
            assert module.FINALIZER_PROMPT == dag.FINALIZER_PROMPT
            answer = module.run(task, model, trace=trace, max_nodes=config['max_nodes'],
                                max_turns=config['per_node_turn_limit'], max_workers=1)
        elif arm == 'loop':
            result = ordinary.run(task, model, environment, tools, max_turns=config['max_model_calls'])
            answer, trace = result['answer'], result['trace']
            status = result.get('status', status)
        else:
            raise ValueError('Unknown arm')
    except BudgetEnd as exc:
        status = str(exc)
    except Exception as exc:
        status, error = 'runtime_error', type(exc).__name__ + ': ' + str(exc)
    return {'status': status, 'error': error, 'answer': answer, **counts, 'trace': trace, 'requests': requests,
            'spawn_calls': sum(e.get('event') == 'spawn' for e in trace),
            'nodes': [e['node'] for e in trace if e.get('event') == 'handoff']}


class Sandbox:
    def __init__(self, case, image_id):
        self.case, self.image_id, self.name = case, image_id, None

    def call(self, args, *, input=None, check=True, timeout=120):
        p = subprocess.run(['docker', *args], input=input.encode() if isinstance(input, str) else input,
                           capture_output=True, timeout=timeout)
        p.stdout = p.stdout.decode('utf-8', errors='replace')
        p.stderr = p.stderr.decode('utf-8', errors='replace')
        if check and p.returncode:
            raise RuntimeError('Docker command failed: ' + p.stderr[-2000:])
        return p

    def start(self):
        self.name = 'codeqa-pair-' + uuid.uuid4().hex[:12]
        public = (DATA / 'cases' / self.case / 'public').resolve()
        editor = (HERE / 'editor.py').resolve()
        self.call(['run', '-d', '--name', self.name, '--network', 'none', '--read-only',
                   '--user', '65534:65534', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                   '--pids-limit', '128', '--memory', '1g', '--cpus', '2',
                   '--tmpfs', '/testbed:rw,uid=65534,gid=65534,size=134217728',
                   '--tmpfs', '/tmp:rw,uid=65534,gid=65534,size=67108864',
                   '--mount', 'type=bind,source=' + str(public) + ',target=/testbed/input,readonly',
                   '--mount', 'type=bind,source=' + str(editor) + ',target=/opt/editor.py,readonly',
                   '--workdir', '/testbed', '--entrypoint', 'python', self.image_id,
                   '-c', 'import time; time.sleep(86400)'])
        expected = read(DATA / 'manifest.json')
        row = next(r for r in expected['records'] if r['case'] == self.case)
        actual = self.call(['exec', self.name, 'python', '-c',
                            "import hashlib;print(hashlib.sha256(open('/testbed/input/context.txt','rb').read()).hexdigest())"]).stdout.strip()
        if actual != row['context_sha256']:
            raise RuntimeError('Mounted context checksum differs')
        return {'context_sha256': actual, 'image_id': self.image_id, 'network': 'none',
                'input_mount_readonly': True, 'gold_mounted': False, 'host_workspace_mounted': False}

    def execute(self, name, args):
        if name == 'execute_bash':
            command = "import subprocess,sys\np=subprocess.run(['bash','-lc',sys.argv[1]],capture_output=True,timeout=90)\nsys.stdout.buffer.write(p.stdout);sys.stderr.buffer.write(p.stderr);sys.exit(p.returncode)"
            p = self.call(['exec', '-i', self.name, 'python', '-c', command, args['command']], check=False, timeout=105)
            return {'stdout': p.stdout[:24000], 'stderr': p.stderr[:12000], 'exit_code': p.returncode,
                    'output_clipped': len(p.stdout) > 24000 or len(p.stderr) > 12000}
        if name == 'str_replace_editor':
            p = self.call(['exec', '-i', self.name, 'python', '/opt/editor.py'], input=json.dumps(args), check=False)
            return json.loads(p.stdout) if not p.returncode else {'error': p.stderr}
        raise ValueError('Unknown tool')

    def close(self):
        if self.name:
            self.call(['rm', '-f', self.name], check=False, timeout=30)


def run_arm(case, arm, out, config, image_id, *, client_factory=Client):
    out.mkdir(parents=True, exist_ok=False)
    key = os.environ.get(config['model']['api_key_env'], '').strip()
    if not key:
        raise RuntimeError('Missing credential environment variable; no API request sent')
    sandbox = Sandbox(case, image_id)
    (out / 'provider').mkdir()
    client = client_factory(key, config['model'], out / 'provider')
    started = time.monotonic()
    try:
        write(out / 'environment.json', sandbox.start())
        observations = []
        def execute(name, args):
            result = sandbox.execute(name, args)
            observations.append({'tool': name, 'arguments': deepcopy(args), 'observation': result})
            write(out / ('observation_%03d.json' % len(observations)), observations[-1])
            return result
        def complete(messages, tools):
            payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                       'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'], 'messages': messages}
            if tools:
                payload.update(tools=tools, tool_choice='auto')
            write(out / ('request_%03d.json' % (len(client.calls) + 1)), payload)
            choice = client.call(payload, 'call_%03d' % (len(client.calls) + 1))
            if choice.get('finish_reason') == 'length':
                raise RuntimeError('Truncated reply; no partial tools executed')
            return choice['message']
        result = policy(arm, task_text(case), complete, execute, config)
        write(out / 'trajectory.json', result)
        expected = read(DATA / 'cases' / case / 'evaluator_only.json')['answer']
        usage = {k: sum((r.get('usage') or {}).get(k, 0) for r in client.calls)
                 for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
        summary = {k: v for k, v in result.items() if k not in ('trace', 'requests')}
        summary.update(case=case, arm=arm, **score_outcome(result, expected, client.calls),
                       usage=usage, elapsed_seconds=round(time.monotonic() - started, 3), retries=0,
                       provider_models=sorted({c.get('model', '') for c in client.calls}))
        write(out / 'result.json', summary)
        return summary
    finally:
        write(out / 'provider_usage.json', client.calls)
        sandbox.close()


def source_paths():
    return [Path(__file__), HERE / 'config.json', HERE / 'tools.json', HERE / 'editor.py', HERE / 'prompt.lock.json',
            ordinary.PROMPT_PATH, Path(ordinary.__file__), Path(dag.__file__),
            REPO / 'context_optimization/general_dag/legacy_runtime.py',
            REPO / 'context_optimization/handoff_study/common/client.py']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('command', choices=['check', 'preview', 'preflight', 'run'])
    parser.add_argument('--cases', nargs='+')
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    manifest = verify()
    cases = args.cases or [r['case'] for r in manifest['records']]
    if set(cases) - {r['case'] for r in manifest['records']}:
        raise ValueError('Unknown case')
    config = read(HERE / 'config.json')
    if args.command == 'check':
        print(json.dumps({'cases': cases, 'data_hashes_verified': True,
                          'dag_prompt_matches_frozen_version': True,
                          'prompt_version': read(HERE / 'prompt.lock.json').get('version', 'v1')}))
        return
    if args.command == 'preview':
        out = args.output or DATA / 'request_previews'
        out.mkdir(parents=True, exist_ok=False)
        for case in cases:
            for arm in config['arms']:
                captured = []
                def callback(messages, tools):
                    captured.append({'messages': messages, 'tools': tools})
                    raise BudgetEnd('preview_only')
                policy(arm, task_text(case), callback, lambda *_: {}, config)
                write(out / (case + '__' + arm + '.json'), captured[0])
        return
    image = subprocess.run(['docker', 'image', 'inspect', config['base_image_tag'], '--format', '{{.Id}}'],
                           capture_output=True, text=True, check=True).stdout.strip()
    if args.command == 'preflight':
        results = []
        for case in cases:
            box = Sandbox(case, image)
            try:
                state = box.start()
                check = box.execute('execute_bash', {'command': "python -c \"from pathlib import Path; import json; p=Path('/testbed/input'); print(json.dumps({'files':sorted(x.name for x in p.iterdir()),'has_gold':any('answer' in x.name or 'evaluator' in x.name for x in p.iterdir())})); Path('/testbed/scratch.txt').write_text('ok')\""})
                assert check['exit_code'] == 0 and json.loads(check['stdout'])['has_gold'] is False
                readonly = box.execute('execute_bash', {'command': "test ! -w /testbed/input/context.txt"})
                assert readonly['exit_code'] == 0
                editor = box.execute('str_replace_editor', {'command': 'view', 'path': '/testbed/input/context.txt', 'view_range': [1, 3]})
                assert 'observation' in editor and 'error' not in editor
                results.append({'case': case, **state, 'tools_verified': True})
            finally:
                box.close()
        write(DATA / 'environment_preflight.json', {'records': results, 'model_api_calls': 0})
        print(json.dumps({'cases_verified': len(results), 'model_api_calls': 0}))
        return
    if not args.output:
        parser.error('run requires a new --output directory')
    if not os.environ.get(config['model']['api_key_env'], '').strip():
        raise RuntimeError('Missing credential environment variable')
    preflight = read(DATA / 'environment_preflight.json')
    if not all(any(r['case'] == c and r['image_id'] == image for r in preflight['records']) for c in cases):
        raise RuntimeError('Run preflight for the selected cases and current image first')
    args.output.mkdir(parents=True, exist_ok=False)
    rng = random.Random(config['order_seed'])
    plan = []
    for case in cases:
        arms = list(config['arms']); rng.shuffle(arms)
        plan.extend({'case': case, 'arm': arm} for arm in arms)
    hashes = {str(p.relative_to(REPO)).replace('\\', '/'): digest(p) for p in source_paths()}
    write(args.output / 'experiment.lock.json', {'config': config, 'plan': plan, 'source_hashes': hashes,
          'data_manifest_sha256': digest(DATA / 'manifest.json'), 'image_id': image,
          'scope': 'Exactly one run per selected case/arm; no retries or budget extensions'})
    for rel in hashes:
        dst = args.output / 'source_snapshot' / rel
        dst.parent.mkdir(parents=True, exist_ok=True); shutil.copy2(REPO / rel, dst)
    results = []
    for item in plan:
        results.append(run_arm(item['case'], item['arm'], args.output / item['case'] / item['arm'], config, image))
        write(args.output / 'results.json', results)
        print(json.dumps({k: results[-1][k] for k in ('case', 'arm', 'status', 'correct', 'model_calls', 'usage')}), flush=True)
    # Do not print the credential or its hash; verify exact credential bytes never persisted.
    secret = os.environ[config['model']['api_key_env']].encode()
    assert all(secret not in f.read_bytes() for f in args.output.rglob('*') if f.is_file())
    write(args.output / 'credential_check.json', {'credential_persisted': False})


if __name__ == '__main__':
    main()
