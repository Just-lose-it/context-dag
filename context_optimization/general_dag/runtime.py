"""Subgoal memory DAG: current trajectory, archived summaries and explicit retrieval.

HiAgent-inspired memory organization; DAG scheduling is an experimental extension.
The runtime automatically requests a summary when a node ends. Summary requests
use the same recorded callback and global model budget as worker requests.
"""
from .response_utils import extract_final_json
from copy import deepcopy
import json
from .legacy_runtime import function_tool, Node, TOOLS, WORKER_PROMPT as ORIGINAL_PROMPT

ROOT_TASK = 'Inspect the current state and select one focused subgoal that advances original_task.'
TOOL_NOTE = 'Use execute_bash to run repository commands and str_replace_editor to view or edit repository files.'
WORKER_PROMPT = '''You are a node in a DAG, responsible for only one phase or subtask of the overall task, so that you can maintain a more focused context. You are strongly encouraged to use spawn to delegate subsequent work rather than completing the entire task yourself.

original_task defines the overall goal and constraints. assigned_scope, when provided, bounds this node's work. Your current_subgoal is the single phase or subtask you pursue in this node. Identifying independently investigable branches and deciding how to divide them is also a valid subtask; you may select it as your subgoal and use spawn to delegate the investigation.

Read the available observations and previous subgoal summaries. If assigned_scope is provided, select a subgoal within it. Otherwise, make initial observations and select one focused subgoal that advances original_task. After initial observations, declare your subgoal by calling set_subgoal, including why you chose it and its completion condition, before substantive execution. Do not perform work beyond this subgoal or start another subgoal in this node.

The initial observation turn is for orientation. After its results return, execution tools are unavailable until you declare a subgoal. Choose a bounded objective, even if further investigation is needed. Completion of that objective is the handoff boundary: do not continue into the next phase yourself.

For example, suppose original_task asks: "Which configuration field selects the optimizer implementation? A. optimizer.name; B. learning_rate; C. batch_size; D. epochs." The supplied context contains configuration parsing and optimizer construction code, but their connection has not yet been established.
- Node A declares a decomposition-only subgoal: identify separate investigations needed to trace the configuration-to-optimizer connection. It does not resolve that connection itself. It calls spawn with nodes [{"id":"B","assigned_scope":"Trace where the optimizer selection value comes from and how it is stored in configuration; report code evidence, without answering the full question.","sources":["A"]},{"id":"C","assigned_scope":"Trace which configuration field the optimizer factory reads to select an implementation; report code evidence, without answering the full question.","sources":["A"]}]. This ends A.
- Node B declares its assigned investigation as its subgoal. It uses execute_bash to search and read the supplied context, finding, for example, `cfg.optimizer.name = args.optimizer` in config.py. After checking that this local completion condition is met, it uses yield. Its recorded investigation is automatically summarized.
- Node C declares its own assigned investigation as its subgoal. It searches and reads the optimizer factory, finding, for example, `return OPTIMIZERS[cfg.optimizer.name](params)` in optim.py. After checking this local finding, it uses yield. It does not investigate the configuration parser again or answer the full question.
- With no follow-up nodes, the finalizer combines B's and C's evidence: the parsed selection is stored in optimizer.name and the factory reads that same field. It answers A and cites the two code locations.
- Alternatively, if the finalizer finds the connection between B's and C's evidence unclear, it uses spawn to assign D only to verify that connection, citing B and C as sources. D investigates and yields; the finalizer then reviews the updated summaries and answers.
These are illustrative question, code snippets and node IDs, not facts about your current input or a prescribed graph size. The distinction is that A delegates unresolved investigations, B and C each establish only their own finding, and the finalizer connects those findings. Use sequential handoff when investigations depend on earlier findings.

The current node retains its complete ReAct interaction. Previous nodes are represented by subgoals and summarized observations. Historical observations describe the state at that time; check the live environment when needed.

read_dag: Inspect the graph and all archived node summaries. Use node_ids to retrieve the summaries and complete recorded interactions of specific previous nodes when their summaries are insufficient; use verbose=True to expand all archived node trajectories. Use read_evidence, when available, to inspect relevant passages and assess what to delegate.
set_subgoal: Record your single subgoal, reason for choosing it, and observable completion condition. Initial observations may precede this call; they do not authorize solving the whole task.
check_subgoal: After each execution batch, compare the observations with your original completion condition. Mark complete as soon as that condition is met; do not add requirements from later phases. Otherwise explain what evidence is still missing within this subgoal. Once complete, only spawn or yield is available.
When this node ends, the runtime automatically summarizes its subgoal and recorded trajectory. You do not need to request or generate this summary yourself.

spawn: To keep each node's context focused and allow independent subtasks to run in parallel, delegate focused phases or subquestions, including before doing substantive work yourself. First declare a focused subgoal for the decomposition work. Delegate independently investigable unknowns before resolving them yourself; knowing their answers is not a prerequisite for delegation.
Before spawning, inspect the existing DAG to identify potential conflicts or overlaps in node responsibilities. Spawn ends this node; new nodes run in the next scheduling stage. For sequential continuation, create one follow-up node with assigned_scope empty; it inspects the current state and selects its next subgoal. For parallel work, give every new node a distinct bounded assigned_scope. Never assign the entire remaining task. Provide relevant source node IDs. If needed, reinvestigate existing nodes to correct errors or supplement their work; state the specific issue and required evidence in assigned_scope, and cite relevant source node IDs.

When your subgoal is complete and necessary work remains uncovered, use spawn. If blocked, report the failure or uncertainty and hand off without claiming completion.
yield: End this node when no additional node needs to be created. It will not resume.

Call set_subgoal, spawn or yield separately after needed observations return. End through spawn or yield; a text-only response is a progress statement.
''' + '\n' + TOOL_NOTE
SUMMARY_PROMPT = '''Summarize this node's recorded trajectory relative to its declared subgoal. Assess whether the completion condition was actually met. Distinguish observed facts from hypotheses and report unresolved work. Return only a JSON object with status (achieved, blocked, or incomplete), observation (concise summary of key actions, observations and resulting state), unresolved (list of strings), and evidence_ids (list of supporting observation IDs supplied in the trajectory). Do not invent observations or infer overall task completion merely because the node ended.'''
FINALIZER_PROMPT = 'Answer original_task using the subgoal summaries. Distinguish verified completion from unresolved requirements. Do not claim success without supporting observations. When summaries conflict or supporting evidence needs checking, use read_dag to retrieve complete recorded interactions. read_dag: Without arguments, read all archived node summaries; with node_ids, read only their summaries and complete trajectories; with verbose=True, read all archived node summaries and complete trajectories.'
FINALIZER_PROMPT += ' If new investigation, correction, or verification is needed, call spawn separately to create focused follow-up nodes rather than issuing a final answer. For each node, state the specific issue and required evidence in assigned_scope and provide relevant archived node IDs in sources. Directly return a final answer if no further follow-up is needed or the available budget prevents it.'

