"""Question handoff DAG: current trajectory, archived summaries and explicit retrieval.

HiAgent-inspired memory organization; DAG scheduling is an experimental extension.
The runtime automatically requests a summary when a node ends. Summary requests
use the same recorded callback and global model budget as worker requests.
"""
from .response_utils import extract_final_json, extract_numeric_choice
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor, wait, FIRST_COMPLETED
from functools import wraps
from threading import RLock
from time import perf_counter
import json
import hashlib
from .tool_definition import function_tool

from .findings import Findings


class BudgetExceeded(RuntimeError):
    pass

ROOT_TASK = 'Identify the product requirements and missing evidence for original_task, then delegate focused private-copy investigation questions.'
TOOL_NOTE = 'Ordinary nodes investigate with explore in private copies; only the finalizer uses observe and act in the real environment.'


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


from .prompts import WORKER_PROMPT, SUMMARY_PROMPT, FINALIZER_PROMPT, WORKER_INIT_PROMPT, FINALIZER_INIT_PROMPT

def build(env_tools, execute):
    from types import SimpleNamespace
    module = SimpleNamespace(WORKER_PROMPT=WORKER_PROMPT, ROOT_TASK=ROOT_TASK,
                             FINALIZER_PROMPT=FINALIZER_PROMPT, effective_workers=4)
    string = {'type': 'string'}
    strings = {'type': 'array', 'items': string}
    tools = [
        function_tool('read_dag', 'Read existing node tasks and completion status; optionally expand selected node trajectories.',
                      {'node_ids': strings}, []),
        function_tool('spawn', 'Delegate independent questions together in nodes; children start once their parent and declared sources are archived. Give each child its own question and sources. Workers must answer their incoming question before handing off. Ends ordinary nodes; finalizer resumes after all children finish. Runtime assigns IDs.',
                      {'answer': string, 'nodes': {'type': 'array', 'minItems': 1, 'items': {'type': 'object',
                       'properties': {'question': string, 'sources': strings},
                       'required': ['question', 'sources'], 'additionalProperties': False}}}, ['nodes']),
        function_tool('yield', 'Answer the incoming question and end this node.', {'answer': string}, ['answer']),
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

    def run(task, complete, *, trace=None, context_metadata=None, max_nodes=12, max_turns=32, max_workers=4, evidence=None, max_model_calls=64, worker_turn_limit=30, checkpoint=None):
        if type(max_workers) is not int or max_workers < 1:
            raise ValueError('max_workers must be a positive integer')
        module.effective_workers = max_workers
        state_lock = RLock()
        def synchronized(function):
            @wraps(function)
            def wrapped(*args, **kwargs):
                with state_lock:
                    return function(*args, **kwargs)
            return wrapped
        if evidence:
            raise ValueError('This environment adapter uses recorded public observations, not supplied hidden evidence.')
        trace = [] if trace is None else trace
        nodes = {'A': {'id': 'A', 'question': '', 'sources': [], 'stage': 0, 'status': 'pending'}}
        archives = {}
        findings = Findings()
        frontier = ['A']
        finalizer_handoffs = []
        finalizer_turns = 0
        finalizer_round = 0
        execute.budget_nodes_remaining = lambda: max(0, max_nodes - len(nodes))
        if checkpoint is not None:
            if checkpoint['original_task'] != task:
                raise ValueError('Checkpoint task differs from current task')
            nodes = deepcopy(checkpoint['nodes'])
            archives = deepcopy(checkpoint['archives'])
            frontier = list(checkpoint['frontier'])
            finalizer_handoffs = deepcopy(checkpoint['finalizer_handoffs'])
            finalizer_turns = checkpoint['finalizer_turns']
            finalizer_round = checkpoint['finalizer_round']
            for key in ('items', 'evidence'):
                setattr(findings, key, deepcopy(checkpoint['findings'][key]))
            for actor, ids in checkpoint['findings']['visible_evidence'].items():
                findings.visible_evidence[actor] = set(ids)
            for actor, ids in checkpoint['findings']['seen'].items():
                findings.seen[actor] = set(ids)
            for actor, rows in checkpoint['exposed_findings'].items():
                findings.expose(actor, rows)
        metadata_text = ''
        if context_metadata is not None:
            metadata_text = (
                f"Your context is a {context_metadata['context_type']} with "
                f"{context_metadata['context_total_length']} total characters, and is broken up "
                f"into chunks of char lengths: {context_metadata['context_lengths']}."
            )
        worker_initialization = (WORKER_INIT_PROMPT.replace('{context_metadata}', metadata_text)
                                 .replace('{task_examples}', execute.task_examples))
        finalizer_messages = None
        env_names = {t['function']['name'] for t in env_tools}
        @synchronized
        def event(**data): trace.append(deepcopy(data))
        if type(max_model_calls) is not int or max_model_calls <= 0:
            raise ValueError('max_model_calls must be a positive integer')
        model_calls = 0
        def valid_choice_answer(answer):
            return isinstance(answer, str) and bool(answer.strip())
        def model_call(messages, available):
            nonlocal model_calls
            if getattr(execute, 'fatal', None) is not None:
                raise execute.fatal
            with state_lock:
                if model_calls >= max_model_calls:
                    event(event='model_budget_exhausted', model_calls=model_calls, limit=max_model_calls)
                    error = BudgetExceeded('Global model-call budget exhausted')
                    if hasattr(execute, 'fatal'):
                        execute.fatal = error
                    raise error
                model_calls += 1
            current = deepcopy(messages) + [{'role': 'user', 'content': json.dumps({'environment_status': execute.public_state()})}]
            try:
                return complete(current, available)
            except Exception as exc:
                if hasattr(execute, 'fatal'):
                    execute.fatal = exc
                raise
        def closing_reply(messages, node_id):
            instruction = ('Stop inspecting and answer your assigned question briefly from recorded evidence. '
                           'State missing evidence and uncertainty; do not propose another search or output tool arguments.')
            if node_id == 'finalizer':
                instruction = ('Stop investigating and report recorded goal progress and remaining uncertainty. '
                               'Do not claim success without the environment won signal. Do not output actions.')
            closing_messages = deepcopy(messages) + [{'role': 'user', 'content': instruction}]
            reply = model_call(closing_messages, [])
            truncated = bool(reply.pop('_truncated', False))
            event(event='model_call', node=node_id, messages=closing_messages, tools=[], response=reply, fallback=True)
            if truncated:
                event(event='truncated_response', node=node_id, fallback=True)
            if not isinstance(reply.get('content'), str) or not reply['content'].strip():
                raise RuntimeError(f'{node_id} exceeded its ReAct turn limit without a text fallback.')
            return reply
        def archive_current_node(node_id, node, messages, recorded_summary=None):
            with state_lock:
                summary_context = {'purpose': 'node_summary', 'node': node_id,
                                   'original_task': task,
                                   'question': node['question'], 'answer': node.get('answer'),
                                   'trajectory': deepcopy(messages[3:]),
                                   'available_observation_ids': sorted(findings.visible_evidence.get(node_id, set())),
                                   'available_findings': [deepcopy(findings.items[i]) for i in findings.seen.get(node_id, {})]}
            summary_messages = [{'role': 'system', 'content': SUMMARY_PROMPT},
                                {'role': 'user', 'content': json.dumps(summary_context)}]
            summary = None
            if recorded_summary is not None:
                try:
                    reply = recorded_summary['reply']
                    if reply.get('tool_calls'):
                        raise ValueError('Summarizer cannot call tools')
                    candidate = json.loads(reply.get('content') or '')
                    with state_lock:
                        summary = findings.archive(node_id, candidate)
                    event(event='summary_revalidated', node=node_id,
                          source_call=recorded_summary['source_call'], new_model_calls=0)
                except (TypeError, ValueError) as exc:
                    event(event='summary_revalidation_error', node=node_id, error=str(exc))
            if summary is None and not summary_context['available_observation_ids']:
                with state_lock:
                    summary = findings.archive(node_id, {'observations': []})
                event(event='summary_without_source', node=node_id, reason='no_available_original_evidence')
            for attempt in range(2) if summary is None else ():
                event(event='summary_request', node=node_id)
                summary_reply = model_call(summary_messages, [])
                try:
                    if summary_reply.pop('_truncated', False):
                        raise ValueError('Incomplete/invalid response; no actions executed')
                    if summary_reply.get('tool_calls'):
                        raise ValueError('Summarizer cannot call tools')
                    candidate = json.loads(summary_reply.get('content') or '')
                    with state_lock:
                        summary = findings.archive(node_id, candidate)
                except (TypeError, ValueError) as exc:
                    event(event='summary_error', node=node_id, error=str(exc))
                    summary_messages.append({'role': 'assistant', 'content': summary_reply.get('content') or ''})
                    summary_messages.append({'role': 'user', 'content': json.dumps({
                        'error': 'invalid_summary', 'message': str(exc),
                        'available_observation_ids': summary_context['available_observation_ids']})})
                    continue
                break
            if summary is None:
                with state_lock:
                    summary = findings.archive(node_id, {'observations': []})
                event(event='summary_fallback', node=node_id, reason='validation_failed_twice',
                      answer_preserved=True, trajectory_preserved=True)
            event(event='summary', node=node_id, summary=summary)
            memory = {'node_id': node_id, 'stage': node['stage'],
                      'question': node['question'], 'answer': node.get('answer'),
                      'question_answered': bool(node.get('answer')) if node['question'] else None,
                      'summarized_observation': summary, 'trajectory_ref': node_id}
            with state_lock:
                archives[node_id] = {'memory': memory, 'trajectory': deepcopy(messages[3:])}
                event(event='archive', node=node_id, **archives[node_id])
        @synchronized
        def history(actor=None, selected=None):
            ids = [key for key in nodes if key in archives] if selected is None else list(selected)
            rows = []
            for key in ids:
                memory = deepcopy(archives[key]['memory'])
                memory['summarized_observation'] = findings.current_summary(memory['summarized_observation'])
                rows.append(memory)
            if actor is not None:
                findings.expose(actor, [r for m in rows for r in m['summarized_observation']['observations']])
            return rows

        @synchronized
        def read_dag(args, available_archives, actor):
            if not isinstance(args, dict) or set(args) - {'node_ids'}:
                raise ValueError('Only node_ids is supported')
            selected = args.get('node_ids')
            if 'node_ids' in args:
                findings.ids(selected, 'node_ids')
                if not selected or any(i not in available_archives for i in selected):
                    raise ValueError('Only previous-stage archived nodes can be expanded')
            ids = list(available_archives) if selected is None else selected
            result = {'nodes': deepcopy([n for n in nodes.values() if selected is None or n['id'] in selected]),
                      'summaries': history(actor, ids)}
            if selected is not None:
                result['trajectories'] = {i: trajectory_with_node_refs(available_archives[i]['trajectory']) for i in ids}
                for key, ev in findings.evidence.items():
                    if findings.owner(key) in ids:
                        findings.visible_evidence.setdefault(actor, set()).add(key)
            return result

        @synchronized
        def spawn_nodes(children, valid_sources, stage, parent=None):
            if not isinstance(children, list) or not children or len(nodes) + len(children) > max_nodes:
                raise ValueError('Invalid spawn size or node budget exhausted')
            for child in children:
                if not isinstance(child, dict) or set(child) != {'question', 'sources'}:
                    raise ValueError('Each child requires only question and sources; node IDs are assigned automatically')
                scope, sources = child['question'], child['sources']
                if not isinstance(scope, str) or not scope.strip() or not any(mark in scope for mark in ('?', '？')):
                    raise ValueError('Each child requires an explicit question containing ? or ？')
                if not isinstance(sources, list) or any(not isinstance(i, str) or i not in valid_sources for i in sources):
                    raise ValueError('Invalid sources')
            # Validate the entire batch before inserting or consuming any label.
            assigned = [{'id': node_id_for_index(len(nodes) + offset), **deepcopy(child)}
                        for offset, child in enumerate(children)]
            for child in assigned:
                nodes[child['id']] = {**deepcopy(child), 'stage': stage, 'status': 'pending',
                                      'dependencies': sorted(set(child['sources']) | ({parent} if parent else set()))}
            return [child['id'] for child in assigned]
        if checkpoint is not None:
            event(event='checkpoint_restored', source=checkpoint['source'],
                  archived_nodes=list(archives), pending_nodes=list(frontier),
                  pending_summaries=[p['node'] for p in checkpoint['pending_summaries']],
                  prior_model_calls=checkpoint['prior_model_calls'], new_model_call_budget=max_model_calls)
            for pending in checkpoint['pending_summaries']:
                archive_current_node(pending['node'], nodes[pending['node']], deepcopy(pending['messages']),
                                     pending.get('summary_candidate'))
        while True:
            while frontier:
                def run_node(node_id):
                    # Each worker sees completed archives available when it actually starts.
                    with state_lock:
                        stage_ids = set(nodes)
                        stage_archives = deepcopy(archives)
                    spawned = []
                    inspection_results = set()
                    inspection_stopped = False
                    node = nodes[node_id]
                    with state_lock:
                        node['status'] = 'running'
                    context = {'node': node_id, 'original_task': task, 'question': node['question'],
                               'task': node['question'] or ROOT_TASK, 'sources': node['sources'],
                               'history': history(node_id, stage_archives),
                               'environment': execute.public_state()}
                    if finalizer_handoffs:
                        context['finalizer_handoffs'] = deepcopy(finalizer_handoffs)
                    event(event='handoff', **context, stage=node['stage'])
                    messages = [{'role': 'system', 'content': module.WORKER_PROMPT},
                                {'role': 'user', 'content': worker_initialization},
                                {'role': 'user', 'content': json.dumps(context)}]
                    def close_and_archive(status):
                        reply = closing_reply(messages, node_id)
                        messages.append({'role': 'assistant', 'content': reply['content']})
                        with state_lock:
                            node['status'] = status
                            node['answer'] = reply['content']
                        if node['question']:
                            event(event='question_answer', node=node_id, question=node['question'], answer=reply['content'], fallback=True)
                        archive_current_node(node_id, node, messages)
                    for turn in range(min(max_turns, worker_turn_limit)):
                        available = deepcopy([t for t in tools if t['function']['name'] not in {'observe', 'act'}] if not inspection_stopped else [t for t in tools if t['function']['name'] in
                            ({'spawn', 'yield'} if not node['question'] else {'yield'})])
                        if node['question']:
                            for tool in available:
                                if tool['function']['name'] == 'spawn':
                                    tool['function']['parameters']['required'] = ['answer', 'nodes']
                        allowed_names = {t['function']['name'] for t in available}
                        reply = model_call(deepcopy(messages), available)
                        truncated = bool(reply.pop('_truncated', False))
                        if truncated:
                            event(event='truncated_response', node=node_id)
                        event(event='model_call', node=node_id, messages=messages, tools=available, response=reply)
                        messages.append({'role': 'assistant', **reply})
                        calls = reply.get('tool_calls') or []
                        if not calls:
                            messages.append({'role': 'user', 'content': 'Continue answering your question; end through spawn or yield.'})
                            continue
                        names = [c['function']['name'] for c in calls]
                        if any(n not in allowed_names for n in names):
                            for call in calls:
                                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps({'error': 'Action unavailable; no actions executed', 'allowed_tools': sorted(allowed_names)})})
                            messages.append({'role': 'user', 'content': 'Follow the current protocol state. Use only the available tools: ' + ', '.join(sorted(allowed_names))})
                            event(event='protocol_rejection', node=node_id, attempted=names)
                            continue
                        control = {'spawn', 'yield'}
                        if (any(n in control for n in names) or any(n in {'act', 'explore'} for n in names)) and len(calls) != 1:
                            for call in calls:
                                messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps({'error': 'Control actions must be called alone; no actions executed', 'actions_executed': False})})
                            messages.append({'role': 'user', 'content': 'No actions from the rejected batch were executed. Submit one control action alone. spawn already ends this node, so do not append yield when delegating. Correct the batch on this turn.'})
                            event(event='protocol_rejection', node=node_id, attempted=names, reason='mixed_control_actions', actions_executed=False)
                            continue
                        terminal = False
                        for call in calls:
                            name = call['function']['name']
                            execution_started = False
                            args = None
                            try:
                                args = parse_arguments(call)
                                if not isinstance(args, dict):
                                    raise ValueError('Tool arguments must be a JSON object')
                                if name == 'read_dag':
                                    result = read_dag(args, stage_archives, node_id)
                                elif name in ('spawn', 'yield'):
                                    if not node['question'] and name == 'yield':
                                        raise ValueError('The root must spawn a concrete question for the next node before ending')
                                    answer = args.get('answer')
                                    if (node['question'] or name == 'yield') and (not isinstance(answer, str) or not answer.strip()):
                                        raise ValueError('Answer the incoming question explicitly before ending or handing off; state missing evidence if unresolved')
                                    children = args.get('nodes', [])
                                    if name == 'spawn':
                                        created = spawn_nodes(children, stage_ids, node['stage'] + 1, parent=node_id)
                                        spawned.extend(created)
                                    with state_lock:
                                        if isinstance(answer, str) and answer.strip():
                                            node['answer'] = answer
                                            event(event='question_answer', node=node_id, question=node['question'], answer=answer)
                                        node['status'] = 'expanded' if name == 'spawn' else 'yielded'
                                    result = {'ended': True}
                                    if name == 'spawn':
                                        assigned = [{k: deepcopy(nodes[i][k]) for k in ('id', 'question', 'sources')} for i in created]
                                        event(event=name, node=node_id, arguments={'nodes': assigned}, request_arguments=deepcopy(args))
                                        result.update(created=created, nodes=assigned)
                                    else:
                                        event(event=name, node=node_id, arguments=args)
                                    terminal = True
                                elif name in env_names:
                                    execution_started = True
                                    result = execute.for_node(node_id, name, args) if hasattr(execute, 'for_node') else execute(name, args)

                                else: raise ValueError('Unknown tool: ' + name)
                            except Exception as exc:
                                if execution_started and getattr(execute, 'fatal', None) is not None:
                                    raise
                                result = {'error': 'execution_error' if execution_started else 'invalid_arguments',
                                          'message': type(exc).__name__ + ': ' + str(exc),
                                          'execution_started': execution_started, 'action_completed': False}
                                event(event='tool_error', node=node_id, tool=name, output=result)
                            obs_id = f'{node_id}:{turn}:{call["id"]}'
                            if name in env_names and execution_started:
                                with state_lock:
                                    findings.observe(node_id, obs_id, name, args, result)
                            output = {'observation_id': obs_id, 'result': result}
                            messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output)})
                            event(event='observation', node=node_id, tool=name, output=output)
                            command = str(args.get('command', '')) if isinstance(args, dict) else ''
                            exit_code = result.get('exit_code', result.get('returncode', 0)) if isinstance(result, dict) else None
                            no_match_search = (name == 'execute_bash' and isinstance(result, dict)
                                and not result.get('stdout') and not result.get('stderr') and exit_code in (0, 1)
                                and (command.lstrip().startswith(('grep ', 'rg ')) or '&& grep ' in command or '&& rg ' in command))
                            repl_result = name == 'observe' and isinstance(result, dict) and isinstance(result.get('latest_observation'), str)
                            if name in env_names and execution_started and isinstance(result, dict) and ((result.get('stdout') and exit_code == 0) or no_match_search or repl_result):
                                inspected = {'observation': result['latest_observation'], 'state_revision': result['state_revision']} if repl_result else result
                                signature = hashlib.sha256(json.dumps([name, args, inspected], sort_keys=True, ensure_ascii=False).encode()).hexdigest()
                                if signature in inspection_results and not inspection_stopped:
                                    inspection_stopped = True
                                    event(event='inspection_stopped', node=node_id, reason='repeated_call_and_result', evidence_ref=obs_id)
                                inspection_results.add(signature)
                        if inspection_stopped and not terminal:
                            messages.append({'role': 'user', 'content': 'Further inspection is stopped: the same call returned the same content, or your structured reply failed. Use the recorded evidence now. Child: yield a concise answer with limitations. Root: spawn complementary questions once. Do not repeat the failed search.'})
                        if terminal:
                            archive_current_node(node_id, node, messages)
                            break
                    else:
                        event(event='turn_limit_reached', node=node_id, limit=min(max_turns, worker_turn_limit))
                        close_and_archive('turn_limited')
                    return spawned
                def execute_node(node_id):
                    event(event='worker_start', node=node_id, stage=nodes[node_id]['stage'], time=perf_counter())
                    try:
                        return run_node(node_id)
                    finally:
                        if hasattr(execute, 'close_node'):
                            try:
                                execute.close_node(node_id)
                            except Exception as exc:
                                event(event='environment_close_error', node=node_id, error=str(exc))
                        event(event='worker_end', node=node_id, stage=nodes[node_id]['stage'], time=perf_counter())
                pending = list(frontier)
                frontier = []
                running = {}
                event(event='scheduler_start', nodes=list(pending), workers=max_workers)
                with ThreadPoolExecutor(max_workers=max_workers) as pool:
                    while pending or running:
                        with state_lock:
                            ready = [i for i in pending if all(
                                dependency in archives for dependency in
                                nodes[i].get('dependencies', nodes[i]['sources']))]
                        for node_id in ready[:max_workers - len(running)]:
                            pending.remove(node_id)
                            event(event='dependency_ready', node=node_id,
                                  dependencies=nodes[node_id].get('dependencies', nodes[node_id]['sources']))
                            running[pool.submit(execute_node, node_id)] = node_id
                        if not running:
                            raise RuntimeError('Unresolved DAG dependencies: ' + ','.join(pending))
                        completed, _ = wait(tuple(running), return_when=FIRST_COMPLETED)
                        for future in completed:
                            parent = running.pop(future)
                            children = future.result()  # Node summary/archive is complete.
                            pending.extend(children)
                            event(event='dependencies_published', node=parent, children=children)
                event(event='scheduler_idle')
            finalizer_round += 1
            final_context = {'original_task': task, 'history': history('finalizer'),
                             'environment': execute.public_state(),
                             'finalizer_round': finalizer_round,
                             'finalizer_handoffs': deepcopy(finalizer_handoffs)}
            if finalizer_messages is None:
                finalizer_messages = [{'role': 'system', 'content': module.FINALIZER_PROMPT},
                                      {'role': 'user', 'content': FINALIZER_INIT_PROMPT},
                                      {'role': 'user', 'content': json.dumps(final_context)}]
            else:
                finalizer_messages.append({'role': 'user', 'content': json.dumps(final_context)})
            messages = finalizer_messages
            finalizer_tools = deepcopy([t for t in tools if t['function']['name'] in ('read_dag', 'spawn', 'observe', 'act')])
            for tool in finalizer_tools:
                if tool['function']['name'] == 'spawn':
                    tool['function']['parameters']['properties'].pop('answer', None)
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
                    if not execute.public_state().get('done', False):
                        messages.append({'role': 'user', 'content': 'The real task has not ended. Verify missing evidence through read_dag or spawn, then use observe and act to complete the real purchase. A text answer does not complete this task.'})
                        event(event='protocol_rejection', node='finalizer', reason='purchase_required')
                        continue
                    answer = reply.get('content')
                    if not isinstance(answer, str) or not answer.strip(): raise ValueError('Empty finalizer answer')
                    event(event='conclude', node='finalizer', round=finalizer_round, result=answer)
                    return answer
                mixed_control = len(calls) != 1 and any(c['function']['name'] in ('spawn', 'act') for c in calls)
                for call in calls:
                    name = call['function']['name']
                    if mixed_control:
                        result = {'error': 'Control actions must be called alone; no actions executed'}
                    elif name not in {t['function']['name'] for t in finalizer_tools}:
                        result = {'error': 'Only the advertised tools are available.'}
                    else:
                        try:
                            args = parse_arguments(call)
                            if not isinstance(args, dict):
                                raise ValueError('Tool arguments must be a JSON object')
                            if name == 'read_dag':
                                result = read_dag(args, archives, 'finalizer')
                            elif name in env_names:
                                result = execute.for_node('finalizer', name, args) if hasattr(execute, 'for_node') else execute(name, args)
                            else:
                                if finalizer_turns >= max_turns:
                                    raise ValueError('Finalizer review budget exhausted; cannot schedule work without a later review')
                                if set(args) != {'nodes'}:
                                    raise ValueError('spawn requires only nodes')
                                children = args['nodes']
                                if isinstance(children, list) and any(isinstance(c, dict) and not str(c.get('question', '')).strip() for c in children):
                                    raise ValueError('Finalizer follow-up nodes require a focused question')
                                stage = max(n['stage'] for n in nodes.values()) + 1
                                frontier = spawn_nodes(children, set(archives), stage)
                                assigned = [{k: deepcopy(nodes[i][k]) for k in ('id', 'question', 'sources')} for i in frontier]
                                handoff = {'round': finalizer_round, 'nodes': assigned}
                                finalizer_handoffs.append(handoff)
                                event(event='spawn', node='finalizer', round=finalizer_round,
                                      arguments={'nodes': assigned}, request_arguments=deepcopy(args))
                                result = {'ended': True, 'created': frontier, 'nodes': assigned}
                        except (TypeError, ValueError) as exc:
                            if getattr(execute, 'fatal', None) is not None:
                                raise
                            result = {'error': str(exc)}
                    output = {'observation_id': f'finalizer:{turn}:{call["id"]}', 'result': result}
                    messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output)})
                    event(event='observation', node='finalizer', round=finalizer_round, tool=name, output=output)
                    if name == 'act' and result.get('executed') and result.get('done'):
                        answer = json.dumps(result, ensure_ascii=False)
                        event(event='conclude', node='finalizer', round=finalizer_round, result=answer, termination='purchase')
                        return answer
                if frontier:
                    break
            else:
                event(event='turn_limit_reached', node='finalizer', limit=max_turns)
                reply = closing_reply(messages, 'finalizer')

                event(event='conclude', node='finalizer', round=finalizer_round, result=reply['content'], fallback=True)
                return reply['content']
    module.run = run
    return module


def run(task, complete, *, evidence=None, trace=None, max_nodes=12, max_turns=32, max_workers=4, max_model_calls=64, worker_turn_limit=30):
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
