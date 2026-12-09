"""Classic single-context tool loop: no summaries, delegation or compaction."""
from copy import deepcopy
import json
from pathlib import Path

from context_optimization.ordinary_loop.runtime import PROMPT_PATH


def run(task, complete, execute, tools, *, system_prompt=None, max_turns=64):
    messages = [{'role': 'system', 'content': system_prompt or PROMPT_PATH.read_text(encoding='utf-8')},
                {'role': 'user', 'content': task}]
    allowed = {t['function']['name'] for t in tools}
    trace = []
    for _ in range(max_turns):
        reply = complete(deepcopy(messages), deepcopy(tools))
        truncated = reply.pop('_truncated', False)
        messages.append({'role': 'assistant', **deepcopy(reply)})
        trace.append({'event': 'model_call', 'response': deepcopy(reply)})
        calls = reply.get('tool_calls') or []
        if not calls and truncated:
            trace.append({'event': 'truncated_response_continued', 'additional_prompt': False})
            continue
        if not calls:
            answer = reply.get('content')
            if not isinstance(answer, str) or not answer.strip():
                raise ValueError('Empty final answer')
            return {'answer': answer, 'messages': messages, 'trace': trace}
        batch = []
        for call in calls:
            name = call['function']['name']
            try:
                args = json.loads(call['function']['arguments'])
                if name not in allowed or not isinstance(args, dict):
                    raise ValueError('Invalid tool call; no action executed')
            except (ValueError, TypeError) as exc:
                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps({'error': str(exc), 'executed': False})})
                trace.append({'event': 'invalid_tool_call', 'executed': False})
                continue
            batch.append((call, name, args))
        for call, name, args in batch:
            observation = execute(name, args)
            messages.append({'role': 'tool', 'tool_call_id': call['id'],
                             'content': json.dumps(observation, ensure_ascii=False)})
            trace.append({'event': 'observation', 'tool': name, 'arguments': args,
                          'observation': deepcopy(observation)})
    return {'answer': None, 'status': 'turn_budget_exhausted', 'messages': messages, 'trace': trace}
