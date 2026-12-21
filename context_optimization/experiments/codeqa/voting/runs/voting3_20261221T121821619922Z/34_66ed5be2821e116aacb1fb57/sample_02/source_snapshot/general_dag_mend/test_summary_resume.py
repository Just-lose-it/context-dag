import json
from copy import deepcopy
from threading import Event

import pytest

from context_optimization.general_dag_mend.checkpoint import load_checkpoint
from context_optimization.general_dag_mend import runtime
from context_optimization.general_dag_mend.findings import Findings
from context_optimization.general_dag_mend.test_question_handoff import action


def prompts():
    return dict(worker=runtime.WORKER_PROMPT, summary=runtime.SUMMARY_PROMPT,
                finalizer=runtime.FINALIZER_PROMPT, worker_init=runtime.WORKER_INIT_PROMPT,
                finalizer_init=runtime.FINALIZER_INIT_PROMPT)


def test_exposed_finding_grants_only_its_real_source_references():
    f = Findings()
    f.observe('A', 'A:0:a', 'repl', {'code': 'print(context)'}, 'source A')
    f.observe('B', 'B:0:b', 'repl', {'code': 'print(context)'}, 'source B')
    row = dict(observation='A fact', state='supported', evidence_refs=['A:0:a'])
    archived = f.archive('A', {'observations': [row]})
    f.expose('C', archived['observations'])
    assert f.visible_evidence['C'] == {'A:0:a'}
    assert f.archive('C', {'observations': [row]})['observations'][0]['evidence_refs'] == ['A:0:a']
    with pytest.raises(ValueError, match='evidence_refs'):
        f.validate_refs('C', ['B:0:b'])
    with pytest.raises(ValueError, match='evidence_refs'):
        f.validate_refs('C', ['invented'])


def test_invalid_summary_is_bounded_and_preserves_answer_and_trajectory():
    trace, turns, summary_attempts = [], {}, []
    env = runtime.function_tool('repl', 'Read source', {'code': {'type': 'string'}}, ['code'])
    module = runtime.build([env], lambda *_: {'output': 'source'})
    def complete(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            data = json.loads(messages[1]['content'])
            summary_attempts.append(data['node'])
            return {'content': json.dumps({'observations': [dict(observation='bad citation', state='supported', evidence_refs=['invented'])]})}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            child = next(n for n in json.loads(messages[-1]['content'])['history'] if n['node_id'] == 'B')
            assert child['answer'] == 'A qualified answer.'
            assert child['summarized_observation'] == {'observations': []}
            return {'content': 'done'}
        actor = json.loads(messages[2]['content'])['node']
        turn = turns.get(actor, 0); turns[actor] = turn + 1
        if actor == 'A':
            return action('spawn', {'nodes': [dict(question='What does the source establish?', sources=['A'])]})
        return action('repl', {'code': 'print(context[:20])'}) if turn == 0 else action('yield', {'answer': 'A qualified answer.'})
    assert module.run('task', complete, trace=trace) == 'done'
    assert summary_attempts == ['B', 'B']
    assert any(e['event'] == 'summary_without_source' and e['node'] == 'A' for e in trace)
    assert any(e['event'] == 'summary_fallback' and e['node'] == 'B' for e in trace)
    archived = next(e for e in trace if e['event'] == 'archive' and e['node'] == 'B')
    assert any(m['role'] == 'tool' for m in archived['trajectory'])


@pytest.mark.parametrize('reuse_recorded', [False, True])
def test_checkpoint_continues_pending_summary_and_children_without_replaying_completed_work(tmp_path, reuse_recorded):
    trace, turns, old_reads = [], {}, []
    sibling_summarizing = Event()
    env = runtime.function_tool('repl', 'Read source', {'code': {'type': 'string'}}, ['code'])
    module = runtime.build([env], lambda *_: old_reads.append(1) or {'output': 'original source'})
    def before(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            data = json.loads(messages[1]['content'])
            if data['node'] == 'B':
                assert sibling_summarizing.wait(5)
                raise RuntimeError('interrupted during B summary')
            if data['node'] == 'C':
                sibling_summarizing.set()
            ref = data['available_observation_ids'][0]
            return {'content': json.dumps({'observations': [dict(observation='Source fact', state='supported', evidence_refs=[ref])]})}
        actor = json.loads(messages[2]['content'])['node']
        turn = turns.get(actor, 0); turns[actor] = turn + 1
        if actor == 'A':
            return (action('repl', {'code': 'print(context[:10])'}) if turn == 0 else
                    action('spawn', {'nodes': [dict(question='What remains?', sources=['A']), dict(question='What is confirmed?', sources=['A'])]}))
        if actor == 'B':
            return action('spawn', {'answer': 'B answer retained.', 'nodes': [dict(question='What is the remaining detail?', sources=['B'])]})
        return action('yield', {'answer': 'C answer retained.'})
    with pytest.raises(RuntimeError, match='interrupted during B summary'):
        module.run('checkpoint task', before, trace=trace, max_workers=2)
    assert len(old_reads) == 1
    (tmp_path / 'task.json').write_text(json.dumps({'original_task': 'checkpoint task'}))
    (tmp_path / 'prompts.json').write_text(json.dumps(prompts()))
    saved = []
    if reuse_recorded:
        saved = [dict(call_index=7, messages=[dict(role='system', content=runtime.SUMMARY_PROMPT),
                                            dict(role='user', content=json.dumps({'node': 'B'}))],
                      reply=dict(content=json.dumps({'observations': [dict(observation='Source fact', state='supported', evidence_refs=['A:0:call'])]})))]
    (tmp_path / 'trajectory.json').write_text(json.dumps(dict(answer=None, finalizer_calls=0, model_calls=7, trace=trace, requests=saved)))
    state = load_checkpoint(tmp_path, 'checkpoint task', prompts())
    assert state['frontier'] == ['D']
    assert [p['node'] for p in state['pending_summaries']] == ['B']
    assert set(state['archives']) == {'A', 'C'}
    new_workers = []
    def no_old_tools(*_):
        raise AssertionError('No old tool call may be re-executed')
    def after(messages, tools):
        if messages[0]['content'] == runtime.SUMMARY_PROMPT:
            data = json.loads(messages[1]['content'])
            assert data['node'] in ('B', 'D')
            assert not (reuse_recorded and data['node'] == 'B')
            assert 'A:0:call' in data['available_observation_ids']
            return {'content': json.dumps({'observations': [dict(observation='Source fact', state='supported', evidence_refs=['A:0:call'])]})}
        if messages[0]['content'] == runtime.FINALIZER_PROMPT:
            history = json.loads(messages[-1]['content'])['history']
            assert {n['node_id'] for n in history} == set('ABCD')
            assert next(n for n in history if n['node_id'] == 'B')['answer'] == 'B answer retained.'
            return {'content': 'done'}
        actor = json.loads(messages[2]['content'])['node']
        new_workers.append(actor)
        assert actor == 'D'
        return action('yield', {'answer': 'D detail answered.'})
    joined_trace = deepcopy(trace)
    assert runtime.build([env], no_old_tools).run('checkpoint task', after, trace=joined_trace, checkpoint=state) == 'done'
    assert new_workers == ['D']
    assert any(e['event'] == 'summary_revalidated' for e in joined_trace) == reuse_recorded
