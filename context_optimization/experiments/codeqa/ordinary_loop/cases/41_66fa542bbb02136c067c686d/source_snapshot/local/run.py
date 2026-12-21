"""Local single-loop runs with isolated inputs and recorded provider requests."""
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
from pathlib import Path
import sys
from threading import Lock
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1] / 'context-dag'
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / 'src'))
from context_optimization.general_dag_mend import runtime
from context_optimization.general_dag_mend.response_utils import extract_numeric_choice
from context_optimization.general_dag_mend.request_contract import work_schema
from context_optimization.experiments.codeqa.question_dag import repl_environment as env
from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import repl_tool, task_text as original_task_text
from context_optimization.experiments.codeqa.common_loop.source.choice_extraction import extract
from context_optimization.experiment_support.client import NoRedirect


def task_text(case):
    text = original_task_text(case)
    suffix = ' (indexed from 0 to 3).'
    if not text.endswith(suffix):
        raise ValueError('Unexpected original task suffix')
    return text[:-len(suffix)] + '\n\n(indexed from 0 to 3).'


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


class BudgetExceeded(RuntimeError):
    pass


FINAL_FORMAT_CORRECTION = (
    'This is not a valid final answer. No tool actions were executed. '
    'Return exactly one number: 0, 1, 2, or 3, as original_task requests. '
    'Do not include explanations, nodes, or actions.'
)


class Model:
    def __init__(self, config, key, out):
        self.config, self.key, self.out = config, key, out
        self.lock = Lock()
        self.count = 0
        self.records = []

    def __call__(self, messages, tools):
        with self.lock:
            if self.count >= self.config['max_model_calls']:
                raise BudgetExceeded('Global model budget exhausted')
            self.count += 1
            index = self.count
        payload = {k: self.config[k] for k in ('model', 'thinking', 'temperature', 'max_tokens')}
        if 'top_p' in self.config:
            payload['top_p'] = self.config['top_p']
        payload['messages'] = deepcopy(messages)
        if tools:
            schema = work_schema(tools)
            schema['properties']['actions']['minItems'] = 0
            payload['response_format'] = {'type': 'json_schema', 'json_schema': {
                'name': 'agent_step', 'strict': True, 'schema': schema}}
        started = time.perf_counter()
        request = urllib.request.Request(self.config['base_url'] + '/chat/completions',
            data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json',
                                                       'Authorization': 'Bearer ' + self.key})
        try:
            # Credentials are confined to the request header, never recorded.
            opener = urllib.request.build_opener(NoRedirect)
            with opener.open(request, timeout=self.config['timeout_seconds']) as response:
                value = json.load(response)
        except Exception as exc:
            write(self.out / 'provider' / f'{index:03d}_error.json',
                  {'request': payload, 'error_type': type(exc).__name__})
            raise
        record = {'request': payload, 'response': value, 'elapsed_seconds': time.perf_counter() - started}
        write(self.out / 'provider' / f'{index:03d}.json', record)
        with self.lock:
            self.records.append(record)
        choice = value['choices'][0]
        if choice.get('finish_reason') == 'length':
            return {'content': '', '_truncated': True}
        if choice.get('finish_reason') != 'stop':
            return {'content': '', '_invalid': True}
        reply = choice['message']
        if not tools:
            return {'content': reply.get('content') or ''}
        try:
            import jsonschema
            decoded = json.loads(reply['content'])
            jsonschema.validate(decoded, schema)
        except (ValueError, KeyError, TypeError, jsonschema.ValidationError):
            return {'content': '', '_invalid': True}
        return {'content': decoded['content'], 'tool_calls': [
            {'id': f'call_{index}_{i}', 'type': 'function', 'function': {
                'name': a['tool'], 'arguments': json.dumps(a['arguments'], ensure_ascii=False)}}
            for i, a in enumerate(decoded['actions'])]}


def guarded_complete(model):
    def complete(messages, tools):
        # Never execute incomplete structured output. Recovery consumes the same global budget.
        history = deepcopy(messages)
        while True:
            reply = model(history, tools)
            if reply.pop('_truncated', False) or reply.pop('_invalid', False):
                history.append({'role': 'user', 'content': 'The previous response was incomplete or invalid; no actions were executed. Return a complete response using the required format.'})
                continue
            return reply
    return complete


