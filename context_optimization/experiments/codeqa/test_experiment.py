"""Deterministic protocol, data isolation and prompt-preservation tests."""
from copy import deepcopy
import json
from pathlib import Path
import sys
import pytest
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from context_optimization.experiments.codeqa import experiment as e


def call(name, args=None):
    return {'content': None, 'tool_calls': [{'id': 't', 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args or {})}}]}


def test_exact_frozen_dag_prompts_and_two_original_records():
    manifest = e.verify_data(e.DATA)
    frozen = e.HERE / 'results'
    lock = e.read(frozen / 'prompt.lock.json')
    for name, expected in lock['prompt_sha256'].items():
        text = (frozen / 'prompts' / (name + '.txt')).read_text(encoding='utf-8')
        assert e.hashlib.sha256(text.encode()).hexdigest() == expected
    assert e.digest(frozen / 'source_snapshot/context_optimization/general_dag/runtime.py') == lock['original_dag_runtime_sha256']
    assert len(manifest['records']) >= 2
    assert [r['id'] for r in manifest['records'][:2]] == ['66f57379821e116aacb33b7a', '66fa788abb02136c067c6d75']
    assert (e.HERE / 'prompts/dag_worker.txt').read_text(encoding='utf-8') == e.dag.WORKER_PROMPT
    assert (e.HERE / 'prompts/dag_summary.txt').read_text(encoding='utf-8') == e.dag.SUMMARY_PROMPT
    assert (e.HERE / 'prompts/dag_finalizer.txt').read_text(encoding='utf-8') == e.dag.FINALIZER_PROMPT
    for record in manifest['records']:
        public = e.DATA / 'cases' / record['case'] / 'public'
        assert {p.name for p in public.iterdir()} == {'context.txt', 'question.json'}
        assert 'answer' not in e.read(public / 'question.json')
        assert record['id'] not in manifest['excluded_known_diagnostic_ids']


def test_original_experiment_lock_rejects_current_retrieval_runtime():
    # Keep the original experiment frozen rather than relabeling it as a new run.
    with pytest.raises(RuntimeError, match='Frozen prompt changed: dag_worker'):
        e.verify()


def test_loop_full_history_without_dag_or_summary_tools():
    seen = []
    def model(messages, tools):
        seen.append(deepcopy(messages))
        assert {t['function']['name'] for t in tools} == {'execute_bash', 'str_replace_editor'}
        return call('execute_bash', {'command': 'pwd'}) if len(seen) == 1 else {'content': '{"answer":"B","evidence":"observed"}'}
    result = e.policy('loop', 'same original task', model, lambda *_: {'stdout': '/testbed'}, e.read(e.HERE / 'config.json'))
    assert result['status'] == 'concluded' and result['summary_calls'] == 0
    assert result['model_calls'] == 2 and result['environment_calls'] == 1
    assert seen[1][:2] == seen[0]
    assert json.loads(seen[1][-1]['content']) == {'stdout': '/testbed'}


def test_dag_summary_counts_against_global_budget():
    config = e.read(e.HERE / 'config.json'); config['max_model_calls'] = 3
    seen = []
    def model(messages, tools):
        seen.append(messages)
        if len(seen) == 1:
            assert messages[0]['content'] == e.dag.WORKER_PROMPT
            return call('set_subgoal', {'subgoal': 'investigate', 'reason': 'evidence', 'completion_condition': 'observed'})
        if len(seen) == 2:
            return call('yield')
        assert messages[0]['content'] == e.dag.SUMMARY_PROMPT
        return {'content': json.dumps({'status': 'incomplete', 'observation': 'No evidence yet', 'unresolved': ['task'], 'evidence_ids': []})}
    result = e.policy('general_dag', 'task', model, lambda *_: {}, config)
    assert result['status'] == 'model_budget_exhausted'
    assert result['model_calls'] == 3 and result['summary_calls'] == 1


def test_environment_budget_stops_before_side_effect():
    config = e.read(e.HERE / 'config.json'); config['max_environment_calls'] = 1
    actions = []
    result = e.policy('loop', 'task', lambda *_: call('execute_bash', {'command': 'pwd'}),
                      lambda *a: actions.append(a), config)
    assert result['status'] == 'environment_budget_exhausted' and len(actions) == 1


def test_invalid_batch_has_no_partial_side_effect():
    reply = call('execute_bash', {'command': 'pwd'})
    reply['tool_calls'] += call('spawn')['tool_calls']
    actions = []
    result = e.policy('loop', 'task', lambda *_: reply, lambda *a: actions.append(a), e.read(e.HERE / 'config.json'))
    assert result['status'] == 'runtime_error' and not actions


def test_answer_parser_does_not_guess_from_rationale():
    assert e.parse_answer('{"answer":"C","evidence":"x"}') == 'C'
    assert e.parse_answer('```json\n{"answer":"D"}\n```') == 'D'
    assert e.parse_answer('B') == 'B'
    assert e.parse_answer('I think B, though C is possible') is None
    assert e.parse_answer('{"answer":"AB"}') is None


def test_auth_error_is_infrastructure_failure_not_wrong_answer():
    result = {'status': 'runtime_error', 'error': 'RuntimeError: HTTP 401', 'answer': None}
    score = e.score_outcome(result, 'A', [])
    assert score['correct'] is None and not score['evaluation_eligible']
    assert score['infrastructure_status'] == 'authentication_failed'
    assert score['successful_provider_responses'] == 0 and not score['usage_reported']
    budget = e.score_outcome({'status': 'model_budget_exhausted', 'error': None, 'answer': None}, 'A', [{}])
    assert budget['evaluation_eligible'] and budget['correct'] is False


def test_task_and_environment_tools_identical_between_arms():
    config = e.read(e.HERE / 'config.json')
    case = e.verify_data(e.DATA)['records'][0]['case']
    first = {}
    for arm in ('loop', 'general_dag'):
        def model(messages, tools):
            first[arm] = (messages, tools)
            raise e.BudgetEnd('preview')
        e.policy(arm, e.task_text(case), model, lambda *_: {}, config)
    assert first['loop'][0][1]['content'] == json.loads(first['general_dag'][0][1]['content'])['original_task']
    dag_env = [t for t in first['general_dag'][1] if t['function']['name'] in ('execute_bash', 'str_replace_editor')]
    assert dag_env == first['loop'][1]
