"""CodeQA single-loop runner. Import and preflight never call the model."""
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
from threading import Lock
import time

ROOT = Path(__file__).resolve().parents[4]
sys.path[:0] = [str(ROOT), str(ROOT / 'src')]

from context_optimization.ordinary_loop.runtime import run as single, FINAL_FORMAT_CORRECTION
from context_optimization.ordinary_loop.request_contract import guarded_complete
from context_optimization.experiments.codeqa.question_dag import repl_environment as env
from .client import Model, write
from .codeqa_adapter import DATA, task_text
from .choice_extraction import extract

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[3]
CORE = ROOT / 'context_optimization/ordinary_loop'

def run_case(config, key, out, context, task, *, case, dataset=DATA):
    out.mkdir(parents=True, exist_ok=False)
    write(out / 'config.json', config)
    write(out / 'task.json', {'task': task, 'synthetic': case == 'synthetic', 'case': case})
    snapshot = out / 'source_snapshot'
    import shutil
    shutil.copytree(CORE, snapshot / 'ordinary_loop', ignore=shutil.ignore_patterns('__pycache__'))
    for name in ('runner.py', 'client.py', 'codeqa_adapter.py', 'choice_extraction.py', 'config.json'):
        shutil.copyfile(HERE / name, snapshot / name)
    shutil.copytree(ROOT / 'context_optimization/general_dag_mend', snapshot / 'general_dag_mend', ignore=shutil.ignore_patterns('__pycache__'))
    for source in [Path(env.__file__), Path(sys.modules[extract.__module__].__file__)]:
        shutil.copy2(source, snapshot / source.name)
    env.DATA = dataset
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
    result = {'arm': 'single_loop', 'case': case, 'status': 'starting', 'answer': None}
    started = time.perf_counter()
    try:
        write(out / 'environment.json', sandbox.start())
        complete = guarded_complete(model)
        result['answer'], trace = single(task, complete, execute, config['max_model_calls'], trace,
            context_metadata={'context_type': 'str', 'context_total_length': len(context), 'context_lengths': [len(context)]})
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


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--case', required=True)
    parser.add_argument('--preflight', action='store_true')
    parser.add_argument('--output-root', type=Path, default=HERE / 'runs')
    args = parser.parse_args(argv)
    config = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    selected = next((r for r in json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records'] if r['case'] == args.case), None)
    if selected is None:
        raise ValueError('Case is not in the frozen final50 manifest')
    context_path = DATA / 'cases' / args.case / 'public/context.txt'
    if hashlib.sha256(context_path.read_bytes()).hexdigest() != selected['context_sha256']:
        raise ValueError('Context hash differs')
    task = task_text(args.case)
    env.verify_vendor()
    if args.preflight:
        print(json.dumps({'case': args.case, 'preflight_passed': True, 'temperature': config['temperature']}))
        return
    key = os.environ.get('PARATERA_API_KEY', '').strip() or getpass('API key (not saved): ')
    if not key:
        raise ValueError('API key required')
    out = args.output_root / (args.case + '_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    run_case(config, key, out, context_path.read_text(encoding='utf-8'), task, case=args.case)


if __name__ == '__main__':
    main()
