"""Subgoal memory DAG: current trajectory, archived summaries and explicit retrieval.

HiAgent-inspired memory organization; DAG scheduling is an experimental extension.
The runtime automatically requests a summary when a node ends. Summary requests
use the same recorded callback and global model budget as worker requests.
"""
from .response_utils import extract_final_json
from copy import deepcopy
import json
from .legacy_runtime import function_tool

from .findings import Findings

ROOT_TASK = 'Locate the source ranges needed for original_task and delegate their reading to focused nodes. This initial phase organizes the investigation; do not decide the answer here.'
TOOL_NOTE = 'Use execute_bash to run repository commands and str_replace_editor to view or edit repository files.'


def node_id_for_index(index):
    """Zero-based, deterministic labels: A..Z, AA..AZ, BA..."""
    if type(index) is not int or index < 0:
        raise ValueError('Node index must be a non-negative integer')
    label = ''
    number = index + 1
    while number:
        number, remainder = divmod(number - 1, 26)
        label = chr(65 + remainder) + label
    return label


def trajectory_with_node_refs(trajectory):
    """Produce a read view without recursively embedding previous node histories.

    Raw archives are never mutated. Only tool messages belonging to actual
    read_dag calls are rewritten; environment observations and ordinary text
    remain byte-for-byte unchanged. Summaries, metadata, observation IDs and
    errors returned by the historical call are retained.
    """
    view = deepcopy(trajectory)
    call_names = {}
    for message in view:
        if message.get('role') == 'assistant':
            for call in message.get('tool_calls') or []:
                call_names[call['id']] = call.get('function', {}).get('name')
        if message.get('role') != 'tool' or call_names.get(message.get('tool_call_id')) != 'read_dag':
            continue
        try:
            payload = json.loads(message.get('content') or '')
        except (TypeError, ValueError):
            continue
        if not isinstance(payload, dict):
            continue
        result = payload.get('result', payload)
        if not isinstance(result, dict) or not isinstance(result.get('trajectories'), dict):
            continue
        nested = result.pop('trajectories')
        result['trajectory_refs'] = list(nested)
        message['content'] = json.dumps(payload)
    return view


from ..prompts import WORKER_PROMPT, SUMMARY_PROMPT, FINALIZER_PROMPT, WORKER_INIT_PROMPT, FINALIZER_INIT_PROMPT

