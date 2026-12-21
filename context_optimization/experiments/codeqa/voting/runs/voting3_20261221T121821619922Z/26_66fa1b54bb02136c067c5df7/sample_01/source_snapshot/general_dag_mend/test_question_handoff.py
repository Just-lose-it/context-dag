import json
from pathlib import Path
from threading import Barrier, Lock
import pytest
from context_optimization.general_dag_mend import runtime
from context_optimization.general_dag_mend.findings import Findings
from context_optimization.general_dag_mend.request_contract import decode_reply, work_schema


def action(name, arguments):
    return {'content': 'Source checked', 'tool_calls': [dict(id='call', type='function', function=dict(name=name, arguments=json.dumps(arguments)))]}


def summarize(data):
    refs = [ref for ref in data['available_observation_ids'] if ref.startswith(data['node'] + ':')]
    observations = [dict(observation='The inspected source states the behavior.', state='supported', evidence_refs=[refs[0]])] if refs else []
    return dict(observations=observations)


def test_worker_transport_has_no_declaration_or_per_turn_check():
    tools = runtime.build([], lambda *_: None).TOOLS
    assert 'set_subgoal' not in {t['function']['name'] for t in tools}
    assert set(work_schema(tools)['properties']) == {'content', 'actions'}
    value = dict(content='Answer directly', actions=[dict(tool='yield', arguments={'answer': 'Checked.'})])
    reply = decode_reply(dict(finish_reason='stop', message=dict(content=json.dumps(value))), tools, 'call')
    assert '_check_subgoal' not in reply
    import jsonschema
    value['check_subgoal'] = {'complete': True, 'reason': 'obsolete'}
    with pytest.raises(jsonschema.ValidationError):
        decode_reply(dict(finish_reason='stop', message=dict(content=json.dumps(value))), tools, 'call')


