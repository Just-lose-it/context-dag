"""Structured transport for mandatory subgoal declarations."""
from copy import deepcopy
import json


def is_subgoal_declaration(available_tools):
    return (len(available_tools) == 1
            and available_tools[0].get('type') == 'function'
            and available_tools[0]['function']['name'] == 'set_subgoal')


def is_work_turn(tools):
    names = {t['function']['name'] for t in tools}
    return 'yield' in names and 'set_subgoal' not in names

def work_schema(tools):
    alternatives = []
    for t in tools:
        f = t['function']
        alternatives.append({'type':'object','properties':{'tool':{'type':'string','enum':[f['name']]},'arguments':deepcopy(f['parameters'])},'required':['tool','arguments'],'additionalProperties':False})
    return {'type':'object','properties':{'content':{'type':'string'},'actions':{'type':'array','minItems':1,'items':{'anyOf':alternatives}},'check_subgoal':{'type':'object','properties':{'complete':{'type':'boolean'},'reason':{'type':'string','minLength':1}},'required':['complete','reason'],'additionalProperties':False}},'required':['content','actions','check_subgoal'],'additionalProperties':False}

def is_orientation_turn(tools):
    return len(tools) > 1 and any(t['function']['name'] == 'set_subgoal' for t in tools)


def orientation_schema(tools):
    schema = work_schema(tools)
    del schema['properties']['check_subgoal']
    schema['required'].remove('check_subgoal')
    schema['properties']['actions']['maxItems'] = 1
    return schema


def tool_call_options(available_tools):
    """Use the schema directly when the runtime has already selected the action.

    No tool selection remains on mandatory declaration turns. Request the three
    arguments as a structured message instead of routing them through DSML tool
    serialization. All other turns retain normal tool calling.
    """
    if is_orientation_turn(available_tools):
        return {'response_format': {'type':'json_schema','json_schema':{'name':'node_orientation','strict':True,'schema':orientation_schema(available_tools)}}}
    if is_work_turn(available_tools):
        return {'response_format': {'type':'json_schema','json_schema':{'name':'node_step','strict':True,'schema':work_schema(available_tools)}}}
    if not available_tools:
        return {}
    if is_subgoal_declaration(available_tools):
        return {'response_format': {'type': 'json_schema', 'json_schema': {
            'name': 'subgoal_declaration', 'strict': True,
            'schema': deepcopy(available_tools[0]['function']['parameters'])}}}
    return {'tools': deepcopy(available_tools), 'tool_choice': 'auto'}


def decode_reply(choice, available_tools, call_id):
    """Translate a validated declaration into the runtime's existing action.

    The provider response remains archived unchanged. Do not repair malformed
    JSON, extract embedded tags, fill missing values, or retry failed contracts.
    """
    reply = deepcopy(choice['message'])
    if is_orientation_turn(available_tools):
        import jsonschema
        if choice.get('finish_reason') != 'stop' or reply.get('tool_calls') or reply.get('refusal'):
            raise ValueError('Initialization structured response did not complete')
        value = json.loads(reply.get('content') or '')
        jsonschema.validate(value, orientation_schema(available_tools))
        action = value['actions'][0]
        return {'content': value['content'], 'tool_calls': [{'id': call_id, 'type': 'function',
                'function': {'name': action['tool'], 'arguments': json.dumps(action['arguments'], ensure_ascii=False)}}]}
    if is_work_turn(available_tools):
        import jsonschema
        if choice.get('finish_reason') != 'stop' or reply.get('tool_calls') or reply.get('refusal'):
            raise ValueError('Worker structured response did not complete')
        value = json.loads(reply.get('content') or '')
        jsonschema.validate(value, work_schema(available_tools))
        if list(value)[-1] != 'check_subgoal': raise ValueError('check_subgoal must be last')
        names = [a['tool'] for a in value['actions']]
        if len(names)>1 and any(n in ('spawn','yield','mend') for n in names): raise ValueError('Control action must be alone')
        return {'content': json.dumps({'content':value['content'],'check_subgoal':value['check_subgoal']},ensure_ascii=False),
                '_check_subgoal':value['check_subgoal'],
                'tool_calls':[{'id':call_id+'_'+str(i),'type':'function','function':{'name':a['tool'],'arguments':json.dumps(a['arguments'],ensure_ascii=False)}} for i,a in enumerate(value['actions'])]}

    if not is_subgoal_declaration(available_tools):
        if choice.get('finish_reason') == 'length':
            reply['_truncated'] = True
        return reply
    if choice.get('finish_reason') != 'stop' or reply.get('tool_calls') or reply.get('refusal'):
        raise ValueError('Subgoal declaration did not complete as structured JSON')
    try:
        arguments = json.loads(reply.get('content') or '')
    except (TypeError, ValueError) as exc:
        raise ValueError('Subgoal declaration is not valid JSON') from exc
    required = {'subgoal', 'reason', 'completion_condition'}
    if (not isinstance(arguments, dict) or set(arguments) != required
            or not all(isinstance(v, str) and v.strip() for v in arguments.values())):
        raise ValueError('Subgoal declaration violates the three-field contract')
    return {'content': None, 'tool_calls': [{'id': call_id, 'type': 'function',
        'function': {'name': 'set_subgoal', 'arguments': json.dumps(arguments, ensure_ascii=False)}}]}
