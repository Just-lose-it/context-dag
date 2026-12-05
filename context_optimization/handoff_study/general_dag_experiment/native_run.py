"""General DAG experiment adapter: scoped inputs, repository tools and explicit node endings."""
import argparse
from getpass import getpass
from pathlib import Path
import sys
import os
import threading
import types
from . import driver, scratch_run

IDENTITY = ('You are a node in a DAG, responsible for one phase or subtask of the overall task, '
            'so that you can maintain a more focused context.')
ROOT_TASK = ('Make initial observations of original_task, then decide how to advance it: '
             'split and delegate focused subtasks through spawn, or choose one phase or subtask to carry out yourself. '
             'If you choose to carry out work yourself, first state its scope, why you chose it, and its completion condition. '
             'Keep all work and delegation directed toward completing original_task under its stated constraints.')
TOOL_NOTE = 'Use execute_bash to run repository commands and str_replace_editor to view or edit repository files.'
SOURCE = driver.ROOT.parent / 'general_dag/legacy_runtime.py'
NODE_TURN_LIMIT = 8
load_inputs = scratch_run.fresh_inputs
DELEGATION_GUIDANCE = 'You are strongly encouraged to use spawn to delegate subsequent tasks rather than completing the entire task yourself.'
MILESTONE_PROMPT = IDENTITY + ' ' + DELEGATION_GUIDANCE + '''

original_task is the overall DAG goal and its constraints. All observations, actions, delegation, and reported results must serve completion of that original task. Keep its requirements intact when dividing work; do not replace the overall goal with a narrower or unrelated objective.

If a parent has assigned you a task, use that assignment as your scope. After initial observations, state your understanding of the assignment and what observation would establish its completion; do not choose a different milestone. You may delegate focused parts within that scope when useful.

If no specific phase or subtask has been assigned, make initial observations and decide whether to split and delegate the work directly through spawn, or choose one phase or subtask to carry out yourself. You do not need to complete a milestone before delegating. If you choose to carry out work yourself, first state its scope, why you chose it, and what observation would establish its completion.

For example, a coding task can be divided into the following phases. These illustrate possible assignments; you may delegate directly. If you perform work yourself, stay within your chosen or assigned scope:
- Reproduce a reported failure and record the observed behavior.
- Identify the cause of a reproduced failure and provide supporting evidence.
- Implement an agreed fix and report the changes made.
- Verify a candidate fix and report the test results.

These are examples, not a required sequence. Use them to divide unassigned work or subdivide your existing assignment, according to the current state and the findings already available in the DAG.'''
MILESTONE_HANDOFF = ('When your chosen or assigned work is complete, publish your findings. '
                     'Check the DAG assignments before creating follow-up nodes. Spawn only for necessary remaining work '
                     'not already covered by another node; do not duplicate pending, running, or completed assignments. '
                     'If all remaining work is already covered, publish your result and yield. '
                     'If your assignment cannot proceed, report the blocker and arrange a focused follow-up when possible; '
                     'do not claim the overall task is complete.')


def worker_prompt(original):
    assert 'read_dag:' in original and 'spawn:' in original and 'yield:' in original
    return MILESTONE_PROMPT + '''

Observe the DAG to decide your next action.

read_dag: Inspect the graph; use verbose mode to read findings from your source nodes. Use read_evidence, when available, to inspect relevant passages and assess what to delegate.

spawn: Delegate focused phase-level tasks or subquestions when useful, including before doing substantive work yourself. This keeps each node's context focused and lets independent subtasks run in parallel. Give each new node a unique ID, a focused prompt, relevant passage IDs or scope, and its source node IDs. sources must contain existing DAG node IDs, not evidence or document IDs. Each assignment must explain how it contributes to original_task and preserve the applicable original constraints. Ask for brief findings, supporting file locations, commands and observed outputs or document references, and remaining gaps. Cite evidence IDs only when supplied; do not invent them. Publish verified findings and gaps in result when calling spawn or yield. ''' + MILESTONE_HANDOFF + ''' Spawn ends your execution. New nodes run after the entire current scheduling stage ends; they can use results from the declared sources. Each node has a separate conversation: use result and source IDs to transfer necessary context.

yield: End this node and publish its findings and gaps in result. This node will not resume. Do not use yield to wait for a dependency and continue later; create a follow-up node with the necessary source IDs instead. When no follow-up nodes remain after a scheduling stage, a separate finalizer combines the published results and identifies unresolved gaps.

End your node through spawn or yield, not a plain-text final answer. A text-only progress statement does not end the node or the DAG. Call spawn or yield on its own after any needed observations return.''' + '\n\n' + TOOL_NOTE


def extend_original(env_tools, execute):
    source = SOURCE.read_text(encoding='utf-8')
    old = 'tools = TOOLS + ([EVIDENCE_TOOL] if evidence else [])'
    new = 'tools = TOOLS + ENV_TOOLS + ([EVIDENCE_TOOL] if evidence else [])'
    dispatch = '                else:\n                    raise ValueError(f"Unknown tool: {name}")'
    replacement = ('                elif name in ENV_NAMES:\n'
                   '                    observation = EXECUTE(name, args)\n' + dispatch)
    assert source.count(old) == source.count(dispatch) == 1
    root = 'nodes = {"A": Node("A", task)}'
    assert source.count(root) == 1
    modified = source.replace(old, new).replace(dispatch, replacement).replace(
        root, 'nodes = {"A": Node("A", ROOT_TASK)}')
    # Keep these behavioral changes local to the experiment; the original DAG stays intact.
    patches = {
        '"created_by": node.created_by, "sources": list(node.sources)}':
            '"created_by": node.created_by, "sources": list(node.sources), "task": node.prompt}',
        'return "conclude", {"result": answer}':
            'messages.append({"role": "assistant", "content": answer})\n'
            '                messages.append({"role": "user", "content": '
            '"This is a progress statement. Continue within your assigned scope; '
            'end this node with spawn or yield, publishing findings and gaps in result."})\n'
            '                continue',
    }
    for before, after in patches.items():
        assert modified.count(before) == 1
        modified = modified.replace(before, after)
    module = types.ModuleType(__package__ + '._native_extended')
    sys.modules[module.__name__] = module
    exec(compile(modified, str(SOURCE), 'exec'), module.__dict__)
    original_prompt = module.WORKER_PROMPT
    module.WORKER_PROMPT = worker_prompt(original_prompt)
    # The original yield tool description suggests a resumable wait; match actual semantics.
    for tool in module.TOOLS:
        if tool['function']['name'] == 'yield':
            tool['function']['description'] = 'End this node permanently and publish findings and gaps in result; it will not resume.'
    module.ROOT_TASK = ROOT_TASK
    module.ENV_TOOLS = env_tools
    module.ENV_NAMES = {t['function']['name'] for t in env_tools}
    module.EXECUTE = execute
    return module, original_prompt, modified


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
