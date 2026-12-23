"""Render original ReAct trajectories as actual function calls; no selection logic."""
from copy import deepcopy
import json
import re

INSTRUCTION = (
    'WebShop is an interactive shopping task: search for products, inspect details, select options, and purchase a product according to the user\'s requirements. '
    'The more fully the purchased product satisfies the user\'s requirements, the higher the score. '
    'Use the product detail page as the definitive source of product information. '
    'Use exactly one tool call per reply. '
    'Use act(command) for one environment command, or think(thought) for reasoning '
    'without changing the environment. Put reasoning in think, not in act.command. '
    'Do not output a plan or ordinary text instead of a tool call. '
    'Only a completed purchase with environment reward 1 determines success. Here is the shared example.'
)

TOOLS = [
    {'type': 'function', 'function': {'name': name, 'description': description,
     'parameters': {'type': 'object', 'properties': {argument: {'type': 'string'}},
                    'required': [argument], 'additionalProperties': False}}}
    for name, argument, description in [
        ('act', 'command', 'Execute one command in the real WebShop environment. Only call search[...] on the initial search page; otherwise call click[Back to Search] first. click[product_id] can only open a product whose link is visible on the current search-results page. Repeating the same search does not provide new information. Search-results pagination actions click[Next >] and click[< Prev] are unavailable.'),
        ('think', 'thought', 'Reason about the observed history; does not advance the environment.')]
]


def action_call(action, index):
    thought = action.startswith('think:')
    return {'id': f'turn_{index}', 'type': 'function', 'function': {
        'name': 'think' if thought else 'act',
        'arguments': json.dumps({'thought': action[6:].strip()} if thought else {'command': action})}}


def tool_messages(prompt):
    if not isinstance(prompt, str):
        return deepcopy(prompt)
    sections = re.split(r'\n\[(?:Example [12]|Current task)\]\n', prompt)
    messages = [{'role': 'system', 'content': sections[0]}]
    if len(sections) == 1:
        return [{'role': 'user', 'content': prompt}]
    index = 0
    for section in sections[1:]:
        # The final > is an old internal next-turn marker, never model content.
        section = re.sub(r'\n>\s*$', '', section)
        parts = re.split(r'\n> ?', section)
        messages.append({'role': 'user', 'content': parts[0].rstrip()})
        for part in parts[1:]:
            action, separator, observation = part.partition('\n')
            if action.startswith('think:') and '\nOK.' in part:
                # Internal thought turns end in OK.; preceding newlines belong
                # to the thought, rather than to an environment observation.
                action, _, tail = part.rpartition('\nOK.')
                observation = 'OK.' + tail
            # A few upstream turns omit feedback; preserve the empty feedback.
            call = action_call(action.strip(), index)
            index += 1
            messages.append({'role': 'assistant', 'content': None, 'tool_calls': [call]})
            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': observation.rstrip()})
    return messages


def tool_payload(payload):
    payload.update(tools=deepcopy(TOOLS), tool_choice='required', parallel_tool_calls=False)
    payload.pop('stop', None)
    return payload


def decode_tool_response(value):
    choice = value['choices'][0]
    message = choice['message']
    calls = message.get('tool_calls') or []
    if choice.get('finish_reason') not in ('stop', 'tool_calls') or len(calls) != 1:
        raise ValueError('Exactly one complete action/think tool call required')
    call = calls[0]
    if call.get('type') != 'function':
        raise ValueError('Function tool call required')
    function = call['function']
    name = function['name']
    key = {'act': 'command', 'think': 'thought'}.get(name)
    if key is None:
        raise ValueError('Unknown action tool')
    args = json.loads(function['arguments'])
    if not isinstance(args, dict) or set(args) != {key}:
        raise ValueError('Invalid action tool arguments')
    text = args[key]
    if not isinstance(text, str) or not text.strip():
        raise ValueError('One nonempty command/thought required')
    if name == 'act' and ('\n' in text or '\r' in text):
        raise ValueError('One single-line environment command required')
    text = text.strip()
    if name == 'act' and text.startswith('think:'):
        raise ValueError('Use think for reasoning')
    # Preserve the existing selector's exact command voting and thought lookahead.
    return 'think: ' + text if name == 'think' else text
