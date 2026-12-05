"""Local accounting of actual two-run provider usage; no estimated tokenization."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import json
from .driver import ROOT, read, write_new


def analyze(name):
    out = EXPERIMENTS_ROOT / 'swe_gym' / name
    records = [read(p) for p in sorted((out / 'provider').glob('call_[0-9][0-9][0-9].json'))]
    rows, observations = [], []
    count = len(records)
    for i, record in enumerate(records):
        usage = record['response']['usage']
        reply = record['response']['choices'][0]['message']
        calls = reply.get('tool_calls') or []
        actions = []
        for call in calls:
            arguments = json.loads(call['function']['arguments'])
            actions.append({'tool': call['function']['name'], 'arguments': arguments})
        rows.append({'call': i + 1, 'input': usage['prompt_tokens'],
                     'output': usage['completion_tokens'], 'actions': actions,
                     'reply_text': reply.get('content')})
        if i + 1 < count:
            current = record['request']['messages']
            following = records[i + 1]['request']['messages']
            added = following[len(current):]
            for message in added:
                if message['role'] != 'tool':
                    continue
                call = next((c for c in calls if c['id'] == message.get('tool_call_id')), None)
                content = message['content']
                observations.append({'after_call': i + 1,
                                     'tool': call['function']['name'] if call else None,
                                     'arguments': json.loads(call['function']['arguments']) if call else None,
                                     'characters': len(content), 'later_requests_containing_it': count-i-1,
                                     'repeated_character_volume': len(content)*(count-i-1)})
    first = rows[0]['input']
    total_input = sum(row['input'] for row in rows)
    cached = sum(r['response']['usage'].get('prompt_tokens_details', {}).get('cached_tokens', 0) for r in records)
    context = json.loads(records[0]['request']['messages'][1]['content'])
    return {'run': name, 'calls': count, 'first_request_input_tokens': first,
            'final_request_input_tokens': rows[-1]['input'],
            'total_input_tokens': total_input, 'total_output_tokens': sum(r['output'] for r in rows),
            'cached_input_tokens': cached, 'reported_uncached_input_tokens': total_input-cached,
            'fixed_first_prompt_repeated_component': count*first,
            'growing_conversation_component': total_input-count*first,
            'initial_user_context_characters': len(records[0]['request']['messages'][1]['content']),
            'handoff_summary_characters': len(json.dumps(context['handoff'], ensure_ascii=False)) if 'handoff' in context else 0,
            'new_tool_result_characters': sum(o['characters'] for o in observations),
            'tool_result_repeated_character_volume': sum(o['repeated_character_volume'] for o in observations),
            'top_repeated_tool_results': sorted(observations, key=lambda o: o['repeated_character_volume'], reverse=True)[:6],
            'rows': rows,
            'caveat': 'Character counts locate repeated content; they are not token counts. Fixed/growing split is arithmetic on provider usage, with normal chat serialization overhead.'}


def main():
    results = [analyze(n) for n in ('pydantic-8511-general-dag-v1-01', 'pydantic-8511-general-dag-scratch-02')]
    write_new(EXPERIMENTS_ROOT / 'swe_gym/_validation/pydantic-two-runs-token-breakdown.json', {'runs': results})
    for r in results:
        print(json.dumps({k: v for k, v in r.items() if k not in ('rows',)}, ensure_ascii=False, indent=2))
        for row in r['rows']:
            print(json.dumps({'call': row['call'], 'input': row['input'], 'output': row['output'],
                              'actions': [{'tool': a['tool'], 'operation': str(a['arguments'].get('command', ''))[:180]} for a in row['actions']]}, ensure_ascii=False))


if __name__ == '__main__':
    main()
