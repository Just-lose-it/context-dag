"""Scripted Conan DAG on real tools; no model and no source modifications."""
import argparse
import json
from pathlib import Path

from .driver import CASES, load_case, read, run_case, write_new
from .verify_offline import legacy_snapshot


def invocation(name, **args):
    return {'role': 'assistant', 'tool_calls': [{'id': name, 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args)}}]}


def verify(release, out):
    case = CASES[-1]
    config, _, _ = load_case(release, case)
    before, before_hash = legacy_snapshot()
    sequence = iter([
        invocation('read_history', subgoal_ids=['S01']),
        invocation('execute_bash', command='pwd'),
        invocation('str_replace_editor', command='view', path='/workspace'),
        invocation('spawn', result='Scripted wiring check only. No code edited.', nodes=[
            {'id': 'B', 'prompt': 'Read the existing source without editing.', 'sources': ['A']},
            {'id': 'C', 'prompt': 'Publish a local wiring observation.', 'sources': ['A']}]),
        invocation('str_replace_editor', command='view', path='/testbed/conans/model/conan_file.py'),
        invocation('spawn', result='Scripted source view completed. No fix attempted.', nodes=[
            {'id': 'D', 'prompt': 'Confirm source results arrived. No repair attempted.', 'sources': ['A', 'B', 'C']}]),
        invocation('yield', result='Scripted sibling result.'),
        invocation('read_dag', verbose=True), invocation('finish'),
    ])
    metrics = run_case(release, case, out, complete=lambda messages, tools: next(sequence))
    result = read(out / 'continuation.json')
    observations = [read(p) for p in sorted(out.glob('observation_*.json'))]
    original = (out / 'initial_tracked.patch').read_text(encoding='utf-8')
    candidate = (out / 'candidate.patch').read_text(encoding='utf-8')
    baseline = read(out / 'baseline_score.json')
    d = next(e for e in result['trace'] if e['event'] == 'handoff' and e['node'] == 'D')
    after, after_hash = legacy_snapshot()
    checks = {
        'shell_tool_worked': observations[0]['result']['exit_code'] == 0 and observations[0]['result']['stdout'].strip() == '/testbed',
        'virtual_workspace_mapping_worked': observations[1]['result'] == {'observation': config['virtual_root']},
        'real_editor_view_worked': 'error' not in observations[2]['result'] and 'ConanFile' in json.dumps(observations[2]['result']),
        'history_read_worked': result['history_calls'] == 1,
        'diamond_sources_arrived': set(d['source_results']) == {'A', 'B', 'C'} and all(d['source_results'].values()),
        'global_counts_correct': result['model_calls'] == 9 and result['environment_calls'] == 3,
        'checkpoint_product_patch_preserved': original == candidate,
        'unchanged_candidate_keeps_expected_failure': metrics['score']['failures'] == baseline['failures'] == config['expected_failures'] and not metrics['score']['task_completed'],
        'legacy_files_unchanged': before == after,
    }
    report = {'kind': 'scripted_dag_real_tools_not_model_repair_results', 'model_api_calls': 0,
              'scripted_responses': 9, 'checks': checks, 'success': all(checks.values()),
              'legacy_before_sha256': before_hash, 'legacy_after_sha256': after_hash}
    write_new(out / 'wiring_report.json', report)
    return report


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if not verify(args.release, args.output)['success']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