def single(task, complete, execute, limit, history=None, *, context_metadata=None):
    tools = [repl_tool()]
    allowed = {'repl'}
    messages = [{'role': 'system', 'content': (HERE / 'single_prompt.txt').read_text(encoding='utf-8')},
                {'role': 'user', 'content': task}]
    if context_metadata is not None:
        metadata_text = (
            f"Your context is a {context_metadata['context_type']} with "
            f"{context_metadata['context_total_length']} total characters, and is broken up "
            f"into chunks of char lengths: {context_metadata['context_lengths']}."
        )
        messages.insert(1, {'role': 'user', 'content': metadata_text})
    if history is not None:
        history.extend(messages)
        messages = history
    for _ in range(limit):
        reply = complete(deepcopy(messages), deepcopy(tools))
        truncated = reply.pop('_truncated', False)
        messages.append({'role': 'assistant', **deepcopy(reply)})
        calls = reply.get('tool_calls') or []
        if not calls and truncated:
            continue
        if not calls:
            if ('answer with exactly one number choice using only the choices provided' in task
                    and extract_numeric_choice(reply.get('content')) is None):
                messages.append({'role': 'user', 'content': FINAL_FORMAT_CORRECTION})
                tools = []
                continue
            return reply.get('content'), messages
        batch = []
        for call in calls:
            name = call['function']['name']
            try:
                args = json.loads(call['function']['arguments'])
                if name not in allowed or not isinstance(args, dict) or not tools:
                    raise ValueError('Invalid tool call; no action executed')
            except (ValueError, TypeError) as exc:
                messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                 'content': json.dumps({'error': str(exc), 'executed': False})})
                continue
            batch.append((call, name, args))
        for call, name, args in batch:
            observation = execute.for_node('A', name, args)
            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(observation, ensure_ascii=False)})
    raise BudgetExceeded('Single-loop turn budget exhausted')


def fixture():
    context = ('# config.py\nDEFAULT_BACKEND = "amber"\n'
               'def selected_backend(config):\n    return config.get("engine", DEFAULT_BACKEND)\n'
               '# registry.py\nREGISTRY = {"amber": "VectorEngine", "violet": "ScalarEngine"}\n'
               '# factory.py\ndef build(config):\n    return REGISTRY[selected_backend(config)]\n')
    question = ('Which registry value does build({}) select?\n'
                '0: ScalarEngine\n1: VectorEngine\n2: None\n3: engine')
    task = ('You are a helpful assistant that can answer questions about code repositories. '
            'You must answer the given question: ' + question +
            '\nbased on the stored context answer with exactly one number choice using only the choices provided. '
            'Return exactly one number from 0 to 3. Inspect context through repl before answering.')
    public = HERE / 'synthetic_data/cases/synthetic/public'
    public.mkdir(parents=True, exist_ok=True)
    (public / 'context.txt').write_text(context, encoding='utf-8')
    write(public / 'question.json', {'question': question})
    write(HERE / 'synthetic_data/manifest.json', {'records': [{'case': 'synthetic',
          'context_sha256': hashlib.sha256((public / 'context.txt').read_bytes()).hexdigest()}]})
    return context, task


