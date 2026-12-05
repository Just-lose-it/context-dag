"""Normalize environment tool schemas from SWE-Gym records."""
from copy import deepcopy
import json


def environment_tools(raw):
    """Remove null schema padding introduced by tabular dataset serialization."""
    if isinstance(raw,str):raw=json.loads(raw)
    def clean(value):
        if isinstance(value,dict):return {k:clean(v) for k,v in value.items() if v is not None}
        if isinstance(value,list):return [clean(v) for v in value]
        return value
    tools=clean(deepcopy(raw))
    tools=[t for t in tools if t['function']['name'] in ('execute_bash','str_replace_editor','finish')]
    for tool in tools:
        if tool['function']['name']=='finish':
            tool['function']['parameters']={'type':'object','properties':{},'additionalProperties':False}
    return tools
