"""Credential-free native LocalREPL child, contacted only over stdin/stdout JSON."""
import argparse
import json
from pathlib import Path
import sys
import types


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--native-root', required=True)
    args = parser.parse_args()
    root = Path(args.native_root)
    # Avoid importing unrelated top-level clients/loggers into this read-only worker.
    for name, sub in [('rlm', 'rlm'), ('rlm.core', 'rlm/core'), ('rlm.environments', 'rlm/environments')]:
        package = types.ModuleType(name)
        package.__path__ = [str(root / sub)]
        sys.modules[name] = package
    from rlm.environments.local_repl import LocalREPL

    def send(value):
        sys.__stdout__.write(json.dumps(value, ensure_ascii=False) + '\n')
        sys.__stdout__.flush()

    def subqueries(prompts):
        send({'type': 'subqueries', 'prompts': prompts})
        value = json.loads(sys.__stdin__.readline())
        if 'error_type' in value:
            raise RuntimeError('Submodel failed: ' + value['error_type'] + ': ' + value.get('message', ''))
        return value['responses']

    class Repl(LocalREPL):
        def _llm_query(self, prompt, model=None):
            if not self.allowed:
                raise ValueError('Submodel helpers unavailable to this method')
            return subqueries([prompt])[0]

        def _llm_query_batched(self, prompts, model=None):
            if not self.allowed:
                raise ValueError('Submodel helpers unavailable to this method')
            return subqueries(prompts)

    first = json.loads(sys.__stdin__.readline())
    env = Repl(context_payload=first['context'])
    env.allowed = first['allow_submodels']
    if first.get('environment_helpers'):
        def environment(name, arguments):
            send({'type': 'environment', 'name': name, 'arguments': arguments})
            value = json.loads(sys.__stdin__.readline())
            if 'error_type' in value:
                raise RuntimeError('Environment helper failed: ' + value['error_type'] + ': ' + value.get('message', ''))
            return value['result']

        def observe():
            return environment('observe', {})

        def explore(command, branch='default'):
            return environment('explore', {'command': command, 'branch': branch})

        def explore_batched(trials):
            return environment('explore_batched', {'trials': trials})

        env.globals.update(observe=observe, explore=explore, explore_batched=explore_batched)
        if first.get('real_actions'):
            def act(command):
                return environment('act', {'command': command})
            env.globals['act'] = act
    send({'type': 'ready'})
    try:
        for line in sys.__stdin__:
            message = json.loads(line)
            if message['op'] == 'close':
                break
            result = env.execute_code(message['code'])
            # Only stdout/stderr and variable names cross the process boundary.
            send({'type': 'result', 'stdout': result.stdout, 'stderr': result.stderr,
                  'variables': [k for k, v in result.locals.items() if not k.startswith('_')
                                and isinstance(v, (str, int, float, bool, list, dict, tuple))],
                  'execution_time': result.execution_time})
    finally:
        env.cleanup()


if __name__ == '__main__':
    main()
