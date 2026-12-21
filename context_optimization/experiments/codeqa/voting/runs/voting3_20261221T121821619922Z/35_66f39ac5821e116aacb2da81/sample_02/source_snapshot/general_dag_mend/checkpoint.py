"""Restore a stopped stage from recorded runtime events, without model replay."""
from copy import deepcopy
import json
from pathlib import Path


def load_checkpoint(source, task, prompts):
    source = Path(source).resolve()
    if json.loads((source / 'task.json').read_text(encoding='utf-8'))['original_task'] != task:
        raise ValueError('Continuation task must match the recorded task')
    if json.loads((source / 'prompts.json').read_text(encoding='utf-8')) != prompts:
        raise ValueError('Continuation requires unchanged recorded prompts')
    data = json.loads((source / 'trajectory.json').read_text(encoding='utf-8'))
    if data.get('answer') is not None or data.get('finalizer_calls'):
        raise ValueError('This checkpoint loader resumes an unfinished stage before finalizer review')
    nodes = {'A': dict(id='A', question='', sources=[], stage=0, status='pending')}
    archives, items, evidence, calls, latest, exposed = {}, {}, {}, {}, {}, {}
    updates, finalizer_handoffs = [], []
    for event in data['trace']:
        kind, actor = event['event'], event.get('node')
        if kind == 'handoff':
            nodes[actor].update(question=event['question'], sources=event['sources'],
                                stage=event['stage'], status='running')
            exposed[actor] = [deepcopy(row) for memory in event['history']
                              for row in memory['summarized_observation']['observations']]
        elif kind == 'model_call':
            latest[actor] = deepcopy(event['messages']) + [dict(role='assistant', **deepcopy(event['response']))]
            for call in event['response'].get('tool_calls') or []:
                calls[call['id']] = call['function']
        elif kind == 'observation':
            output = event['output']
            call_id = output['observation_id'].split(':', 2)[-1]
            if actor in latest:
                latest[actor].append(dict(role='tool', tool_call_id=call_id, content=json.dumps(output)))
            if event['tool'] == 'repl':
                function = calls[call_id]
                ref = output['observation_id']
                evidence[ref] = dict(observation_id=ref, tool='repl',
                                     arguments=json.loads(function['arguments']), result=deepcopy(output['result']))
            elif event['tool'] == 'read_dag':
                result = output['result']
                exposed.setdefault(actor, []).extend(deepcopy(result.get('items', [])))
                exposed[actor].extend(deepcopy(row) for memory in result.get('summaries', [])
                                      for row in memory['summarized_observation']['observations'])
        elif kind == 'question_answer':
            nodes[actor]['answer'] = event['answer']
        elif kind == 'spawn':
            nodes[actor]['status'] = 'expanded'
            for child in event['arguments']['nodes']:
                if child['id'] in nodes:
                    raise ValueError('Duplicate checkpoint node ID')
                nodes[child['id']] = dict(**deepcopy(child), stage=nodes[actor]['stage'] + 1, status='pending')
        elif kind == 'yield':
            nodes[actor]['status'] = 'yielded'
        elif kind == 'summary':
            for row in event['summary']['observations']:
                items[row['item_id']] = deepcopy(row)
        elif kind == 'mend':
            receipt = deepcopy(event['result']['receipt'])
            items[receipt['item_id']]['state'] = receipt['state']
            updates.append(receipt)
        elif kind == 'archive':
            archives[actor] = dict(memory=deepcopy(event['memory']), trajectory=deepcopy(event['trajectory']))
    pending = []
    for actor, node in nodes.items():
        if actor in archives or node['status'] == 'pending':
            continue
        if node['status'] not in ('expanded', 'yielded') or not node.get('answer'):
            raise ValueError('Cannot resume a worker without a recorded terminal answer: ' + actor)
        prior_summaries = [request for request in data.get('requests', [])
                           if request['messages'][0]['content'] == prompts['summary']
                           and json.loads(request['messages'][1]['content'])['node'] == actor]
        candidate = (dict(reply=deepcopy(prior_summaries[-1]['reply']),
                          source_call=prior_summaries[-1]['call_index']) if prior_summaries else None)
        pending.append(dict(node=actor, messages=latest[actor], summary_candidate=candidate))
    if not pending:
        raise ValueError('No unfinished node summaries in checkpoint')
    frontier = [actor for actor, node in nodes.items() if node['status'] == 'pending']
    if len({nodes[actor]['stage'] for actor in frontier}) > 1:
        raise ValueError('Checkpoint has unfinished workers across different stages')
    visible = {actor: [ref for ref in evidence if ref.split(':', 1)[0] == actor] for actor in nodes}
    return dict(source=str(source), original_task=task, nodes=nodes, archives=archives,
                frontier=frontier,
                findings=dict(items=items, evidence=evidence, updates=updates,
                              visible_evidence=visible, seen={}),
                exposed_findings=exposed, pending_summaries=pending,
                finalizer_handoffs=finalizer_handoffs, finalizer_turns=0, finalizer_round=0,
                prior_model_calls=data['model_calls'], trace=deepcopy(data['trace']))
