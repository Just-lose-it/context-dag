"""General DAG experiment adapter: scoped inputs, repository tools and explicit node endings."""
import argparse
from getpass import getpass
from pathlib import Path
import sys
import os
import threading
import types
from . import driver, scratch_run

from context_optimization.handoff_study.common.legacy_dag import (
    SOURCE, ROOT_TASK, TOOL_NOTE, worker_prompt, extend_original,
)
NODE_TURN_LIMIT = 8
load_inputs = scratch_run.fresh_inputs


def run(bundle, summary, complete, execute, **limits):
    tools = [t for t in scratch_run.fresh_tools(bundle)
             if t['function']['name'] in ('execute_bash', 'str_replace_editor')]
    lock = threading.Lock()
    counts = {'model_calls': 0, 'environment_calls': 0}
    trace = []
    def guarded_complete(messages, schemas):
        with lock:
            if counts['model_calls'] >= limits['max_turns']:
                raise RuntimeError('global_model_budget_exhausted')
            counts['model_calls'] += 1
            # The saved-request/controller client is serial; original DAG workers
            # and stage scheduling remain unchanged.
            return complete(messages, schemas)
    def guarded_execute(name, args):
        with lock:
            if counts['environment_calls'] >= limits['max_environment_calls']:
                raise RuntimeError('global_environment_budget_exhausted')
            counts['environment_calls'] += 1
            return execute(name, args)
    module, original_prompt, modified = extend_original(tools, guarded_execute)
    status = 'model_concluded_not_test_scored'
    answer = None
    try:
        answer = module.run(bundle['original_task'], guarded_complete, trace=trace,
                            max_nodes=12, max_turns=NODE_TURN_LIMIT, max_workers=4)
    except RuntimeError as error:
        if 'budget_exhausted' in str(error) or 'ReAct turn limit' in str(error):
            status = str(error)
        else:
            raise
    handoffs = [e for e in trace if e['event'] == 'handoff']
    return {'status': status, **counts, 'history_calls': sum(e['event'] == 'observation' and e.get('tool') == 'read_trajectory' for e in trace),
            'subgoal_summaries': sum(e['event'] == 'summary' for e in trace),
            'summary_api_calls': sum(e['event'] == 'summary_request' for e in trace),
            'dag_reads': sum(e['event'] == 'observation' and e['tool'] == 'read_dag' for e in trace),
            'spawn_calls': sum(e['event'] == 'spawn' for e in trace),
            'nodes': handoffs, 'trace': trace, 'answer': answer,
            'original_worker_prompt': original_prompt, 'actual_worker_prompt': module.WORKER_PROMPT,
            'original_finalizer_prompt': module.FINALIZER_PROMPT,
            'original_runtime_sha256': driver.digest(SOURCE),
            'extended_source': modified, 'per_node_turn_limit': NODE_TURN_LIMIT, 'max_workers': getattr(module, 'effective_workers', 4)}


def launch(release, out):
    controller = scratch_run.isolated_module('driver.py', '_native_driver')
    # Adapt reporting in memory without changing the frozen scoring implementation.
    controller_source = Path(controller.__file__).read_text(encoding='utf-8').replace(
        'score=scored, summary_api_calls=0)',
        "score=scored, summary_api_calls=result.get('summary_api_calls', 0))")
    exec(compile(controller_source, controller.__file__, 'exec'), controller.__dict__)
    controller.load_case = load_inputs
    controller.verify_agent = scratch_run.clean_agent
    controller.run = run
    live = scratch_run.isolated_module('live_run.py', '_native_live')
    live_source = Path(live.__file__).read_text(encoding='utf-8').replace(
        "'calls': client.calls if client else [], 'summary_api_calls': 0,",
        "'calls': client.calls if client else [], 'summary_api_calls': sum("
        "__import__('json').loads(read(p)['messages'][1]['content']).get('purpose') == 'subgoal_summary' "
        "for p in out.glob('request_*.json')),")
    exec(compile(live_source, live.__file__, 'exec'), live.__dict__)
    live.load_case = load_inputs
    live.run_case = controller.run_case
    return live.launch(release, scratch_run.CASE, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--key-stdin', action='store_true')
    args = parser.parse_args()
    if args.key_stdin:
        os.environ['PARATERA_API_KEY'] = getpass('API credential (hidden): ').strip()
    print(launch(args.release, args.output)['metrics'], flush=True)


if __name__ == '__main__':
    main()
