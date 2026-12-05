"""Run the current diagnostic DAG, pausing before every reply's tools for controller review."""
import argparse
from context_optimization.handoff_study.common.io import ControllerStop
import json
from getpass import getpass
import os
from pathlib import Path
import time

from . import driver, scratch_run
from .subgoal_run import configure




def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--key-stdin', action='store_true')
    parser.add_argument('--case', choices=['pydantic', 'monai'], default='pydantic')
    args = parser.parse_args()
    if args.key_stdin:
        import sys
        os.environ['PARATERA_API_KEY'] = (getpass('API credential (hidden): ') if sys.stdin.isatty()
                                         else sys.stdin.readline()).strip()
    review = args.output.with_name(args.output.name + '.review')
    review.mkdir(parents=True, exist_ok=False)
    if args.case == 'monai':
        from .monai_run import build_native
        native = configure(build_native())
    else:
        native = configure(scratch_run.isolated_module('native_run.py', '_supervised_native'))
    base_extend = native.extend_original
    def extend(tools, execute):
        module, original, source = base_extend(tools, execute)
        driver.write_new(review / 'prompt.json', {'worker': module.WORKER_PROMPT,
                                                 'root_task': module.ROOT_TASK,
                                                 'finalizer': module.FINALIZER_PROMPT,
                                                 'original_runtime_sha256': driver.digest(native.SOURCE)})
        return module, original, source
    native.extend_original = extend
    base_run = native.run
    index = 0
    def run(bundle, summary, complete, execute, **limits):
        def reviewed(messages, tools):
            nonlocal index
            reply = complete(messages, tools)
            index += 1
            driver.write_new(review / ('pending_%03d.json' % index), {
                'index': index, 'context': messages[1], 'reply': reply,
                'finalizer': not tools and json.loads(messages[1]['content']).get('purpose') != 'subgoal_summary',
                'summary': json.loads(messages[1]['content']).get('purpose') == 'subgoal_summary',
            })
            decision = review / ('decision_%03d.txt' % index)
            deadline = time.monotonic() + 600
            while not decision.exists():
                if (review / 'STOP.txt').exists() or time.monotonic() > deadline:
                    driver.write_new(review / 'stopped.json', {'status': 'stopped_before_pending_tools',
                                                              'responses': index, 'scored': False})
                    raise ControllerStop('Controller stop or review timeout')
                time.sleep(0.2)
            value = decision.read_text(encoding='utf-8').strip()
            if value != 'allow':
                driver.write_new(review / 'stopped.json', {'status': 'stopped_before_pending_tools',
                                                          'reason': value, 'responses': index, 'scored': False})
                raise ControllerStop(value)
            return reply
        return base_run(bundle, summary, reviewed, execute, **limits)
    native.run = run
    try:
        result = native.launch(args.release, args.output)
        print(result['metrics'], flush=True)
    except ControllerStop as error:
        print('Stopped before pending tools: ' + str(error), flush=True)


if __name__ == '__main__':
    main()