def run_arm(arm, config, key, out, context, task, *, case='synthetic', dataset=None):
    out.mkdir(parents=True, exist_ok=False)
    write(out / 'config.json', config)
    write(out / 'task.json', {'task': task, 'synthetic': case == 'synthetic', 'case': case})
    snapshot = out / 'source_snapshot'
    import shutil
    shutil.copytree(HERE, snapshot / 'local', ignore=shutil.ignore_patterns('runs', '__pycache__', 'synthetic_data'))
    shutil.copytree(ROOT / 'context_optimization/general_dag_mend', snapshot / 'general_dag_mend', ignore=shutil.ignore_patterns('__pycache__'))
    for source in [Path(env.__file__), Path(sys.modules[extract.__module__].__file__)]:
        shutil.copy2(source, snapshot / source.name)
    env.DATA = dataset or HERE / 'synthetic_data'
    sandbox = env.Sandbox(case, config['image'], log_dir=out / 'repl')
    model = Model(config, key, out)
    trace, observations = [], []
    lock = Lock()
    environment_calls = 0
    def execute(name, args):
        return execute.for_node('A', name, args)
    def for_node(node, name, args):
        nonlocal environment_calls
        with lock:
            if environment_calls >= config['max_environment_calls']:
                raise BudgetExceeded('Global environment budget exhausted')
            environment_calls += 1
            index = environment_calls
        try:
            result = sandbox.execute_for_node(node, name, args)
        except (ValueError, TypeError) as exc:
            result = {'error': str(exc), 'executed': False}
        row = {'index': index, 'node': node, 'tool': name, 'arguments': args, 'observation': result}
        with lock:
            observations.append(row)
        write(out / 'observations' / f'{index:03d}.json', row)
        return result
    execute.for_node, execute.close_node = for_node, sandbox.close_node
    result = {'arm': arm, 'case': case, 'status': 'starting', 'answer': None}
    started = time.perf_counter()
    try:
        write(out / 'environment.json', sandbox.start())
        complete = guarded_complete(model)
        if arm == 'single_loop':
            result['answer'], trace = single(task, complete, execute, config['max_model_calls'], trace,
                context_metadata={'context_type': 'str', 'context_total_length': len(context), 'context_lengths': [len(context)]})
        else:
            result['answer'] = runtime.build([repl_tool()], execute).run(task, complete, trace=trace,
                context_metadata={'context_type': 'str', 'context_total_length': len(context), 'context_lengths': [len(context)]},
                max_nodes=config['max_nodes'], max_workers=config['max_workers'],
                max_model_calls=config['max_model_calls'], worker_turn_limit=config['worker_turn_limit'],
                max_turns=config['finalizer_turn_limit'])
        result['status'] = 'concluded'
    except Exception as exc:
        result.update(status='failed', error_type=type(exc).__name__, error=str(exc))
    finally:
        try:
            sandbox.close()
        except Exception as exc:
            result['cleanup_error'] = type(exc).__name__
    choice, rule = extract(result['answer'])
    # Evaluation-only answer is opened after the trajectory has terminated.
    expected = 'B' if case == 'synthetic' else json.loads(
        (dataset / 'cases' / case / 'evaluator_only.json').read_text(encoding='utf-8'))['answer']
    result.update(predicted=choice, expected=expected, extraction_rule=rule, correct=choice is not None and choice == expected,
                  final_format_corrections=sum(m.get('role') == 'user' and m.get('content') == FINAL_FORMAT_CORRECTION
                                               for m in trace if isinstance(m, dict)),
                  model_calls=model.count, environment_calls=environment_calls,
                  elapsed_seconds=time.perf_counter() - started,
                  usage={k: sum(r['response'].get('usage', {}).get(k, 0) or 0 for r in model.records)
                         for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')})
    write(out / 'trace.json', trace)
    write(out / 'result.json', result)
    hashes = {str(p.relative_to(out)): hashlib.sha256(p.read_bytes()).hexdigest()
              for p in out.rglob('*') if p.is_file()}
    write(out / 'hashes.json', hashes)
    print(json.dumps(result, ensure_ascii=True), flush=True)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--smoke', action='store_true')
    mode.add_argument('--first', type=int, choices=[10], help='Authorized ordered pilot: first ten frozen cases')
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--key-stdin', action='store_true')
    args = parser.parse_args()
    config = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    if args.first:
        from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import DATA
        records = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records'][:args.first]
        selected = []
        for row in records:
            public = DATA / 'cases' / row['case'] / 'public'
            digest = hashlib.sha256((public / 'context.txt').read_bytes()).hexdigest()
            if digest != row['context_sha256']:
                raise ValueError('Source hash differs: ' + row['case'])
            answer_path = DATA / 'cases' / row['case'] / 'evaluator_only.json'
            if not answer_path.is_file():
                raise ValueError('Missing evaluator record: ' + row['case'])
            selected.append({'case': row['case'], 'context_sha256': digest,
                             'task_sha256': hashlib.sha256(task_text(row['case']).encode()).hexdigest()})
        if args.preflight:
            print(json.dumps({'preflight_passed': True, 'selection': selected, 'temperature': config['temperature']}))
            return
    key = sys.stdin.readline().strip() if args.key_stdin else getpass('API key (not saved): ')
    if not key:
        raise ValueError('API key required')
    stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ')
    root = HERE / 'runs' / stamp
    if args.first:
        config['formal_experiment_enabled'] = True
        write(root / 'protocol.json', {'selection': selected, 'config': config,
              'order': 'frozen manifest first ten, sequential', 'attempts_per_case': 1,
              'user_authorized': 'single loop first ten pilot; temperature zero; no DAG'})
        results = []
        print('RUN_DIR ' + str(root), flush=True)
        for row in selected:
            case = row['case']
            print('START ' + case, flush=True)
            context = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
            results.append(run_arm('single_loop', config, key, root / case, context,
                                   task_text(case), case=case, dataset=DATA))
            write(root / 'summary.json', {'synthetic_only': False, 'completed': len(results),
                  'planned': len(selected), 'correct': sum(r['correct'] for r in results),
                  'results': results})
        return
    context, task = fixture()
    # Smoke has an explicit small spend ceiling, separate from the proposed formal protocol.
    config['max_model_calls'] = 24
    config['max_environment_calls'] = 24
    results = [run_arm(arm, config, key, root / arm, context, task) for arm in config['arms']]
    write(root / 'summary.json', {'synthetic_only': True, 'formal_experiment_started': False, 'results': results})
    if not all(r['status'] == 'concluded' and r['correct'] and r['environment_calls'] > 0 for r in results):
        raise SystemExit(1)


if __name__ == '__main__':
    main()
