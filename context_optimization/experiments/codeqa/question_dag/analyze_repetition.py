"""Count executed, identical per-node environment calls from a frozen trace."""
from collections import defaultdict
import hashlib
import json
from pathlib import Path
import argparse


def analyze(folder):
    data = json.loads((folder / 'trajectory.json').read_text(encoding='utf-8'))
    trace = data['trace']
    observations = {(e['node'], e['output']['observation_id'].split(':', 2)[-1]): e['output']
                    for e in trace if e['event'] == 'observation' and e['tool'] in ('execute_bash', 'str_replace_editor', 'repl')}
    groups = defaultdict(list)
    per_node = defaultdict(int)
    for event in trace:
        if event['event'] != 'model_call' or event.get('node') == 'finalizer':
            continue
        for call in event['response'].get('tool_calls', []):
            if call['function']['name'] not in ('execute_bash', 'str_replace_editor', 'repl'):
                continue
            result = observations.get((event['node'], call['id']))
            if result is None:
                continue  # A rejected batch did not execute its environment calls.
            arguments = json.loads(call['function']['arguments'])
            signature = (event['node'], call['function']['name'], json.dumps(arguments, sort_keys=True, ensure_ascii=False))
            groups[signature].append(result)
            per_node[event['node']] += 1
    repeated = []
    for (node, tool, arguments), results in groups.items():
        if len(results) < 2:
            continue
        hashes = {hashlib.sha256(json.dumps(r['result'], sort_keys=True, ensure_ascii=False).encode()).hexdigest() for r in results}
        repeated.append(dict(node=node, tool=tool, arguments=json.loads(arguments), executions=len(results),
                             duplicate_executions=len(results) - 1, unique_result_hashes=len(hashes),
                             evidence_refs=[r['observation_id'] for r in results]))
    repeated.sort(key=lambda r: (-r['executions'], r['node']))
    return dict(definition='Same node, same environment tool, identical arguments; only executed actions counted. Cross-node overlap is excluded.',
                environment_calls_by_node=dict(per_node), repeated_groups=repeated,
                exact_duplicate_executions=sum(r['duplicate_executions'] for r in repeated),
                largest_same_call_count=max((r['executions'] for r in repeated), default=1 if groups else 0),
                turn_limited_nodes=[e['node'] for e in trace if e['event'] == 'turn_limit_reached' and e['node'] != 'finalizer'],
                node_answers={e['node']: e['answer'] for e in trace if e['event'] == 'question_answer' and e['question']},
                finalizer_state_edit_attempts=sum(c['function']['name'] == 'mend' for e in trace
                    if e['event'] == 'model_call' and e.get('node') == 'finalizer' for c in e['response'].get('tool_calls', [])),
                finalizer_state_edits=sum(e['event'] == 'mend' and e.get('node') == 'finalizer' for e in trace),
                worker_state_edits=sum(e['event'] == 'mend' and e.get('node') != 'finalizer' for e in trace))


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    folder = parser.parse_args().run
    value = analyze(folder)
    (folder / 'repetition_analysis.json').write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(value, ensure_ascii=False, indent=2))