# Node labels are owned by the runtime, not by the model.
for example_id in ('B', 'C'):
    WORKER_PROMPT = WORKER_PROMPT.replace('{"id":"' + example_id + '","assigned_scope":', '{"assigned_scope":')
WORKER_PROMPT = WORKER_PROMPT.replace(
    'Provide relevant source node IDs.',
    'Provide relevant existing source node IDs. The runtime assigns new node IDs automatically; '
    'omit id from each child. Read the actual IDs from spawn results or read_dag.')
FINALIZER_PROMPT += ' New node IDs are assigned automatically; submit only assigned_scope and sources for each child.'

HISTORY_REFERENCE_NOTE = (' Expanded trajectories retain the selected node\'s own recorded interactions. '
                          'Other node trajectories previously retrieved inside a read_dag result are '
                          'represented by trajectory_refs (node IDs), rather than nested full histories. '
                          'Use read_dag with those node_ids to inspect their recorded interactions when needed.')
WORKER_PROMPT += HISTORY_REFERENCE_NOTE
FINALIZER_PROMPT += HISTORY_REFERENCE_NOTE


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


def build(env_tools, execute):
    from types import SimpleNamespace
    module = SimpleNamespace(WORKER_PROMPT=WORKER_PROMPT, ROOT_TASK=ROOT_TASK,
                             FINALIZER_PROMPT=FINALIZER_PROMPT, effective_workers=1)
    string = {'type': 'string'}
    strings = {'type': 'array', 'items': string}
    tools = [
        function_tool('read_dag', 'Read all archived summaries, expand selected node_ids, or expand all with verbose=True.',
                      {'verbose': {'type': 'boolean'}, 'node_ids': strings}, []),
        function_tool('set_subgoal', 'Select exactly one subgoal for this node.',
                      {k: string for k in ('subgoal', 'reason', 'completion_condition')}, ['subgoal', 'reason', 'completion_condition']),
        function_tool('check_subgoal', 'Evaluate the original completion condition from observed evidence.',
                      {'complete': {'type': 'boolean'}, 'reason': string}, ['complete', 'reason']),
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

    def run(task, complete, *, trace=None, max_nodes=12, max_turns=32, max_workers=4, evidence=None, max_model_calls=64, worker_turn_limit=30):
        if evidence:
            raise ValueError('This coding adapter does not expose supplied evidence; use recorded trajectories.')
        trace = [] if trace is None else trace
        nodes = {'A': {'id': 'A', 'assigned_scope': '', 'sources': [], 'stage': 0, 'status': 'pending'}}
        archives = {}
        frontier = ['A']
        finalizer_handoffs = []
        finalizer_turns = 0
        finalizer_round = 0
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
            closing_messages = deepcopy(messages) + [{'role': 'assistant', 'content': "Please provide a final answer to the user's question based on the information provided."}]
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
                               'trajectory': deepcopy(messages[2:]),
                               'available_observation_ids': sorted(observation_ids)}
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
                    if not isinstance(summary, dict) or summary.get('status') not in ('achieved', 'blocked', 'incomplete'):
                        raise ValueError('Invalid summary status')
                    if not isinstance(summary.get('observation'), str) or not summary['observation'].strip():
                        raise ValueError('Invalid summary observation')
                    if not isinstance(summary.get('unresolved'), list) or not all(isinstance(x, str) for x in summary['unresolved']):
                        raise ValueError('Invalid unresolved issues')
                    ids = summary.get('evidence_ids')
                    if not isinstance(ids, list) or not all(isinstance(i, str) and i in observation_ids for i in ids):
                        raise ValueError('Summary references unknown observations')
                    if summary['status'] == 'achieved' and not ids:
                        raise ValueError('Achievement requires observed evidence')
                except (TypeError, ValueError) as exc:
                    event(event='summary_error', node=node_id, error=str(exc))
                    summary_messages.append({'role': 'assistant', 'content': summary_reply.get('content') or ''})
                    summary_messages.append({'role': 'user', 'content': json.dumps({'error': 'invalid_summary', 'message': str(exc)})})
                    continue
                break
            event(event='summary', node=node_id, summary=summary)
            memory = {'node_id': node_id, 'stage': node['stage'], 'subgoal': subgoal,
                      'summarized_observation': summary, 'trajectory_ref': node_id}
            archives[node_id] = {'memory': memory, 'trajectory': deepcopy(messages[2:])}
            event(event='archive', node=node_id, **archives[node_id])
        def history(): return [deepcopy(a['memory']) for a in archives.values()]
        def read_dag(args, available_archives):
            if not isinstance(args, dict) or set(args) - {'verbose', 'node_ids'}:
                return {'error': 'Only verbose and node_ids are supported'}
            if 'verbose' in args and type(args['verbose']) is not bool:
                return {'error': 'verbose must be a boolean'}
            selected = args.get('node_ids')
            if 'node_ids' in args:
                if (not isinstance(selected, list) or not selected
                        or any(not isinstance(i, str) for i in selected)
                        or len(set(selected)) != len(selected)):
                    return {'error': 'node_ids must be a non-empty list of distinct node IDs'}
                if any(i not in available_archives for i in selected):
                    return {'error': 'Only previous-stage archived nodes can be expanded'}
            ids = list(available_archives) if selected is None else selected
            result = {'nodes': deepcopy([n for n in nodes.values() if selected is None or n['id'] in selected]),
                      'summaries': [deepcopy(available_archives[i]['memory']) for i in ids]}
            if args.get('verbose') or selected is not None:
                result['trajectories'] = {i: trajectory_with_node_refs(available_archives[i]['trajectory']) for i in ids}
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
                               'task': node['assigned_scope'] or ROOT_TASK, 'sources': node['sources'],
                               'history': stage_history, 'current_subgoal': None}
                    if finalizer_handoffs:
                        context['finalizer_handoffs'] = deepcopy(finalizer_handoffs)
                    event(event='handoff', **context, stage=node['stage'])
                    messages = [{'role': 'system', 'content': module.WORKER_PROMPT},
                                {'role': 'user', 'content': json.dumps(context)}]
                    subgoal = None
                    summary = None
                    observation_ids = set()
                    initial_observation_done = False
                    needs_check = False
                    subgoal_complete = False
                    for turn in range(min(max_turns, worker_turn_limit)):
                        allowed_names = ({'spawn', 'yield'} if subgoal_complete else
                                         {'check_subgoal'} if needs_check else
                                         {'set_subgoal'} if subgoal is None and initial_observation_done else
                                         {t['function']['name'] for t in tools} - {'check_subgoal'})
                        available = [t for t in tools if t['function']['name'] in allowed_names]
                        reply = model_call(deepcopy(messages), available)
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
                        control = {'set_subgoal', 'check_subgoal', 'spawn', 'yield'}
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
                                elif name == 'check_subgoal':
                                    if type(args.get('complete')) is not bool or not isinstance(args.get('reason'), str) or not args['reason'].strip():
                                        raise ValueError('Completion decision and evidence-based reason required')
                                    subgoal_complete = args['complete']
                                    needs_check = False
                                    result = {'subgoal_complete': subgoal_complete, 'next': 'spawn or yield' if subgoal_complete else 'continue within subgoal'}
                                    event(event='completion_check', node=node_id, **args)
                                elif name == 'read_dag':
                                    result = read_dag(args, stage_archives)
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
                                    if subgoal is not None: needs_check = True
                                else: raise ValueError('Unknown tool: ' + name)
                            except Exception as exc:
                                result = {'error': 'execution_error' if execution_started else 'invalid_arguments',
                                          'message': type(exc).__name__ + ': ' + str(exc),
                                          'execution_started': execution_started, 'action_completed': False}
                                event(event='tool_error', node=node_id, tool=name, output=result)
                            obs_id = f'{node_id}:{turn}:{call["id"]}'
                            observation_ids.add(obs_id)
                            output = {'observation_id': obs_id, 'result': result}
                            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output)})
                            event(event='observation', node=node_id, tool=name, output=output)
                        if subgoal is None:
                            initial_observation_done = True
                            messages.append({'role': 'user', 'content': 'Initial observations have returned. Now call set_subgoal to declare one bounded objective and its completion condition. Further investigation must belong to that objective.'})
                        elif needs_check:
                            messages.append({'role': 'user', 'content': 'Execution results have returned. Before any further execution, call check_subgoal to evaluate this completion condition: ' + subgoal['completion_condition']})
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
            final_context = {'original_task': task, 'history': history(),
                             'finalizer_round': finalizer_round,
                             'finalizer_handoffs': deepcopy(finalizer_handoffs),
                             'remaining_node_budget': max_nodes - len(nodes)}
            messages = [{'role': 'system', 'content': module.FINALIZER_PROMPT},
                        {'role': 'user', 'content': json.dumps(final_context)}]
            finalizer_tools = [t for t in tools if t['function']['name'] in ('read_dag', 'spawn')]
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
                mixed_spawn = len(calls) != 1 and any(c['function']['name'] == 'spawn' for c in calls)
                for call in calls:
                    name = call['function']['name']
                    if mixed_spawn:
                        result = {'error': 'Control actions must be called alone; no actions executed'}
                    elif name not in ('read_dag', 'spawn'):
                        result = {'error': 'Only read_dag and spawn are available to the finalizer'}
                    else:
                        try:
                            args = parse_arguments(call)
                            if not isinstance(args, dict):
                                raise ValueError('Tool arguments must be a JSON object')
                            if name == 'read_dag':
                                result = read_dag(args, archives)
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
