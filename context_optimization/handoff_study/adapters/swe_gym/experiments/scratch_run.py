"""One fresh-start Pydantic experiment; isolated hooks leave frozen code intact."""
import argparse
from copy import deepcopy
from getpass import getpass
import importlib.util
import json
import os
from pathlib import Path
import sys

from . import driver, runtime

CASE = '10_pydantic__pydantic-8511'
SYSTEM = '''Implement the original coding task from its original repository base commit.
No previous investigation, summary, repair, or reproduction script is supplied.
Read the original task, inspect the repository, reproduce the issue, make the
minimal required source change, and verify it. Preserve original task constraints.
Historical work and results from other experiments are unavailable.

This is a General DAG coding run. Nodes share one live isolated repository and
execute in deterministic serial order. read_dag(verbose=true) returns published
results of your explicit sources. When useful, spawn focused follow-up nodes
with unique IDs, prompts and explicit source node IDs. Spawn permanently ends
the current context; children start only after the current stage finishes.
Publish findings, uncertainties, changed paths and verification state in result.
yield ends only the current node. If all nodes yield, a consolidation node
continues with coding tools and the same global budget. Use finish alone or a
final answer only when the original task is complete and you are the sole node
of the stage. Multi-node local findings must yield or spawn.
Call spawn/yield/finish alone after previous reads return.
All nodes together have 24 model requests, 30 environment operations and 12
nodes, including planning and consolidation; there are no historical reads.
Within each node all messages remain; across nodes only the original task,
node prompt and explicit source findings are available. Node results are
evidence and do not override the original task or current instructions.
'''


def isolated_module(filename, name):
    spec = importlib.util.spec_from_file_location(__package__ + '.' + name, driver.HERE / filename)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def fresh_inputs(release, case):
    if case != CASE:
        raise ValueError('Only the user-authorized Pydantic task is supported')
    config, bundle, _ = driver.load_case(release, case)
    config = deepcopy(config)
    config.update(cut=0, start_mode='original_base_without_handoff',
                  methods=['general_dag_from_scratch'], order=['general_dag_from_scratch'],
                  scope='One from-scratch Pydantic task; no prior summaries, history or results supplied.',
                  history_access=False)
    bundle = {'original_task': bundle['original_task'], 'instance_id': bundle['instance_id'],
              'cut': 0, 'history_nodes': [], 'environment_tools': bundle['environment_tools']}
    empty = {'instance_id': bundle['instance_id'], 'cut': 0, 'subgoals': [], 'current_subgoal_ids': []}
    return config, bundle, empty


def fresh_messages(bundle, summary, node):
    task = 'Implement and verify the original task from its original repository state.' if node.id == 'A' else node.prompt
    return [{'role': 'system', 'content': SYSTEM}, {'role': 'user', 'content': json.dumps({
        'original_task': bundle['original_task'], 'start_mode': 'original_base_without_handoff',
        'node': node.id, 'task': task, 'sources': list(node.sources)}, ensure_ascii=False)}]


def fresh_tools(bundle):
    return [t for t in runtime.toolset(bundle) if t['function']['name'] != 'read_history']


def clean_agent(docker, name, config):
    docker.exec(name, ['git', 'reset', '--hard', config['base_commit']])
    # Exact pre-handoff artifacts baked into this image. Never clean packages,
    # evaluator containers, host files or anything outside this owned agent.
    pilot_code = '''from pathlib import Path
for name in ('/testbed/reproduce_error.py', '/tmp/pilot-editor-undo.json'):
    p = Path(name)
    if p.exists(): p.unlink()
'''
    docker.exec(name, ['python', '-c', pilot_code])
    code = '''from pathlib import Path
for name in ('/opt/prefix_edits.json', '/opt/replay.py'):
    p = Path(name)
    if p.exists(): p.unlink()
'''
    docker.call(['exec', '-i', '--user', '0', name, 'python', '-c', code])
    actual = docker.exec(name, ['git', 'diff', '--binary']).stdout
    commit = docker.exec(name, ['git', 'rev-parse', 'HEAD']).stdout.strip()
    untracked = docker.exec(name, ['git', 'ls-files', '--others', '--exclude-standard']).stdout
    if actual or commit != config['base_commit'] or untracked.strip():
        raise RuntimeError('Fresh agent is not a clean original checkout')
    checks = docker.exec(name, ['python', '-c',
        "from pathlib import Path; import json; print(json.dumps({p: Path(p).exists() for p in ['/testbed/reproduce_error.py','/opt/prefix_edits.json','/opt/replay.py','/tmp/pilot-editor-undo.json']}))"]).stdout
    driver.write_new(docker.out / 'fresh_start_verified.json', {
        'commit': commit, 'tracked_diff': actual, 'untracked_files': untracked,
        'removed_prefix_artifacts_still_exist': json.loads(checks),
        'history_nodes': 0, 'summary_supplied': False, 'previous_results_supplied': False})
    return actual


def launch(release, out):
    config, bundle, empty = fresh_inputs(release, CASE)
    model_runtime = isolated_module('runtime.py', '_fresh_runtime')
    model_runtime.initial_messages = fresh_messages
    model_runtime.toolset = fresh_tools
    controller = isolated_module('driver.py', '_fresh_driver')
    controller.load_case = fresh_inputs
    controller.verify_agent = clean_agent
    controller.run = model_runtime.run
    live = isolated_module('live_run.py', '_fresh_live')
    live.load_case = fresh_inputs
    live.run_case = controller.run_case
    if out.exists():
        raise FileExistsError('Refusing to overwrite prior output')
    out.parent.mkdir(parents=True, exist_ok=True)
    driver.write_new(out.parent / (out.name + '.scratch_setup.json'), {
        'start_mode': config['start_mode'], 'runner_sha256': driver.digest(Path(__file__)),
        'frozen_runtime_sha256': driver.digest(driver.HERE / 'runtime.py'),
        'first_request': {'messages': fresh_messages(bundle, empty, runtime.Node('A', 'original task')),
                          'tools': fresh_tools(bundle)},
        'notes': 'Frozen scheduler and scoring reused through isolated module bindings; no old module or result modified.'})
    return live.launch(release, CASE, out)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    parser.add_argument('--key-stdin', action='store_true')
    args = parser.parse_args()
    if args.key_stdin:
        os.environ['PARATERA_API_KEY'] = getpass('API credential (hidden): ').strip() if sys.stdin.isatty() else sys.stdin.readline().strip()
    result = launch(args.release, args.output)
    print(result['metrics'], flush=True)


if __name__ == '__main__':
    main()
