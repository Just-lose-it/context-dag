"""Process transport for the unchanged, pinned RLM Python execution engine."""
import argparse
import json
import os
from pathlib import Path
import sys
import types


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--vendor', required=True)
    parser.add_argument('--context', required=True)
    args = parser.parse_args()
    # Load the environment dependency closure without importing the RLM controller.
    package = types.ModuleType('rlm')
    package.__path__ = [str(Path(args.vendor) / 'rlm')]
    sys.modules['rlm'] = package
    from rlm.environments.local_repl import LocalREPL
    from rlm.core.types import CodeBlock, RLMIteration
    from rlm.utils.parsing import format_iteration
    source = Path(args.context).read_text(encoding='utf-8')
    wire = sys.stdout
    def send(value):
        wire.write(json.dumps(value, ensure_ascii=True) + '\n')
        wire.flush()
    with LocalREPL(context_payload=source) as repl:
        # Only the Python tool is migrated. Model-call helpers are not exposed.
        repl.globals.pop('llm_query', None)
        repl.globals.pop('llm_query_batched', None)
        send({'type': 'ready', 'pid': os.getpid(), 'context_chars': len(source)})
        for line in sys.stdin:
            request = json.loads(line)
            if request.get('op') == 'close':
                send({'type': 'closed'})
                break
            if request.get('op') != 'execute' or not isinstance(request.get('code'), str):
                send({'type': 'error', 'error': 'Expected execute with Python code'})
                continue
            code = request['code']
            result = repl.execute_code(code)
            iteration = RLMIteration(prompt='', response='', code_blocks=[CodeBlock(code, result)])
            output = format_iteration(iteration, max_character_length=20000)[1]['content']
            send({'type': 'result', 'output': output, 'raw': {
                'code': code, 'stdout': result.stdout, 'stderr': result.stderr,
                'execution_time': result.execution_time,
                'variable_names': sorted(result.locals), 'llm_calls': []}})


if __name__ == '__main__':
    main()
