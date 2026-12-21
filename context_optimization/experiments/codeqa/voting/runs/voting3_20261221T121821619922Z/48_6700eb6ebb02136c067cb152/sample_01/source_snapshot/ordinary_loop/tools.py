def function_tool(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required,
                           "additionalProperties": False}}}


def repl_tool():
    return function_tool('repl',
        'Execute Python in this node persistent RLM REPL. The full source is the str variable context. '
        'Use print to inspect slices, regex matches or computed results. Variables persist within this node; '
        'other nodes have separate namespaces. Model-call helpers are not available.',
        {'code': {'type': 'string'}}, ['code'])
