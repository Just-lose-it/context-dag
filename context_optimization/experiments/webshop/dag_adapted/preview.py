"""Offline prompt rendering only; no model or environment initialization."""
import argparse
from pathlib import Path
import json
from types import SimpleNamespace
from threading import RLock
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[4])]
from adapter import HERE, configuration, _budget_module
from examples import PREFIXES, demonstrations, task_examples
from core.prompts import WORKER_INIT_PROMPT, WORKER_PROMPT, SUMMARY_PROMPT, FINALIZER_INIT_PROMPT, FINALIZER_PROMPT


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-type', choices=PREFIXES, default='webshop')
    args = parser.parse_args()
    config = configuration()
    budget = SimpleNamespace(config=config, method='dag', count=1,
        world=SimpleNamespace(lock=RLock(), calls=0, exploration_calls=0, replay_calls=0,
                              budget_nodes_remaining=lambda: config['dag']['max_nodes'] - 1))
    init = WORKER_INIT_PROMPT.replace('{context_metadata}', '').replace('{task_examples}', task_examples(args.task_type))
    target = HERE / 'prompt_preview'
    target.mkdir(exist_ok=True)
    for name, text in [('worker_initialization.txt', init), ('worker_operation.txt', WORKER_PROMPT),
                       ('summary.txt', SUMMARY_PROMPT), ('finalizer_initialization.txt', FINALIZER_INIT_PROMPT),
                       ('finalizer_operation.txt', FINALIZER_PROMPT)]:
        if name in ('worker_operation.txt', 'finalizer_operation.txt'):
            context = {'node': 'A'} if name == 'worker_operation.txt' else {'finalizer_round': 1}
            text = _budget_module.budget_messages(budget, [
                {'role': 'system', 'content': text}, {'role': 'user', 'content': json.dumps(context)}])[0]['content']
        (target / name).write_text(text, encoding='utf-8')
    print(json.dumps({'mode': 'offline_preview', 'example_keys': [d['key'] for d in demonstrations(args.task_type)], 'directory': str(target)}))


if __name__ == '__main__':
    main()