@pytest.mark.parametrize('result_kind,expected_reads', [('same', 2), ('changed', 3), ('empty', 3), ('no_match_search', 2)])
def test_unchanged_inspection_stops_without_treating_new_or_empty_output_as_repeat(result_kind, expected_reads):
    turns, reads, trace = {}, [], []
    env = runtime.function_tool('execute_bash' if result_kind == 'no_match_search' else 'read', 'Read source', {}, [])
    def execute(name, args):
        reads.append(1)
        stdout = '' if result_kind in ('empty', 'no_match_search') else ('same source' if result_kind == 'same' else str(len(reads)))
        return {'stdout': stdout, 'exit_code': 1 if result_kind == 'no_match_search' else 0}
    module = runtime.build([env], execute)
    def complete(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            return {'content': 'done'}
        actor = json.loads(messages[2]['content'])['node']
        if actor == 'A':
            return action('spawn', {'nodes': [{'question': 'What is established?', 'sources': ['A']}]})
        turn = turns.get(actor, 0)
        turns[actor] = turn + 1
        if {t['function']['name'] for t in tools} == {'yield'}:
            assert result_kind in ('same', 'no_match_search') and len(reads) == 2
            return action('yield', {'answer': 'The same source was returned; the missing detail remains unknown.'})
        read_action = action('execute_bash', {'command': 'grep -n missing /testbed/input/context.txt'}) if result_kind == 'no_match_search' else action('read', {})
        return read_action if turn < 3 else action('yield', {'answer': 'Evidence checked.'})
    assert module.run('task', complete, trace=trace) == 'done'
    assert len(reads) == expected_reads
    assert len([e for e in trace if e['event'] == 'inspection_stopped']) == int(result_kind in ('same', 'no_match_search'))


@pytest.mark.parametrize('same_output,expected_reads', [(True, 2), (False, 3)])
def test_repl_repeat_guard_ignores_log_path_but_keeps_changed_outputs(same_output, expected_reads):
    reads, trace = [], []
    env = runtime.function_tool('repl', 'Read source', {'code': {'type': 'string'}}, ['code'])
    def execute(name, args):
        reads.append(args['code'])
        return dict(output='same source' if same_output else 'value ' + str(len(reads)),
                    raw_trajectory_ref='repl/B/exec_%03d.json' % len(reads))
    module = runtime.build([env], execute)
    def complete(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            return {'content': 'done'}
        node = json.loads(messages[2]['content'])['node']
        if node == 'A':
            return action('spawn', {'nodes': [dict(question='What does the source establish?', sources=['A'])]})
        if {t['function']['name'] for t in tools} == {'yield'} or len(reads) == 3:
            return action('yield', {'answer': 'Source inspected; missing details remain uncertain.'})
        return action('repl', {'code': 'print(context[:20])'})
    assert module.run('task', complete, trace=trace) == 'done'
    assert len(reads) == expected_reads
    assert sum(e['event'] == 'inspection_stopped' for e in trace) == int(same_output)


def test_question_followed_by_instructions_and_actor_specific_spawn_contract():
    import jsonschema
    module = runtime.build([], lambda *_: None)
    def complete(messages, tools):
        spawn = next(t['function']['parameters'] for t in tools if t['function']['name'] == 'spawn')
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            assert 'answer' not in spawn['properties']
            return {'content': 'done'}
        actor = json.loads(messages[2]['content'])['node']
        if actor == 'A':
            assert 'answer' not in spawn['required']
            return action('spawn', {'nodes': [
                dict(question='What does the source establish? Cite exact ranges.', sources=['A']),
                dict(question='What remains unknown？ Include evidence.', sources=['A'])]})
        assert 'answer' in spawn['required']
        with pytest.raises(jsonschema.ValidationError):
            jsonschema.validate({'nodes': [dict(question='What follows?', sources=[actor])]}, spawn)
        return action('yield', {'answer': 'Evidence inspected.'})
    assert module.run('task', complete) == 'done'
    original = next(t['function']['parameters'] for t in module.TOOLS if t['function']['name'] == 'spawn')
    assert 'answer' in original['properties'] and 'answer' not in original['required']


def test_bare_spawn_arguments_are_corrected_into_final_choice_without_creating_nodes():
    module, trace = runtime.build([], lambda *_: None), []
    final_turn = 0
    def complete(messages, tools):
        nonlocal final_turn
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            final_turn += 1
            if final_turn == 1:
                return {'content': '{"nodes":[{"question":"Search again?","sources":["A"]}]}'}
            assert tools == []
            return {'content': '{"answer":"C","evidence":"Best-supported choice; a detail remains unverified."}'}
        actor = json.loads(messages[2]['content'])['node']
        return action('spawn', {'nodes': [{'question': 'What is established?', 'sources': ['A']}]}) if actor == 'A' else action('yield', {'answer': 'Available evidence checked.'})
    result = module.run('Return a final JSON object with answer (exactly one of A, B, C, D) and evidence.', complete, trace=trace)
    assert json.loads(result)['answer'] == 'C'
    assert sum(e['event'] == 'invalid_final_answer' for e in trace) == 1
    assert sum(e['event'] == 'spawn' for e in trace) == 1


def test_truncated_worker_is_reprompted_to_finish_without_more_inspection():
    module, trace = runtime.build([], lambda *_: None), []
    child_turn = 0
    def complete(messages, tools):
        nonlocal child_turn
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            history = json.loads(messages[-1]['content'])['history']
            assert history[1]['question_answered'] is True
            return {'content': 'done'}
        actor = json.loads(messages[2]['content'])['node']
        if actor == 'A':
            return action('spawn', {'nodes': [{'question': 'What is established?', 'sources': ['A']}]})
        child_turn += 1
        if child_turn == 1:
            raise ValueError('Worker structured response did not complete')
        assert {t['function']['name'] for t in tools} == {'yield'}
        return action('yield', {'answer': 'The source is incomplete; this detail is unknown.'})
    assert module.run('task', complete, trace=trace) == 'done'
    assert sum(e['event'] == 'worker_reply_error' for e in trace) == 1


def test_turn_limit_closing_answer_is_archived_as_an_answer():
    env = runtime.function_tool('read', 'Read source', {}, [])
    module, trace = runtime.build([env], lambda *_: {'stdout': 'source', 'exit_code': 0}), []
    def complete(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            child = json.loads(messages[-1]['content'])['history'][1]
            assert child['question_answered'] and child['answer'] == 'Partial evidence; the rest remains unknown.'
            return {'content': 'done'}
        actor = json.loads(messages[2]['content'])['node']
        if actor == 'A':
            return action('spawn', {'nodes': [{'question': 'What is established?', 'sources': ['A']}]})
        return {'content': 'Partial evidence; the rest remains unknown.'} if not tools else action('read', {})
    assert module.run('task', complete, trace=trace, worker_turn_limit=1) == 'done'
    assert any(e['event'] == 'question_answer' and e.get('fallback') for e in trace)


def test_minimal_finding_and_mend_preserve_linked_evidence():
    f = Findings()
    f.observe('A', 'A:O1', 'read', {'path': 'source'}, {'text': 'original source'})
    row = dict(observation='The source establishes a partial result.', state='supported', evidence_refs=['A:O1'])
    summary = f.archive('A', dict(observations=[row]))
    assert set(summary) == {'observations'}
    assert set(summary['observations'][0]) == {'item_id', 'observation', 'state', 'evidence_refs'}
    f.chain('B', ['A:S1'], {'A'})
    f.mend('B', dict(item_id='A:S1', state='uncertain', reason='A condition is unverified.', evidence_refs=['A:O1']), {'A'})
    current = f.current_summary(summary)
    assert current['observations'][0]['state'] == 'uncertain'
    assert set(f.items['A:S1']) == {'item_id', 'observation', 'state', 'evidence_refs'}
    assert f.seen['B'] == {'A:S1'}
    source = f.chain('B', ['A:S1'], {'A'})['evidence'][0]
    assert source == dict(observation_id='A:O1', tool='read', arguments={'path': 'source'}, result={'text': 'original source'})
    assert f.chain('B', ['A:S1'], {'A'})['updates'][0]['reason'] == 'A condition is unverified.'
    with pytest.raises(ValueError, match='unique'):
        f.observe('A', 'A:O1', 'read', {}, 'overwrite')
    assert f.evidence['A:O1']['result'] == {'text': 'original source'}


@pytest.mark.parametrize('removed', ['subgoal', 'conclusion', 'status', 'unresolved'])
def test_removed_summary_fields_are_rejected(removed):
    with pytest.raises(ValueError, match='only observations'):
        Findings().archive('A', dict(observations=[], **{removed: 'old field'}))


@pytest.mark.parametrize('removed', ['kind', 'depends_on', 'supersedes', 'revision', 'node_id', 'item_id'])
def test_removed_finding_fields_and_model_assigned_id_are_rejected_atomically(removed):
    f = Findings()
    f.observe('A', 'A:O1', 'read', {}, 'source')
    row = dict(observation='A source-backed claim', state='supported', evidence_refs=['A:O1'])
    with pytest.raises(ValueError, match='requires only'):
        f.archive('A', {'observations': [row, dict(row, **{removed: 'not allowed'})]})
    assert not f.items


def test_mend_validates_evidence_and_does_not_accept_replacement_metadata():
    f = Findings()
    f.observe('A', 'A:O1', 'read', {}, 'source')
    row = dict(observation='A source-backed claim', state='supported', evidence_refs=['A:O1'])
    f.archive('A', {'observations': [row]})
    f.chain('B', ['A:S1'], {'A'})
    args = dict(item_id='A:S1', state='withdrawn', reason='Contradicted', evidence_refs=['invented'])
    with pytest.raises(ValueError, match='evidence_refs'):
        f.mend('B', args, {'A'})
    assert f.items['A:S1']['state'] == 'supported' and not f.updates
    args['evidence_refs'] = ['A:O1']
    with pytest.raises(ValueError, match='requires only'):
        f.mend('B', dict(args, replacement_id='A:S2'), {'A'})
    with pytest.raises(ValueError, match='available'):
        f.mend('C', args, {'A'})
    f.mend('B', args, {'A'})
    assert f.items['A:S1']['state'] == 'withdrawn'


def test_direct_questions_parallel_mend_summary_and_trajectory_end_to_end():
    gate, turns, trace = Barrier(3, timeout=5), {}, []
    env = runtime.function_tool('read', 'Read source', {'node': {'type': 'string'}}, ['node'])
    def execute(name, args):
        if args['node'] in 'BCD':
            gate.wait()
        return {'source': args['node'], 'text': 'original evidence'}
    module = runtime.build([env], execute)
    final_turn = 0
    def complete(messages, tools):
        nonlocal final_turn
        assert all(t['function']['name'] != 'set_subgoal' for t in tools)
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            assert {t['function']['name'] for t in tools} == {'read_dag', 'spawn'}
            final_turn += 1
            if final_turn == 1:
                history = json.loads(messages[-1]['content'])['history']
                assert {h['node_id'] for h in history} == set('ABCDE')
                assert history[0]['summarized_observation']['observations'][0]['state'] == 'uncertain'
                assert all(set(h['summarized_observation']) == {'observations'} for h in history)
                assert all(set(h) == {'node_id','stage','question','answer','question_answered','summarized_observation','trajectory_ref'} for h in history)
                assert all(set(o) == {'item_id','observation','state','evidence_refs'} for h in history for o in h['summarized_observation']['observations'])
                assert all(h['question_answered'] for h in history if h['node_id'] != 'A')
                return action('read_dag', {'node_ids': ['B']})
            if final_turn == 2:
                result = json.loads(messages[-1]['content'])['result']
                assert any(m['role'] == 'tool' and 'original evidence' in m['content'] for m in result['trajectories']['B'])
                return action('read_dag', {'item_ids': ['A:S1']})
            result = json.loads(messages[-1]['content'])['result']
            assert result['updates'] and result['evidence']
            return {'content': '{"answer":"A","evidence":"direct question smoke"}'}
        context = json.loads(messages[2]['content']);actor = context['node']
        turn = turns.get(actor, 0);turns[actor] = turn + 1
        assert 'current_subgoal' not in context and 'subgoal' not in context
        assert context['task'] == (context['question'] or runtime.ROOT_TASK)
        if actor == 'A':
            if turn == 0:
                return action('read', {'node': actor})
            return action('spawn', {'nodes': [dict(question=f'What does source {n} establish?', sources=['A']) for n in 'BCD']})
        if actor in 'BCD' and turn == 0:
            assert [h['node_id'] for h in context['history']] == ['A']
            gate.wait()
            return action('read', {'node': actor})
        if actor == 'B' and turn == 1:
            ref = json.loads(messages[-1]['content'])['observation_id']
            return action('mend', dict(item_id='A:S1', state='uncertain', reason='Missing condition', evidence_refs=[ref]))
        if actor == 'B':
            return action('spawn', {'answer': 'Source B checked.', 'nodes': [dict(question='What follows from B, C and D together?', sources=list('BCD'))]})
        if actor == 'E':
            assert {h['node_id'] for h in context['history']} == set('ABCD')
            assert all(h['answer'] for h in context['history'] if h['node_id'] != 'A')
        return action('yield', {'answer': f'Source {actor} checked.'})
    module.run('task', complete, trace=trace, max_nodes=5, max_workers=3)
    assert not [e for e in trace if e['event'] in ('tool_error', 'summary_error', 'completion_check')]
    assert len([e for e in trace if e['event'] == 'mend']) == 1
    assert [e['workers'] for e in trace if e['event'] == 'stage_start'] == [1, 3, 1]
    starts = {e['node']: e['time'] for e in trace if e['event'] == 'worker_start'}
    ends = {e['node']: e['time'] for e in trace if e['event'] == 'worker_end'}
    assert max(starts[n] for n in 'BCD') < min(ends[n] for n in 'BCD')
    assert starts['E'] >= max(ends[n] for n in 'BCD')


@pytest.mark.parametrize('mixed_names', [('spawn', 'yield'), ('spawn', 'read'), ('yield', 'read'), ('mend', 'read')])
def test_mixed_control_rejection_recovers_without_progress_checks(mixed_names):
    trace, turns, executed = [], {}, []
    env = runtime.function_tool('read', 'Read source', {}, [])
    module = runtime.build([env], lambda *args: executed.append(args))
    children = [dict(question=f'What is source {n}?', sources=['A']) for n in 'BC']
    args = {'spawn': {'nodes': children}, 'yield': {'answer': 'Premature'}, 'read': {}, 'mend': {'item_id': 'A:S1', 'state': 'uncertain', 'reason': 'Not executed', 'evidence_refs': []}}
    value = dict(content='Mixed batch', actions=[dict(tool=n, arguments=args[n]) for n in mixed_names])
    reply = decode_reply(dict(finish_reason='stop', message=dict(content=json.dumps(value))), module.TOOLS, 'bad')
    def complete(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            return {'content': '{"answer":"A","evidence":"corrected"}'}
        actor = json.loads(messages[2]['content'])['node'];turn = turns.get(actor, 0);turns[actor] = turn + 1
        if actor == 'A':
            if turn == 0:
                return reply
            assert 'No actions from the rejected batch were executed' in messages[-1]['content']
            return action('spawn', {'nodes': children})
        return action('yield', {'answer': f'Source {actor} checked.'})
    module.run('task', complete, trace=trace, max_nodes=3)
    assert not executed
    assert len([e for e in trace if e['event'] == 'protocol_rejection']) == 1
    assert len([e for e in trace if e['event'] == 'spawn']) == 1


@pytest.mark.parametrize('ending', ['yield', 'spawn'])
def test_incoming_question_still_requires_answer(ending):
    turns, trace = {}, []
    module = runtime.build([], lambda *_: None)
    def complete(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            return {'content': '{"answer":"A","evidence":"answered"}'}
        actor=json.loads(messages[2]['content'])['node'];turn=turns.get(actor,0);turns[actor]=turn+1
        if actor=='A':
            return action('spawn',{'nodes':[dict(question='What is B?',sources=['A'])]})
        args={} if ending=='yield' else {'nodes':[dict(question='What is C?',sources=['B'])]}
        if actor=='B' and turn==0:
            return action(ending,args)
        if actor=='B':
            assert 'Answer the incoming question' in json.loads(messages[-1]['content'])['result']['message']
            args['answer']='B checked.'
            return action(ending,args)
        return action('yield',{'answer':'C checked.'})
    module.run('task',complete,trace=trace,max_nodes=3)
    assert len([e for e in trace if e['event']=='tool_error'])==1


def test_parallel_budget_is_global():
    gate, lock, calls = Barrier(3, timeout=5), Lock(), []
    module=runtime.build([],lambda *_:None)
    def complete(messages,tools):
        with lock:calls.append(1)
        if messages[0]['content']==runtime.SUMMARY_PROMPT:
            return {'content':json.dumps(summarize(json.loads(messages[1]['content'])))}
        actor=json.loads(messages[2]['content'])['node']
        if actor=='A':return action('spawn',{'nodes':[dict(question=f'What is {n}?',sources=['A']) for n in 'BCD']})
        gate.wait()
        return action('yield',{'answer':actor+' checked.'})
    with pytest.raises(RuntimeError,match='model_budget_exhausted'):
        module.run('task',complete,max_nodes=4,max_workers=3,max_model_calls=4)
    assert len(calls)==4


def test_all_prompt_examples_follow_current_schema():
    import jsonschema
    from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import repl_tool
    specs={t['function']['name']:t['function']['parameters'] for t in runtime.build([repl_tool()],lambda *_:None).TOOLS}
    text=Path(runtime.__file__).with_name('prompts_en.md').read_text(encoding='utf-8')
    assert all(name not in text for name in ['subgoal', '"conclusion"', '"status"', '"unresolved"', '"kind"', 'depends_on', 'supersedes', 'replacement_id', 'revision'])
    parallel_examples = 0
    for line in text.splitlines():
        if not line.startswith('{"'):continue
        value=json.loads(line)
        for entry in value.get('actions', [value] if value.get('tool') else []):
            jsonschema.validate(entry['arguments'],specs[entry['tool']])
            if entry['tool']=='spawn':
                children = entry['arguments']['nodes']
                assert all(n['question'].endswith('?') for n in children)
                parallel_examples += len(children)>1
        if 'nodes' in value:
            jsonschema.validate(value,specs['spawn'])
            assert all(n['question'].endswith('?') for n in value['nodes'])
            parallel_examples += len(value['nodes'])>1
        if 'item_id' in value:jsonschema.validate(value,specs['mend'])
        if 'observations' in value:
            f=Findings()
            for row in value['observations']:
                for ref in row['evidence_refs']:
                    f.observe(ref.split(':')[0],ref,'read',{},'source')
            f.archive(value['observations'][0]['evidence_refs'][0].split(':')[0],value)
        if 'question' in value:jsonschema.validate(value,specs['spawn']['properties']['nodes']['items'])
    assert parallel_examples >= 3


def test_rlm_numeric_answer_protocol_rejects_explanations_and_preserves_final_choice():
    from context_optimization.general_dag_mend.response_utils import extract_numeric_choice
    assert extract_numeric_choice(' 2\n') == '2'
    for text in ['C', 'Answer: 2', '2 because', '{"answer":2}', '4', '12', '']:
        assert extract_numeric_choice(text) is None
    module, trace = runtime.build([], lambda *_: None), []
    final_turn = 0
    def complete(messages, tools):
        nonlocal final_turn
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            final_turn += 1
            if final_turn == 1:
                return {'content': '2 because the source establishes it.'}
            assert tools == [] and 'Return exactly one number' in messages[-1]['content']
            return {'content': '2'}
        actor = json.loads(messages[2]['content'])['node']
        return (action('spawn', {'nodes': [{'question': 'What does the source establish?', 'sources': ['A']}]})
                if actor == 'A' else action('yield', {'answer': 'The source establishes the behavior.'}))
    task = 'Based on the stored context answer with exactly one number choice using only the choices provided: 0, 1, 2, 3.'
    assert module.run(task, complete, trace=trace) == '2'
    assert sum(e['event'] == 'invalid_final_answer' for e in trace) == 1


def test_finalizer_cannot_change_finding_state_even_if_it_calls_mend():
    trace, turns = [], {}
    final_turn = 0
    env = runtime.function_tool('read', 'Read source', {}, [])
    module = runtime.build([env], lambda *_: {'text': 'original evidence'})

    def complete(messages, tools):
        nonlocal final_turn
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            return {'content': json.dumps(summarize(json.loads(messages[1]['content'])))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            assert {t['function']['name'] for t in tools} == {'read_dag', 'spawn'}
            final_turn += 1
            if final_turn == 1:
                history = json.loads(messages[-1]['content'])['history']
                ref = history[0]['summarized_observation']['observations'][0]['evidence_refs'][0]
                return action('mend', dict(item_id='A:S1', state='withdrawn', reason='Forbidden finalizer edit', evidence_refs=[ref]))
            result = json.loads(messages[-1]['content'])['result']
            if final_turn == 2:
                assert 'read-only' in result['error']
                return action('read_dag', {'item_ids': ['A:S1']})
            assert result['items'][0]['state'] == 'supported' and result['updates'] == []
            return {'content': '{"answer":"A","evidence":"node findings preserved"}'}
        actor = json.loads(messages[2]['content'])['node']
        turn = turns.get(actor, 0)
        turns[actor] = turn + 1
        if actor == 'A':
            if turn == 0:
                return action('read', {})
            return action('spawn', {'nodes': [dict(question='What is B?', sources=['A']), dict(question='What is C?', sources=['A'])]})
        assert 'mend' in {t['function']['name'] for t in tools}
        return action('yield', {'answer': actor + ' checked.'})

    module.run('task', complete, trace=trace, max_nodes=3)
    assert not [e for e in trace if e['event'] == 'mend']


def test_parallel_client_records_all_overlapping_requests(tmp_path, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor
    from threading import Barrier
    from context_optimization.experiments.codeqa.question_dag.client import Client
    gate = Barrier(3, timeout=5)

    class Response:
        def __enter__(self):
            return self
        def __exit__(self, *_):
            return False
        def read(self):
            return json.dumps({'model': 'mock', 'usage': {'total_tokens': 1}, 'choices': [{'finish_reason': 'stop', 'message': {'content': 'ok'}}]}).encode()

    class Opener:
        def open(self, *args, **kwargs):
            gate.wait()
            return Response()

    monkeypatch.setattr('urllib.request.build_opener', lambda *_: Opener())
    client = Client('unused', {'base_url': 'https://llmapi.paratera.com/v1'}, tmp_path)
    with ThreadPoolExecutor(max_workers=3) as pool:
        list(pool.map(lambda index: client.call({'model': 'mock'}, f'call_{index:03d}'), range(1, 4)))
    assert len(list(tmp_path.glob('call_*.json'))) == 3
    assert [r['label'] for r in json.loads((tmp_path / 'usage.json').read_text(encoding='utf-8'))] == ['call_001', 'call_002', 'call_003']
    records = [json.loads(p.read_text(encoding='utf-8')) for p in tmp_path.glob('call_*.json')]
    assert max(r['request_started'] for r in records) < min(r['request_ended'] for r in records)

