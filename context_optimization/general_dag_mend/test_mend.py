"""Offline state invariants and end-to-end worker/finalizer protocol tests."""
from copy import deepcopy
import json
import pytest

from .findings import Findings
from . import runtime
from .request_contract import decode_reply, work_schema


def record(ref, **changes):
    return dict(observation='A source-backed finding', kind='interpretation',
                state='supported', evidence_refs=[ref], depends_on=[], supersedes=None, **changes)


def summary(*rows):
    return dict(status='achieved', observations=list(rows), unresolved=[])


def store():
    f = Findings()
    f.observe('A', 'A:O1', 'read', {'path': 'source'}, {'text': 'original'})
    f.archive('A', summary(record('A:O1')))
    return f


def mend_args(**changes):
    return dict(item_id='A:S1', state='uncertain', reason='Missing necessary condition',
                evidence_refs=['A:O1'], **changes)


def test_ids_are_system_owned_and_summary_is_atomic():
    f = store()
    f.observe('B', 'B:O1', 'read', {}, 'result')
    bad = record('B:O1'); bad['item_id'] = 'invented'
    with pytest.raises(ValueError):
        f.archive('B', summary(record('B:O1'), bad))
    assert set(f.items) == {'A:S1'}
    archived = f.archive('B', summary(record('B:O1'), record('B:O1')))
    assert [r['item_id'] for r in archived['observations']] == ['B:S1', 'B:S2']


def test_chain_returns_original_evidence_and_keeps_withdrawn_text():
    f = store(); original = deepcopy(f.evidence)
    f.chain('B', ['A:S1'], {'A'})
    args = mend_args(); args['state'] = 'withdrawn'
    f.mend('B', args, {'A'})
    chain = f.chain('finalizer', ['A:S1'], {'A'})
    assert chain['items'][0]['state'] == 'withdrawn'
    assert chain['items'][0]['observation'] == 'A source-backed finding'
    assert chain['evidence'][0]['arguments'] == {'path': 'source'}
    assert f.evidence == original


def test_stale_write_needs_explicit_reread():
    f = store()
    for actor in ['B', 'C']:
        f.chain(actor, ['A:S1'], {'A'})
    f.mend('B', mend_args(), {'A'})
    assert f.mend('C', mend_args(), {'A'})['error'] == 'stale_finding'
    assert len(f.updates) == 1
    f.chain('C', ['A:S1'], {'A'})
    assert 'receipt' in f.mend('C', mend_args(), {'A'})


def test_dependency_invalidation_is_transitive_without_automatic_restore():
    f = store()
    for actor, parent in [('B', 'A:S1'), ('C', 'B:S1')]:
        f.chain(actor, [parent], set(f.items[k]['node_id'] for k in f.items))
        row = record('A:O1'); row['depends_on'] = [parent]
        f.archive(actor, summary(row))
    f.chain('finalizer', ['C:S1'], {'A', 'B', 'C'})
    result = f.mend('finalizer', mend_args(), {'A', 'B', 'C'})
    assert {i['item_id'] for i in result['affected_items']} == {'B:S1', 'C:S1'}
    args = mend_args(); args['state'] = 'supported'
    f.mend('finalizer', args, {'A', 'B', 'C'})
    assert f.items['C:S1']['state'] == 'uncertain'


def test_new_summary_replacement_requires_own_withdrawal():
    f = store(); f.chain('B', ['A:S1'], {'A'})
    row = record('A:O1'); row['supersedes'] = 'A:S1'
    with pytest.raises(ValueError):
        f.archive('B', summary(row))
    args = mend_args(); args['state'] = 'withdrawn'
    f.mend('B', args, {'A'})
    f.archive('B', summary(row))
    chain = f.chain('finalizer', ['A:S1'], {'A', 'B'})
    assert chain['replacements'] == [{'item_id': 'A:S1', 'replacement_id': 'B:S1'}]


def test_summary_replacement_cannot_require_predecessor():
    f = store(); f.chain('B', ['A:S1'], {'A'})
    args = mend_args(); args['state'] = 'withdrawn'
    f.mend('B', args, {'A'})
    row = record('A:O1'); row.update(supersedes='A:S1', depends_on=['A:S1'])
    with pytest.raises(ValueError, match='predecessor'):
        f.archive('B', summary(row))
    assert 'B:S1' not in f.items