def build(env_tools, execute):
    from types import SimpleNamespace
    module = SimpleNamespace(WORKER_PROMPT=WORKER_PROMPT, ROOT_TASK=ROOT_TASK,
                             FINALIZER_PROMPT=FINALIZER_PROMPT, effective_workers=1)
    string = {'type': 'string'}
    strings = {'type': 'array', 'items': string}
    tools = [
        function_tool('read_dag', 'Read summaries, selected node trajectories, or finding evidence chains. node_ids and item_ids are exclusive.',
                      {'node_ids': strings, 'item_ids': strings}, []),
        function_tool('mend', 'Update a finding state with evidence; optionally link an existing replacement. Call alone.',
                      {'item_id': string, 'state': {'type': 'string', 'enum': ['supported', 'uncertain', 'withdrawn']},
                       'reason': string, 'evidence_refs': strings, 'replacement_id': string},
                      ['item_id', 'state', 'reason', 'evidence_refs']),
        function_tool('set_subgoal', 'Select exactly one subgoal for this node.',
                      {k: string for k in ('subgoal', 'reason', 'completion_condition')}, ['subgoal', 'reason', 'completion_condition']),
        function_tool('spawn', 'End this node and create next-stage nodes. Runtime assigns unique IDs in request order; provide only assigned_scope and sources.',
                      {'nodes': {'type': 'array', 'minItems': 1, 'items': {'type': 'object',
                       'properties': {'assigned_scope': string, 'sources': strings},
                       'required': ['assigned_scope', 'sources'], 'additionalProperties': False}}}, ['nodes']),
        function_tool('yield', 'End this node permanently.', {}, []),
    ] + env_tools
    module.TOOLS = tools
    no_argument_tools = {
        t['function']['name'] for t in tools
        if t['function']['parameters'].get('type') == 'object'
        and t['function']['parameters'].get('properties') == {}
        and not t['function']['parameters'].get('required')
        and t['function']['parameters'].get('additionalProperties') is False
    }
    def parse_arguments(call):
        raw = call['function']['arguments']
        if call['function']['name'] in no_argument_tools and isinstance(raw, str) and not raw.strip():
            return {}
        return json.loads(raw)

    def run(task, complete, *, trace=None, context_metadata=None, max_nodes=12, max_turns=32, max_workers=4, evidence=None, max_model_calls=64, worker_turn_limit=30):
        if evidence:
            raise ValueError('This coding adapter does not expose supplied evidence; use recorded trajectories.')
        trace = [] if trace is None else trace
        nodes = {'A': {'id': 'A', 'assigned_scope': '', 'sources': [], 'stage': 0, 'status': 'pending'}}
        archives = {}
        findings = Findings()
        frontier = ['A']
        finalizer_handoffs = []
        finalizer_turns = 0
        finalizer_round = 0
        metadata_text = ''
        if context_metadata is not None:
            metadata_text = (
                f"Your context is a {context_metadata['context_type']} with "
                f"{context_metadata['context_total_length']} total characters, and is broken up "
                f"into chunks of char lengths: {context_metadata['context_lengths']}."
            )
        worker_initialization = (WORKER_INIT_PROMPT.replace('{context_metadata}', metadata_text)
                                 .replace('{max_nodes}', str(max_nodes))
                                 .replace('{initial_child_budget}', str(max_nodes - 1)))
        finalizer_messages = None
        env_names = {t['function']['name'] for t in env_tools}
        def event(**data): trace.append(deepcopy(data))
        if type(max_model_calls) is not int or max_model_calls <= 0:
            raise ValueError('max_model_calls must be a positive integer')
        model_calls = 0
        def model_call(messages, available):
            nonlocal model_calls
            if model_calls >= max_model_calls:
                event(event='model_budget_exhausted', model_calls=model_calls, limit=max_model_calls)
                raise RuntimeError('model_budget_exhausted')
            model_calls += 1
            return complete(messages, available)
        def closing_reply(messages, node_id):
            closing_messages = deepcopy(messages) + [{'role': 'user', 'content': 'Conclude within your assigned role and scope, retaining unsupported conclusions as unresolved.'}]
            reply = model_call(closing_messages, [])
            truncated = bool(reply.pop('_truncated', False))
            event(event='model_call', node=node_id, messages=closing_messages, tools=[], response=reply, fallback=True)
            if truncated:
                event(event='truncated_response', node=node_id, fallback=True)
            if not isinstance(reply.get('content'), str) or not reply['content'].strip():
                raise RuntimeError(f'{node_id} exceeded its ReAct turn limit without a text fallback.')
            return reply
        def archive_current_node(node_id, node, subgoal, messages, observation_ids):
            summary_context = {'purpose': 'subgoal_summary', 'node': node_id,
                               'original_task': task, 'subgoal': subgoal,
                               'trajectory': deepcopy(messages[3:]),
                               'available_observation_ids': sorted(findings.visible_evidence.get(node_id, set())),
                               'available_findings': [deepcopy(findings.items[i]) for i in findings.seen.get(node_id, {})],
                               'finding_updates': findings.receipts(node_id)}
            summary_messages = [{'role': 'system', 'content': SUMMARY_PROMPT},
                                {'role': 'user', 'content': json.dumps(summary_context)}]
            while True:
                event(event='summary_request', node=node_id)
                summary_reply = model_call(summary_messages, [])
                if summary_reply.pop('_truncated', False):
                    event(event='truncated_response', node=node_id, purpose='subgoal_summary')
                try:
                    if summary_reply.get('tool_calls'):
                        raise ValueError('Summarizer cannot call tools')
                    summary = json.loads(summary_reply.get('content') or '')
                    summary = findings.archive(node_id, summary)
                except (TypeError, ValueError) as exc:
                    event(event='summary_error', node=node_id, error=str(exc))
                    summary_messages.append({'role': 'assistant', 'content': summary_reply.get('content') or ''})
                    summary_messages.append({'role': 'user', 'content': json.dumps({'error': 'invalid_summary', 'message': str(exc)})})
                    continue
                break
            event(event='summary', node=node_id, summary=summary)
            memory = {'node_id': node_id, 'stage': node['stage'], 'subgoal': subgoal,
                      'summarized_observation': summary, 'trajectory_ref': node_id}
            archives[node_id] = {'memory': memory, 'trajectory': deepcopy(messages[3:])}
            event(event='archive', node=node_id, **archives[node_id])
        def history(actor=None, selected=None):
            ids = list(archives) if selected is None else list(selected)
            rows = []
            for key in ids:
                memory = deepcopy(archives[key]['memory'])
                memory['summarized_observation'] = findings.current_summary(memory['summarized_observation'])
                rows.append(memory)
            if actor is not None:
                findings.expose(actor, [r for m in rows for r in m['summarized_observation']['observations']])
            return rows

        def read_dag(args, available_archives, actor):
            if not isinstance(args, dict) or set(args) - {'node_ids', 'item_ids'}:
                raise ValueError('Only node_ids or item_ids are supported')
            if 'node_ids' in args and 'item_ids' in args:
                raise ValueError('Choose node_ids or item_ids, not both')
            if 'item_ids' in args:
                return findings.chain(actor, args['item_ids'], set(available_archives))
            selected = args.get('node_ids')
            if 'node_ids' in args:
                findings.ids(selected, 'node_ids')
                if not selected or any(i not in available_archives for i in selected):
                    raise ValueError('Only previous-stage archived nodes can be expanded')
            ids = list(available_archives) if selected is None else selected
            result = {'nodes': deepcopy([n for n in nodes.values() if selected is None or n['id'] in selected]),
                      'summaries': history(actor, ids),
                      'finding_updates': deepcopy([u for u in findings.updates
                          if findings.items[u['item_id']]['node_id'] in ids])}
            if selected is not None:
                result['trajectories'] = {i: trajectory_with_node_refs(available_archives[i]['trajectory']) for i in ids}
                for key, ev in findings.evidence.items():
                    if ev['node_id'] in ids:
                        findings.visible_evidence.setdefault(actor, set()).add(key)
            return result

        def spawn_nodes(children, valid_sources, stage):
            if not isinstance(children, list) or not children or len(nodes) + len(children) > max_nodes:
                raise ValueError('Invalid spawn size or node budget exhausted')
            for child in children:
                if not isinstance(child, dict) or set(child) != {'assigned_scope', 'sources'}:
                    raise ValueError('Each child requires only assigned_scope and sources; node IDs are assigned automatically')
                scope, sources = child['assigned_scope'], child['sources']
                if not isinstance(scope, str) or (len(children) > 1 and not scope.strip()):
                    raise ValueError('Parallel nodes require bounded scopes')
                if not isinstance(sources, list) or any(not isinstance(i, str) or i not in valid_sources for i in sources):
                    raise ValueError('Invalid sources')
            # Validate the entire batch before inserting or consuming any label.
            assigned = [{'id': node_id_for_index(len(nodes) + offset), **deepcopy(child)}
                        for offset, child in enumerate(children)]
            for child in assigned:
                nodes[child['id']] = {**deepcopy(child), 'stage': stage, 'status': 'pending'}
            return [child['id'] for child in assigned]
        while True:
            while frontier:
                stage_ids = set(nodes)
                # Shared coding repository: serialize execution, retain stage barrier.
                stage_history = history()
                stage_archives = deepcopy(archives)
                next_frontier = []
                for node_id in frontier:
                    node = nodes[node_id]
                    node['status'] = 'running'
                    context = {'node': node_id, 'original_task': task, 'assigned_scope': node['assigned_scope'],
                               'task': node['assigned_scope'] or (ROOT_TASK if not stage_history else 'Select one focused subgoal from the archived findings and unresolved work.'), 'sources': node['sources'],
                               'history': history(node_id, stage_archives), 'current_subgoal': None}
                    if finalizer_handoffs:
                        context['finalizer_handoffs'] = deepcopy(finalizer_handoffs)
                    event(event='handoff', **context, stage=node['stage'])
                    messages = [{'role': 'system', 'content': module.WORKER_PROMPT},
                                {'role': 'user', 'content': worker_initialization},
                                {'role': 'user', 'content': json.dumps(context)}]
                    subgoal = None
                    summary = None
                    observation_ids = set()
                    initial_observation_done = False
                    needs_check = False
                    subgoal_complete = False
                    for turn in range(min(max_turns, worker_turn_limit)):
                        allowed_names = ({'set_subgoal'} if subgoal is None and initial_observation_done else
                                         {t['function']['name'] for t in tools} - ({'set_subgoal'} if subgoal is not None else {'spawn', 'yield'}))
                        available = [t for t in tools if t['function']['name'] in allowed_names]
                        reply = model_call(deepcopy(messages), available)
                        check = reply.pop('_check_subgoal', None)
                        if subgoal is not None:
                            if not isinstance(check, dict): raise ValueError('Missing trailing check_subgoal')
                            event(event='completion_check', node=node_id, **check)
                        truncated = bool(reply.pop('_truncated', False))
                        if truncated:
                            event(event='truncated_response', node=node_id)
                        event(event='model_call', node=node_id, messages=messages, tools=available, response=reply)
                        messages.append({'role': 'assistant', **reply})
                        calls = reply.get('tool_calls') or []
                        if not calls:
                            messages.append({'role': 'user', 'content': 'Continue within your subgoal; end through spawn or yield.'})
                            continue
                        names = [c['function']['name'] for c in calls]
                        if any(n not in allowed_names for n in names):
                            for call in calls:
                                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps({'error': 'Action unavailable in current subgoal state; no actions executed', 'allowed_tools': sorted(allowed_names)})})
                            messages.append({'role': 'user', 'content': 'Follow the current protocol state. Use only the available tools: ' + ', '.join(sorted(allowed_names))})
                            event(event='protocol_rejection', node=node_id, attempted=names)
                            continue
                        if subgoal is None and initial_observation_done and names != ['set_subgoal']:
                            raise ValueError('Declare a subgoal after initial observations; no actions executed')
                        control = {'set_subgoal', 'check_subgoal', 'spawn', 'yield', 'mend'}
                        if any(n in control for n in names) and len(calls) != 1:
                            for call in calls:
                                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps({'error': 'Control actions must be called alone; no actions executed'})})
                            event(event='protocol_rejection', node=node_id, attempted=names)
                            continue
                        terminal = False
                        for call in calls:
                            name = call['function']['name']
                            execution_started = False
                            try:
                                args = parse_arguments(call)
                                if not isinstance(args, dict):
                                    raise ValueError('Tool arguments must be a JSON object')
                                if name == 'set_subgoal':
                                    if subgoal is not None: raise ValueError('Cannot replace current subgoal')
                                    if not all(isinstance(args.get(k), str) and args[k].strip() for k in ('subgoal', 'reason', 'completion_condition')):
                                        raise ValueError('Subgoal, reason and completion condition required')
                                    subgoal = deepcopy(args)
                                    node['subgoal'] = subgoal
                                    result = {'current_subgoal': subgoal}
                                    event(event='subgoal', node=node_id, **subgoal)
                                elif name == 'read_dag':
                                    result = read_dag(args, stage_archives, node_id)
                                elif name == 'mend':
                                    result = findings.mend(node_id, args, set(stage_archives))
                                    event(event='mend', node=node_id, arguments=args, result=result)
                                elif name in ('spawn', 'yield'):
                                    if subgoal is None: raise ValueError('Declare a subgoal before ending')
                                    children = args.get('nodes', [])
                                    if name == 'spawn':
                                        created = spawn_nodes(children, stage_ids, node['stage'] + 1)
                                        next_frontier.extend(created)
                                    node['status'] = 'expanded' if name == 'spawn' else 'yielded'
                                    result = {'ended': True}
                                    if name == 'spawn':
                                        assigned = [{k: deepcopy(nodes[i][k]) for k in ('id', 'assigned_scope', 'sources')} for i in created]
                                        event(event=name, node=node_id, arguments={'nodes': assigned}, request_arguments=deepcopy(args))
                                        result.update(created=created, nodes=assigned)
                                    else:
                                        event(event=name, node=node_id, arguments=args)
                                    terminal = True
                                elif name in env_names:
                                    execution_started = True
                                    result = execute(name, args)

                                else: raise ValueError('Unknown tool: ' + name)
                            except Exception as exc:
                                result = {'error': 'execution_error' if execution_started else 'invalid_arguments',
                                          'message': type(exc).__name__ + ': ' + str(exc),
                                          'execution_started': execution_started, 'action_completed': False}
                                event(event='tool_error', node=node_id, tool=name, output=result)
                            obs_id = f'{node_id}:{turn}:{call["id"]}'
                            observation_ids.add(obs_id)
                            if name in env_names and execution_started:
                                findings.observe(node_id, obs_id, name, args, result)
                            output = {'observation_id': obs_id, 'result': result}
                            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output)})
                            event(event='observation', node=node_id, tool=name, output=output)
                        if subgoal is None:
                            initial_observation_done = True
                            messages.append({'role': 'user', 'content': 'Initial observations have returned. Now call set_subgoal to declare one bounded objective and its completion condition. Further investigation must belong to that objective.'})
                        if terminal:
                            archive_current_node(node_id, node, subgoal, messages, observation_ids)
                            break
                    else:
                        event(event='turn_limit_reached', node=node_id, limit=min(max_turns, worker_turn_limit))
                        reply = closing_reply(messages, node_id)
                        messages.append({'role': 'assistant', 'content': reply['content']})
                        node['status'] = 'turn_limited'
                        archive_current_node(node_id, node, subgoal, messages, observation_ids)
                frontier = next_frontier
            finalizer_round += 1
            final_context = {'original_task': task, 'history': history('finalizer'),
                             'finalizer_round': finalizer_round,
                             'finalizer_handoffs': deepcopy(finalizer_handoffs),
                             'remaining_node_budget': max_nodes - len(nodes)}
            if finalizer_messages is None:
                finalizer_messages = [{'role': 'system', 'content': module.FINALIZER_PROMPT},
                                      {'role': 'user', 'content': FINALIZER_INIT_PROMPT},
                                      {'role': 'user', 'content': json.dumps(final_context)}]
            else:
                final_context['finding_updates'] = deepcopy(findings.updates)
                final_context['remaining_model_calls'] = max_model_calls - model_calls
                finalizer_messages.append({'role': 'user', 'content': json.dumps(final_context)})
            messages = finalizer_messages
            finalizer_tools = [t for t in tools if t['function']['name'] in ('read_dag', 'spawn', 'mend')]
            event(event='finalizer_review', node='finalizer', round=finalizer_round)
            while finalizer_turns < max_turns:
                turn = finalizer_turns
                finalizer_turns += 1
                reply = model_call(deepcopy(messages), deepcopy(finalizer_tools))
                truncated = bool(reply.pop('_truncated', False))
                if truncated:
                    event(event='truncated_response', node='finalizer', round=finalizer_round)
                event(event='model_call', node='finalizer', round=finalizer_round,
                      messages=messages, tools=finalizer_tools, response=reply)
                messages.append({'role': 'assistant', **reply})
                calls = reply.get('tool_calls') or []
                if not calls:
                    answer = reply.get('content')
                    if truncated and extract_final_json(answer) is None:
                        messages.append({'role': 'user', 'content': json.dumps({'error': 'truncated_response', 'actions_executed': False, 'next': 'Return a complete final answer or a complete tool call.'})})
                        continue
                    if not isinstance(answer, str) or not answer.strip(): raise ValueError('Empty finalizer answer')
                    event(event='conclude', node='finalizer', round=finalizer_round, result=answer)
                    return answer
                mixed_spawn = len(calls) != 1 and any(c['function']['name'] in ('spawn', 'mend') for c in calls)
                for call in calls:
                    name = call['function']['name']
                    if mixed_spawn:
                        result = {'error': 'Control actions must be called alone; no actions executed'}
                    elif name not in ('read_dag', 'spawn', 'mend'):
                        result = {'error': 'Only read_dag, mend and spawn are available to the finalizer'}
                    else:
                        try:
                            args = parse_arguments(call)
                            if not isinstance(args, dict):
                                raise ValueError('Tool arguments must be a JSON object')
                            if name == 'read_dag':
                                result = read_dag(args, archives, 'finalizer')
                            elif name == 'mend':
                                result = findings.mend('finalizer', args, set(archives))
                                event(event='mend', node='finalizer', arguments=args, result=result)
                            else:
                                if finalizer_turns >= max_turns:
                                    raise ValueError('Finalizer review budget exhausted; cannot schedule work without a later review')
                                if set(args) != {'nodes'}:
                                    raise ValueError('spawn requires only nodes')
                                children = args['nodes']
                                if isinstance(children, list) and any(isinstance(c, dict) and not str(c.get('assigned_scope', '')).strip() for c in children):
                                    raise ValueError('Finalizer follow-up nodes require a focused assigned_scope')
                                stage = max(n['stage'] for n in nodes.values()) + 1
                                frontier = spawn_nodes(children, set(archives), stage)
                                assigned = [{k: deepcopy(nodes[i][k]) for k in ('id', 'assigned_scope', 'sources')} for i in frontier]
                                handoff = {'round': finalizer_round, 'nodes': assigned}
                                finalizer_handoffs.append(handoff)
                                event(event='spawn', node='finalizer', round=finalizer_round,
                                      arguments={'nodes': assigned}, request_arguments=deepcopy(args))
                                result = {'ended': True, 'created': frontier, 'nodes': assigned}
                        except (TypeError, ValueError) as exc:
                            result = {'error': str(exc)}
                    output = {'observation_id': f'finalizer:{turn}:{call["id"]}', 'result': result}
                    messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output)})
                    event(event='observation', node='finalizer', round=finalizer_round, tool=name, output=output)
                if frontier:
                    break
            else:
                event(event='turn_limit_reached', node='finalizer', limit=max_turns)
                reply = closing_reply(messages, 'finalizer')
                event(event='conclude', node='finalizer', round=finalizer_round, result=reply['content'], fallback=True)
                return reply['content']
    module.run = run
    return module


def run(task, complete, *, evidence=None, trace=None, max_nodes=12, max_turns=32, max_workers=1, max_model_calls=64, worker_turn_limit=30):
    """Run the current General DAG with optional evidence and automatic summaries."""
    evidence = {} if evidence is None else dict(evidence)
    tools = []
    if evidence:
        tools.append(function_tool('read_evidence', 'Read a supplied evidence block by ID.',
                     {'id': {'type': 'string'}}, ['id']))
    def execute(name, args):
        key = args.get('id')
        return {'id': key, 'text': evidence[key]} if key in evidence else {'error': 'Unknown evidence ID'}
    module = build(tools, execute)
    module.WORKER_PROMPT = module.WORKER_PROMPT.removesuffix('\n' + TOOL_NOTE)
    if evidence:
        task += '\nAvailable evidence IDs: ' + json.dumps(list(evidence))
    return module.run(task, complete, trace=trace, max_nodes=max_nodes, max_turns=max_turns, max_workers=max_workers, max_model_calls=max_model_calls, worker_turn_limit=worker_turn_limit)
