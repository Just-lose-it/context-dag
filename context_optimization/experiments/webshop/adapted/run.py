"""Future single-task entry point. Without --execute it only prints a notice."""
import argparse
from datetime import datetime, timezone
import getpass
import hashlib
import json
import os
from pathlib import Path
import shutil
import time
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[4])]
from adapter import HERE, ROOT, PREFIXES, ModelClient, run_episode, verify_upstream, write
from common import METHODS, load_config, initial_observation
import sys
sys.path.insert(0, str(ROOT))


def resolve_selection(session=None, selection_file=None, case=None):
    if (session is not None) == bool(selection_file):
        raise ValueError('Choose exactly one session or selection-file')
    if session is not None:
        if case is not None:
            raise ValueError('case requires selection-file')
        if session < 0:
            raise ValueError('session must be nonnegative')
        return session
    if case is None:
        raise ValueError('selection-file requires an explicit case number')
    value = json.loads(Path(selection_file).read_text(encoding='utf-8'))
    matches = [row for row in value['cases'] if row['case'] == case]
    if len(matches) != 1:
        raise ValueError('Case must occur exactly once in selection file')
    row = matches[0]
    return row['session']


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--method', choices=METHODS, required=True)
    parser.add_argument('--session', type=int, help='Exact WebShop instruction/session ID')
    parser.add_argument('--selection-file', help='Saved WebShop manifest with cases containing case and session')
    parser.add_argument('--case', type=int, help='Exact case number in selection-file; no implicit batch')
    parser.add_argument('--execute', action='store_true', help='Explicitly initialize environment and call model')
    args = parser.parse_args()
    if not args.execute:
        print('Offline only. No environment or model initialized. Use preview.py for prompts.')
        return
    try:
        session = resolve_selection(args.session, args.selection_file, args.case)
    except ValueError as exc:
        parser.error(str(exc))
    verify_upstream()
    config = load_config()
    output = ROOT / 'runs' / (args.method + '_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    output.mkdir(parents=True, exist_ok=False)
    write(output / 'config.json', config)
    write(output / 'task_selection.json', {'session': session,
          'selection_file': args.selection_file, 'case': args.case, 'method': args.method})
    for file in HERE.iterdir():
        if file.suffix in {'.py', '.json', '.md'}:
            shutil.copyfile(file, output / file.name)
    shutil.copytree(HERE / 'prompts', output / 'prompts')
    shutil.copytree(HERE / 'branch_support', output / 'branch_support',
                    ignore=shutil.ignore_patterns('__pycache__'))
    for name in ('sources.json', 'environment.py', 'task_examples.json'):
        source = ROOT.parents[1] / 'datasets/webshop/environment.py' if name == 'environment.py' else ROOT / name
        shutil.copyfile(source, output / name)
    write(output / 'prompt_source.json', {'path': str(ROOT / 'task_examples.json'),
          'sha256': hashlib.sha256((ROOT / 'task_examples.json').read_bytes()).hexdigest()})
    if args.method == 'voting':
        from upstream_voting import source_function, SOURCE_SHA256, COMMIT
        (output / 'upstream_action_selection.py').write_bytes(source_function().encode('utf-8'))
        write(output / 'voting_source.json', {'commit': COMMIT, 'file_sha256': SOURCE_SHA256,
              'function': 'action_selection', 'transformation': 'expandtabs(8); removed source command normalization',
              'source': 'upstream/action_selection.py'})
    env, model = None, None
    started = time.perf_counter()
    result = {'method': args.method, 'success': False, 'score': 0.0, 'status': 'failed', 'model_calls': 0,
              'environment_calls': 0, 'usage': {'prompt_tokens': 0, 'completion_tokens': 0, 'total_tokens': 0}}
    result.update(real_environment_calls=0, exploration_environment_calls=0, replay_environment_calls=0)
    try:
        from branch_support.exploration import ProcessEnv, webshop_factory
        env = ProcessEnv(config['webshop_url'], session)
        task_type = 'webshop'
        obs, info = env.reset()
        initial = initial_observation(obs)
        write(output / 'initial_observation.json', {'observation': initial})
        if args.method in ('rlm', 'llmcompiler'):
            from branch_support.session import record_environment, verify_selected_initial
            record_environment(output, {'url': config['webshop_url'], 'session': session})
            write(output / 'initial_observation_check.json', verify_selected_initial(args.selection_file, args.case, initial))
        key = os.environ.get(config['key_env']) or getpass.getpass('Paratera API key: ')
        if args.method in ('react', 'voting'):
            model = ModelClient(config, args.method, key, output)
            result = run_episode(env, model, args.method, task_type, initial, config, output)
        else:
            from branch_support.session import BranchClient, run_native_episode
            model = BranchClient(config, args.method, key, output)
            if args.method == 'rlm':
                from rlm_method import RLMStrategy as Strategy
            else:
                from compiler_method import CompilerStrategy as Strategy
            strategy = Strategy(model, config, output)
            result = run_native_episode(env, strategy, model, args.method, task_type, initial, config, output,
                exploration_factory=webshop_factory(config['webshop_url'], session))
    except Exception as exc:
        result.update(status='success' if result['success'] else 'failed', error_type=type(exc).__name__,
                      model_calls=getattr(model, 'count', 0))
    finally:
        if env is not None:
            try:
                env.close()
            except Exception as exc:
                result['cleanup_error_type'] = type(exc).__name__
    if args.method in ('rlm', 'llmcompiler'):
        result.update(case=args.case, elapsed_seconds=time.perf_counter() - started)
        if model is not None:
            result['usage'] = model.usage()
        else:
            result['usage'].update(cached_prompt_tokens=0, requests_without_reported_usage=0)
    write(output / 'result.json', result)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
