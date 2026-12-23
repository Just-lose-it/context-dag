"""Single explicit task only. Default is offline and does not import WebShop."""
import argparse
from datetime import datetime, timezone
import getpass
import json
import os
from pathlib import Path
import shutil
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[4])]
from adapter import HERE, Model, configuration, run_episode, write
from examples import PREFIXES
from exploration import ProcessEnv, webshop_factory
import sys
sys.path.insert(0, str(HERE.parent))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--execute', action='store_true')
    parser.add_argument('--session', type=int)
    args = parser.parse_args()
    if not args.execute:
        print('Offline only. No environment or model initialized.')
        return
    if args.session is None or args.session < 0:
        parser.error('--execute requires exactly one explicit --session')
    config = configuration()
    task_type = 'webshop'
    output = HERE.parent / 'runs' / ('dag_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    output.mkdir(parents=True, exist_ok=False)
    write(output / 'config.json', config)
    write(output / 'selection.json', {'session': args.session, 'task_type': task_type})
    shutil.copytree(HERE / 'core', output / 'source/core', ignore=shutil.ignore_patterns('__pycache__'))
    for file in HERE.iterdir():
        if file.is_file() and file.suffix in {'.py', '.json', '.md', '.diff'}:
            target = output / 'source' / file.name
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(file, target)
    shutil.copyfile(HERE.parent / 'adapted/config.json', output / 'source/shared_config.json')
    shutil.copyfile(HERE.parent / 'adapted/common.py', output / 'source/shared_common.py')
    shutil.copyfile(HERE.parent / 'task_examples.json', output / 'source/task_examples.json')
    for name in ('environment.py', 'sources.json'):
        source = HERE.parents[2] / 'datasets/webshop/environment.py' if name == 'environment.py' else HERE.parent / name
        shutil.copyfile(source, output / 'source' / name)
    key = os.environ.get(config['key_env']) or getpass.getpass('Paratera API key: ')
    complete = Model(config, key, output)
    env = ProcessEnv(config['webshop_url'], args.session)
    try:
        obs, _ = env.reset()
        initial = obs[0]
        print(json.dumps(run_episode(env, complete, task_type, initial, config, output,
            exploration_factory=webshop_factory(config['webshop_url'], args.session)), ensure_ascii=False))
    finally:
        env.close()


if __name__ == '__main__':
    main()
