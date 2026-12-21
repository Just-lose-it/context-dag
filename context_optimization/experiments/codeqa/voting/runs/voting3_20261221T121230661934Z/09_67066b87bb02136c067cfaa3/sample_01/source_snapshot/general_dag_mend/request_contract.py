"""Worker content/actions transport; the runtime supplies the incoming question."""
from copy import deepcopy
import json


def is_work_turn(tools):
    return any(t['function']['name'] == 'yield' for t in tools)


def work_schema(tools):
    alternatives = []
    for tool in tools:
        function = tool['function']
        alternatives.append({'type': 'object', 'properties': {
            'tool': {'type': 'string', 'enum': [function['name']]},
            'arguments': deepcopy(function['parameters'])},
            'required': ['tool', 'arguments'], 'additionalProperties': False})
    return {'type': 'object', 'properties': {
        'content': {'type': 'string'},
        'actions': {'type': 'array', 'minItems': 1, 'items': {'anyOf': alternatives}}},
        'required': ['content', 'actions'], 'additionalProperties': False}


def tool_call_options(tools):
    if is_work_turn(tools):
        return {'response_format': {'type': 'json_schema', 'json_schema': {
            'name': 'node_step', 'strict': True, 'schema': work_schema(tools)}}}
    return {'tools': deepcopy(tools), 'tool_choice': 'auto'} if tools else {}


def decode_reply(choice, tools, call_id):
    """Preserve raw provider output; valid mixed controls reach runtime rejection."""
    reply = deepcopy(choice['message'])
    if not is_work_turn(tools):
        if choice.get('finish_reason') == 'length':
            reply['_truncated'] = True
        return reply
    import jsonschema
    if choice.get('finish_reason') != 'stop' or reply.get('tool_calls') or reply.get('refusal'):
        raise ValueError('Worker structured response did not complete')
    value = json.loads(reply.get('content') or '')
    jsonschema.validate(value, work_schema(tools))
    return {'content': value['content'], 'tool_calls': [
        {'id': call_id + '_' + str(index), 'type': 'function',
         'function': {'name': action['tool'], 'arguments': json.dumps(action['arguments'], ensure_ascii=False)}}
        for index, action in enumerate(value['actions'])]}