def test_unsupported_dependency_cannot_be_restored_by_state_label():
    f = store(); f.chain('B', ['A:S1'], {'A'})
    row = record('A:O1'); row['depends_on'] = ['A:S1']
    f.archive('B', summary(row))
    f.chain('finalizer', ['B:S1'], {'A', 'B'})
    f.mend('finalizer', mend_args(), {'A', 'B'})
    args = mend_args(); args.update(item_id='B:S1', state='supported')
    with pytest.raises(ValueError, match='dependencies'):
        f.mend('finalizer', args, {'A', 'B'})


def test_existing_replacement_and_current_summary():
    f = store(); f.chain('B', ['A:S1'], {'A'})
    old = {'status': 'achieved', 'observations': [deepcopy(f.items['A:S1'])], 'unresolved': []}
    f.archive('B', summary(record('A:O1')))
    f.chain('finalizer', ['A:S1', 'B:S1'], {'A', 'B'})
    args = mend_args(replacement_id='B:S1'); args['state'] = 'withdrawn'
    f.mend('finalizer', args, {'A', 'B'})
    assert f.current_summary(old)['observations'][0]['state'] == 'withdrawn'
    assert old['observations'][0]['state'] == 'supported'
    assert f.items['B:S1']['supersedes'] == 'A:S1'


def test_replacement_cannot_depend_on_withdrawn_target():
    f = store(); f.chain('B', ['A:S1'], {'A'})
    row = record('A:O1'); row['depends_on'] = ['A:S1']
    f.archive('B', summary(row)); f.chain('finalizer', ['B:S1'], {'A', 'B'})
    args = mend_args(replacement_id='B:S1'); args['state'] = 'withdrawn'
    before = deepcopy(f.items)
    with pytest.raises(ValueError):
        f.mend('finalizer', args, {'A', 'B'})
    assert f.items == before and not f.updates


def test_summary_cannot_reference_unseen_evidence_or_future_findings():
    f = store()
    with pytest.raises(ValueError):
        f.archive('B', summary(record('A:O1')))
    f.chain('B', ['A:S1'], {'A'})
    row = record('A:O1'); row['depends_on'] = ['C:S1']
    with pytest.raises(ValueError):
        f.archive('B', summary(row))
    with pytest.raises(ValueError):
        f.chain('B', ['A:S1'], set())


def test_transport_rejects_mixed_mend():
    module = runtime.build([], lambda *_: None)
    tools = [t for t in module.TOOLS if t['function']['name'] != 'set_subgoal']
    import jsonschema
    value = dict(content='Review', actions=[dict(tool='mend', arguments=mend_args()),
                                          dict(tool='read_dag', arguments={})],
                 check_subgoal=dict(complete=False, reason='Reviewing'))
    jsonschema.validate(value, work_schema(tools))
    with pytest.raises(ValueError, match='alone'):
        decode_reply({'finish_reason': 'stop', 'message': {'content': json.dumps(value)}}, tools, 'call')


