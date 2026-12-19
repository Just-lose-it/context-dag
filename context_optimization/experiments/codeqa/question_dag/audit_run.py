"""Audit actual question/answer handoffs without altering frozen run evidence."""
import argparse
import json
from pathlib import Path


def audit(folder):
    result = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
    trace = json.loads((folder / 'trajectory.json').read_text(encoding='utf-8'))['trace']
    handoffs = {e['node']: e for e in trace if e['event'] == 'handoff'}
    answers = {e['node']: e for e in trace if e['event'] == 'question_answer'}
    rejections = [e for e in trace if e['event'] == 'protocol_rejection']
    mixed = [(index, e) for index, e in enumerate(trace) if e['event'] == 'protocol_rejection' and e.get('reason') == 'mixed_control_actions']
    recovered = sum(any(later['node'] == event['node'] and later['event'] in ('spawn', 'yield')
                        for later in trace[index + 1:] if 'node' in later) for index, event in mixed)
    archives = {e['node']: e['memory'] for e in trace if e['event'] == 'archive'}
    children = [child for e in trace if e['event'] == 'spawn' for child in e['arguments']['nodes']]
    rows = []
    for child in children:
        node = child['id']
        incoming = handoffs.get(node, {}).get('question')
        answer = answers.get(node, {})
        memory = archives.get(node, {})
        rows.append(dict(node=node, question=child['question'], received_question=incoming,
                         answer=answer.get('answer'), question_matches=incoming == child['question'] == answer.get('question'),
                         answer_archived=bool(answer.get('answer')) and memory.get('answer') == answer.get('answer'),
                         question_answered=memory.get('question_answered')))
    providers = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((folder / 'provider').glob('call_[0-9][0-9][0-9].json'))]
    def peak_overlap(intervals):
        if not intervals:
            return None
        active = peak = 0
        for _, change in sorted([(start, 1) for start, _ in intervals] + [(end, -1) for _, end in intervals]):
            active += change
            peak = max(peak, active)
        return peak
    starts = {e['node']: e['time'] for e in trace if e['event'] == 'worker_start'}
    ends = {e['node']: e['time'] for e in trace if e['event'] == 'worker_end'}
    worker_intervals = [(start, ends[node]) for node, start in starts.items() if node in ends]
    request_intervals = [(p['request_started'], p['request_ended']) for p in providers if 'request_started' in p and 'request_ended' in p]
    finalizer_contexts = [json.loads(m['content']) for p in providers
                         if p['request']['messages'][0]['content'] == json.loads((folder / 'prompts.json').read_text(encoding='utf-8'))['finalizer']
                         for m in p['request']['messages'] if m['role'] == 'user' and m.get('content', '').startswith('{')]
    visible = {h['node_id']: h for c in finalizer_contexts for h in c.get('history', [])}
    for row in rows:
        row['answer_visible_to_finalizer'] = bool(row['answer']) and visible.get(row['node'], {}).get('answer') == row['answer']
    worker_requests = [p['request'] for p in providers if p['request'].get('response_format', {}).get('json_schema', {}).get('name') == 'node_step']
    worker_actions = [call for e in trace if e['event'] == 'model_call' and e.get('node') != 'finalizer'
                      for call in e.get('response', {}).get('tool_calls', [])]
    summaries = [memory['summarized_observation'] for memory in archives.values()]
    return dict(run=str(folder.resolve()), status=result['status'], error=result['error'], predicted=result['predicted'], expected=result['expected'], correct=result['correct'],
                nodes=list(handoffs), spawn_calls=result['spawn_calls'], handoffs=rows,
                peak_concurrent_workers=peak_overlap(worker_intervals),
                peak_concurrent_provider_requests=peak_overlap(request_intervals),
                mixed_control_rejections=len(mixed), recovered_mixed_control_rejections=recovered,
                protocol_rejections=rejections,
                incoming_questions_retained=bool(rows) and all(handoffs.get(r['node'], {}).get('question') == r['question'] for r in rows),
                compact_node_memories=bool(archives) and all(set(memory) == {'node_id', 'stage', 'question', 'answer', 'question_answered', 'summarized_observation', 'trajectory_ref'} for memory in archives.values()),
                no_subgoal_declaration_calls=all(c['function']['name'] != 'set_subgoal' for c in worker_actions),
                no_per_turn_progress_fields=bool(worker_requests) and all('check_subgoal' not in p['response_format']['json_schema']['schema']['properties'] for p in worker_requests),
                summary_only_observations=bool(summaries) and all(set(s) == {'observations'} for s in summaries),
                four_field_findings=all(set(o) == {'item_id', 'observation', 'state', 'evidence_refs'} for s in summaries for o in s['observations']),
                summary_observation_count=sum(len(s['observations']) for s in summaries),
                summary_evidence_ref_count=sum(len(o['evidence_refs']) for s in summaries for o in s['observations']),
                archived_trajectory_messages=sum(len(e['trajectory']) for e in trace if e['event'] == 'archive'),
                split_and_answer_confirmed=bool(rows) and all(r['question_matches'] and r['answer_archived'] and r['question_answered'] and r['answer_visible_to_finalizer'] for r in rows),
                thinking_disabled=bool(providers) and all(p['request'].get('thinking') == {'type': 'disabled'} for p in providers),
                reported_reasoning_tokens=sum((p['response'].get('usage', {}).get('completion_tokens_details') or {}).get('reasoning_tokens', 0) for p in providers),
                models=sorted({p['response'].get('model', '') for p in providers}), model_calls=result['model_calls'], usage=result['usage'], elapsed_seconds=result['elapsed_seconds'],
                tool_errors=[e for e in trace if e['event'] in ('tool_error', 'summary_error')])


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('run', type=Path)
    args = parser.parse_args()
    value = audit(args.run)
    (args.run / 'handoff_audit.json').write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(value, ensure_ascii=False, indent=2))
