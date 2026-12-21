"""Executed single-context REPL loop; no summaries or delegation."""
from copy import deepcopy
import json
from pathlib import Path
from .tools import repl_tool
from context_optimization.general_dag_mend.response_utils import extract_numeric_choice

PROMPT_PATH = Path(__file__).with_name('worker_prompt.txt')

class BudgetExceeded(RuntimeError):
    pass


FINAL_FORMAT_CORRECTION = (
    'This is not a valid final answer. No tool actions were executed. '
    'Return exactly one number: 0, 1, 2, or 3, as original_task requests. '
    'Do not include explanations, nodes, or actions.'
)


def run(task, complete, execute, limit, history=None, *, context_metadata=None):
    tools = [repl_tool()]
    allowed = {'repl'}
    messages = [{'role': 'system', 'content': PROMPT_PATH.read_text(encoding='utf-8')},
                {'role': 'user', 'content': task}]
    if context_metadata is not None:
        metadata_text = (
            f"Your context is a {context_metadata['context_type']} with "
            f"{context_metadata['context_total_length']} total characters, and is broken up "
            f"into chunks of char lengths: {context_metadata['context_lengths']}."
        )
        messages.insert(1, {'role': 'user', 'content': metadata_text})
    if history is not None:
        history.extend(messages)
        messages = history
    for _ in range(limit):
        reply = complete(deepcopy(messages), deepcopy(tools))
        truncated = reply.pop('_truncated', False)
        messages.append({'role': 'assistant', **deepcopy(reply)})
        calls = reply.get('tool_calls') or []
        if not calls and truncated:
            continue
        if not calls:
            if ('answer with exactly one number choice using only the choices provided' in task
                    and extract_numeric_choice(reply.get('content')) is None):
                messages.append({'role': 'user', 'content': FINAL_FORMAT_CORRECTION})
                tools = []
                continue
            return reply.get('content'), messages
        batch = []
        for call in calls:
            name = call['function']['name']
            try:
                args = json.loads(call['function']['arguments'])
                if name not in allowed or not isinstance(args, dict) or not tools:
                    raise ValueError('Invalid tool call; no action executed')
            except (ValueError, TypeError) as exc:
                messages.append({'role': 'tool', 'tool_call_id': call['id'],
                                 'content': json.dumps({'error': str(exc), 'executed': False})})
                continue
            batch.append((call, name, args))
        for call, name, args in batch:
            observation = execute.for_node('A', name, args)
            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(observation, ensure_ascii=False)})
    raise BudgetExceeded('Single-loop turn budget exhausted')