def test_worker_summary_finalizer_and_followup_end_to_end():
    trace = []
    env = runtime.function_tool('read', 'Read original source', {}, [])
    module = runtime.build([env], lambda *_: {'text': 'source'})
    worker_turns, final_turn = {}, 0
    observed = {}

    def call(name, args, check=False):
        response = {'content': 'Review evidence', 'tool_calls': [dict(id='call', type='function',
                    function=dict(name=name, arguments=json.dumps(args)))]}
        if check:
            response['_check_subgoal'] = dict(complete=True, reason='Evidence inspected')
        return response

    def complete(messages, tools):
        nonlocal final_turn
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            data = json.loads(messages[1]['content']); actor = data['node']
            row = record(observed[actor])
            if actor == 'B': row['supersedes'] = 'A:S1'
            return {'content': json.dumps(summary(row))}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            final_turn += 1
            if final_turn == 1:
                return call('spawn', {'nodes': [dict(assigned_scope='Check A:S1', sources=['A'])]})
            if final_turn == 2:
                current = json.loads(messages[-1]['content'])
                assert current['history'][0]['summarized_observation']['observations'][0]['state'] == 'withdrawn'
                return call('read_dag', {'item_ids': ['A:S1']})
            if final_turn == 3:
                result = json.loads(messages[-1]['content'])['result']
                assert result['replacements'][0]['replacement_id'] == 'B:S1'
                return call('mend', dict(item_id='B:S1', state='supported', reason='Reviewed', evidence_refs=[observed['B']]))
            return {'content': '{"answer":"A","evidence":"checked"}'}
        actor = json.loads(messages[2]['content'])['node']
        turn = worker_turns.get(actor, 0); worker_turns[actor] = turn + 1
        if turn == 0:
            return call('set_subgoal', dict(subgoal='Inspect source', reason='Check', completion_condition='Read source'))
        if turn == 1:
            return call('read', {}, True)
        if turn == 2:
            observed[actor] = json.loads(messages[-1]['content'])['observation_id']
            if actor == 'B':
                return call('mend', dict(item_id='A:S1', state='withdrawn', reason='Correction', evidence_refs=[observed['B']]), True)
        return call('yield', {}, True)

    assert json.loads(module.run('task', complete, trace=trace, max_nodes=2))['answer'] == 'A'
    assert len([e for e in trace if e['event'] == 'mend']) == 2
    assert not [e for e in trace if e['event'] in ('summary_error', 'tool_error')]


def test_prompt_examples_match_exposed_tools():
    import re
    from pathlib import Path
    import jsonschema
    text = Path(__file__).with_name('prompts_en.md').read_text(encoding='utf-8')
    specs = {t['function']['name']: t['function']['parameters'] for t in runtime.build([], lambda *_: None).TOOLS}
    assert 'verbose' not in text
    for block in re.findall(r'```json\s*(.*?)\s*```', text, re.S):
        value = json.loads(block)
        if 'tool' in value:
            jsonschema.validate(value['arguments'], specs[value['tool']])
        elif 'item_id' in value:
            jsonschema.validate(value, specs['mend'])
        elif 'item_ids' in value:
            jsonschema.validate(value, specs['read_dag'])


def test_organizational_summary_can_finish_without_source_findings():
    f = Findings()
    result = f.archive('A', {'status': 'achieved', 'observations': [], 'unresolved': ['Delegated reading remains pending']})
    assert result['observations'] == []


def test_control_receipt_is_not_original_evidence():
    f = store()
    with pytest.raises(ValueError, match='Invalid IDs'):
        f.archive('A2', summary(record('A2:spawn_receipt')))


def test_recovery_requires_exact_prefix_and_records_reused_usage(tmp_path):
    from .recovery import RecoveryClient
    source = tmp_path / 'old'
    out = tmp_path / 'new'
    (source / 'provider').mkdir(parents=True); out.mkdir()
    payload = {'model': 'test', 'messages': [{'role': 'user', 'content': 'original'}]}
    response = {'model': 'test', 'usage': {'total_tokens': 10},
                'choices': [{'finish_reason': 'stop', 'message': {'content': 'recorded'}}]}
    (source / 'provider/call_001.json').write_text(json.dumps({'request': payload, 'response': response}), encoding='utf-8')
    client = RecoveryClient('unused', {}, out, source)
    with pytest.raises(ValueError, match='differs'):
        client.call({'model': 'different'}, 'call_001')
    assert client.replayed == 0 and not client.calls
    assert client.call(payload, 'call_001')['message']['content'] == 'recorded'
    assert client.replayed == 1 and client.calls[0]['replayed_from']


def test_recovery_excludes_saved_response_rejected_by_decoder(tmp_path):
    from .recovery import RecoveryClient
    source = tmp_path / 'old'; out = tmp_path / 'new'
    (source / 'provider').mkdir(parents=True); out.mkdir()
    (source / 'provider/call_001.json').write_text('{}', encoding='utf-8')
    (source / 'trajectory.json').write_text(json.dumps({'requests': []}), encoding='utf-8')
    client = RecoveryClient('unused', {}, out, source)
    assert client.prefix == []
