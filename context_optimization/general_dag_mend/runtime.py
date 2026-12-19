"""Question handoff DAG: current trajectory, archived summaries and explicit retrieval.

HiAgent-inspired memory organization; DAG scheduling is an experimental extension.
The runtime automatically requests a summary when a node ends. Summary requests
use the same recorded callback and global model budget as worker requests.
"""
from .response_utils import extract_final_json, extract_numeric_choice
from copy import deepcopy
from concurrent.futures import ThreadPoolExecutor
from functools import wraps
from threading import RLock
from time import perf_counter
import json
import hashlib
from .legacy_runtime import function_tool

from .findings import Findings

ROOT_TASK = 'Locate the source ranges needed for original_task and delegate their reading to focused nodes. This initial phase organizes the investigation; do not decide the answer here.'
TOOL_NOTE = 'Use repl to inspect the source string context with persistent Python variables.'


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
        function_tool('read_dag', 'Read summaries, selected node trajectories, or finding evidence chains. node_ids and item_ids are exclusive.',
                      {'node_ids': strings, 'item_ids': strings}, []),
        function_tool('mend', 'Correct one finding state with a reason and source evidence. Call alone.',
                      {'item_id': string, 'state': {'type': 'string', 'enum': ['supported', 'uncertain', 'withdrawn']},
                       'reason': string, 'evidence_refs': strings},
                      ['item_id', 'state', 'reason', 'evidence_refs']),
        function_tool('spawn', 'Delegate independent questions together in nodes; next-stage children execute concurrently. Give each child its own question and sources. Workers must answer their incoming question before handing off. Ends ordinary nodes; finalizer resumes after all children finish. Runtime assigns IDs.',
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
            raise ValueError('This coding adapter does not expose supplied evidence; use recorded trajectories.')
        trace = [] if trace is None else trace
        nodes = {'A': {'id': 'A', 'question': '', 'sources': [], 'stage': 0, 'status': 'pending'}}
        archives = {}
        findings = Findings()
        frontier = ['A']
        finalizer_handoffs = []
        finalizer_turns = 0
        finalizer_round = 0
        if checkpoint is not None:
            if checkpoint['original_task'] != task:
                raise ValueError('Checkpoint task differs from current task')
            nodes = deepcopy(checkpoint['nodes'])
            archives = deepcopy(checkpoint['archives'])
            frontier = list(checkpoint['frontier'])
            finalizer_handoffs = deepcopy(checkpoint['finalizer_handoffs'])
            finalizer_turns = checkpoint['finalizer_turns']
            finalizer_round = checkpoint['finalizer_round']
            for key in ('items', 'evidence', 'updates'):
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
                                 .replace('{max_nodes}', str(max_nodes))
                                 .replace('{initial_child_budget}', str(max_nodes - 1)))
        finalizer_messages = None
        env_names = {t['function']['name'] for t in env_tools}
        @synchronized
        def event(**data): trace.append(deepcopy(data))
        if type(max_model_calls) is not int or max_model_calls <= 0:
            raise ValueError('max_model_calls must be a positive integer')
        model_calls = 0
        requires_choice_json = 'answer (exactly one of A, B, C, D)' in task
        requires_numeric_choice = 'answer with exactly one number choice using only the choices provided' in task
        def valid_choice_answer(answer):
            return (extract_numeric_choice(answer) is not None if requires_numeric_choice
                    else extract_final_json(answer) is not None)
        def model_call(messages, available):
            nonlocal model_calls
            with state_lock:
                if model_calls >= max_model_calls:
                    event(event='model_budget_exhausted', model_calls=model_calls, limit=max_model_calls)
                    raise RuntimeError('model_budget_exhausted')
                model_calls += 1
            return complete(messages, available)
        def closing_reply(messages, node_id):
            instruction = ('Stop inspecting and answer your assigned question briefly from recorded evidence. '
                           'State missing evidence and uncertainty; do not propose another search or output tool arguments.')
            if node_id == 'finalizer':
                instruction = ('Stop investigating and return the final answer requested by original_task. '
                               'Choose the best-supported option despite remaining uncertainty; state limitations in evidence. '
                               'Do not output nodes or actions.')
                if requires_choice_json:
                    instruction += ' Return only a complete JSON object with answer (A, B, C, or D) and nonempty evidence.'
                elif requires_numeric_choice:
                    instruction = ('Stop investigating and return the final answer requested by original_task. '
                                   'Return exactly one number: 0, 1, 2, or 3. Do not include explanations or tool arguments.')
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
                                   'available_findings': [deepcopy(findings.items[i]) for i in findings.seen.get(node_id, {})],
                                   'finding_updates': findings.receipts(node_id)}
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
                if summary_reply.pop('_truncated', False):
                    event(event='truncated_response', node=node_id, purpose='node_summary')
                try:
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
                          if findings.owner(u['item_id']) in ids])}
            if selected is not None:
                result['trajectories'] = {i: trajectory_with_node_refs(available_archives[i]['trajectory']) for i in ids}
                for key, ev in findings.evidence.items():
                    if findings.owner(key) in ids:
                        findings.visible_evidence.setdefault(actor, set()).add(key)
            return result

        @synchronized
        def spawn_nodes(children, valid_sources, stage):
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
                nodes[child['id']] = {**deepcopy(child), 'stage': stage, 'status': 'pending'}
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
                stage_ids = set(nodes)
                # Siblings share prior-stage archives; wait for the whole stage before advancing.
                stage_archives = deepcopy(archives)
                def run_node(node_id):
                    spawned = []
                    inspection_results = set()
                    inspection_stopped = False
                    invalid_replies = 0
                    node = nodes[node_id]
                    with state_lock:
                        node['status'] = 'running'
                    context = {'node': node_id, 'original_task': task, 'question': node['question'],
                               'task': node['question'] or ROOT_TASK, 'sources': node['sources'],
                               'history': history(node_id, stage_archives)}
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
                        available = deepcopy(tools if not inspection_stopped else [t for t in tools if t['function']['name'] in
                            ({'spawn', 'yield'} if not node['question'] else {'yield'})])
                        if node['question']:
                            for tool in available:
                                if tool['function']['name'] == 'spawn':
                                    tool['function']['parameters']['required'] = ['answer', 'nodes']
                        allowed_names = {t['function']['name'] for t in available}
                        try:
                            reply = model_call(deepcopy(messages), available)
                        except ValueError as exc:
                            if str(exc) != 'Worker structured response did not complete':
                                raise
                            invalid_replies += 1
                            event(event='worker_reply_error', node=node_id, error=str(exc), actions_executed=False)
                            if invalid_replies >= 2:
                                close_and_archive('reply_limited')
                                break
                            messages.append({'role': 'user', 'content': 'Your last reply did not complete; no actions executed. Keep the next JSON short and complete. Answer from existing evidence and finish; do not repeat retrieval.'})
                            inspection_stopped = True
                            continue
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
                        control = {'spawn', 'yield', 'mend'}
                        if any(n in control for n in names) and len(calls) != 1:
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
                                elif name == 'mend':
                                    with state_lock:
                                        result = findings.mend(node_id, args, set(stage_archives))
                                    event(event='mend', node=node_id, arguments=args, result=result)
                                elif name in ('spawn', 'yield'):
                                    if not node['question'] and name == 'yield':
                                        raise ValueError('The root must spawn a concrete question for the next node before ending')
                                    answer = args.get('answer')
                                    if (node['question'] or name == 'yield') and (not isinstance(answer, str) or not answer.strip()):
                                        raise ValueError('Answer the incoming question explicitly before ending or handing off; state missing evidence if unresolved')
                                    children = args.get('nodes', [])
                                    if name == 'spawn':
                                        created = spawn_nodes(children, stage_ids, node['stage'] + 1)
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
                            repl_result = name == 'repl' and isinstance(result, dict) and isinstance(result.get('output'), str)
                            if name in env_names and execution_started and isinstance(result, dict) and ((result.get('stdout') and exit_code == 0) or no_match_search or repl_result):
                                inspected = {'output': result['output']} if repl_result else result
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
                workers = min(max_workers, len(frontier))
                event(event='stage_start', nodes=list(frontier), workers=workers)
                with ThreadPoolExecutor(max_workers=workers) as pool:
                    children_by_parent = list(pool.map(execute_node, frontier))
                event(event='stage_end', nodes=list(frontier))
                frontier = [child for children in children_by_parent for child in children]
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
            finalizer_tools = deepcopy([t for t in tools if t['function']['name'] in ('read_dag', 'spawn')])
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
                    answer = reply.get('content')
                    if (requires_choice_json or requires_numeric_choice) and not valid_choice_answer(answer):
                        event(event='invalid_final_answer', node='finalizer', round=finalizer_round, reason='missing_or_conflicting_choice_json')
                        correction = ('This is not a valid final answer. No tool actions were executed. '
                                      'Return exactly one number: 0, 1, 2, or 3, as original_task requests. '
                                      'Do not include explanations, nodes, or actions.' if requires_numeric_choice else
                                      'This is not a valid final answer. No tool actions were executed. Stop proposing searches and output only a complete JSON object with answer equal to A, B, C, or D and a nonempty evidence explanation. Choose the best-supported option from available evidence and state uncertainty; nodes/actions are not an answer.')
                        messages.append({'role': 'user', 'content': correction})
                        finalizer_tools = []
                        continue
                    if truncated and not valid_choice_answer(answer):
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
                    elif name not in {t['function']['name'] for t in finalizer_tools}:
                        result = {'error': 'Only the advertised tools are available; findings are read-only. If no tools remain, return the final answer.'}
                    else:
                        try:
                            args = parse_arguments(call)
                            if not isinstance(args, dict):
                                raise ValueError('Tool arguments must be a JSON object')
                            if name == 'read_dag':
                                result = read_dag(args, archives, 'finalizer')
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
                            result = {'error': str(exc)}
                    output = {'observation_id': f'finalizer:{turn}:{call["id"]}', 'result': result}
                    messages.append({'role': 'tool', 'tool_call_id': call['id'], 'content': json.dumps(output)})
                    event(event='observation', node='finalizer', round=finalizer_round, tool=name, output=output)
                if frontier:
                    break
            else:
                event(event='turn_limit_reached', node='finalizer', limit=max_turns)
                reply = closing_reply(messages, 'finalizer')
                if (requires_choice_json or requires_numeric_choice) and not valid_choice_answer(reply['content']):
                    raise ValueError('Finalizer fallback did not produce a valid choice answer')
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
