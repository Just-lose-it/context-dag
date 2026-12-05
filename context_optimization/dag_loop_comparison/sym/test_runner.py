"""Protocol tests using deterministic callbacks; no network or credentials."""
from copy import deepcopy
import json
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from context_optimization.dag_loop_comparison.sym.runner import run_policy, HERE, read


def call(name, args=None):
    return {'content': None, 'tool_calls': [{'id': 'c1', 'type': 'function',
            'function': {'name': name, 'arguments': json.dumps(args or {})}}]}


def test_loop_retains_observation_and_never_exposes_dag_tools():
    seen = []
    def complete(messages, tools):
        seen.append(deepcopy(messages))
        assert {t['function']['name'] for t in tools} == {'execute_bash', 'str_replace_editor', 'finish'}
        return call('execute_bash', {'command': 'pwd'}) if len(seen) == 1 else call('finish')
    result = run_policy('loop', 'original task', complete, lambda *_: {'stdout': '/testbed'}, read(HERE / 'protocol.json'))
    assert result['status'] == 'concluded'
    assert result['model_calls'] == 2 and result['environment_calls'] == 1
    assert seen[1][:2] == seen[0]
    assert json.loads(seen[1][-1]['content']) == {'stdout': '/testbed'}


def test_loop_global_budget_stops_before_extra_side_effect():
    config = read(HERE / 'protocol.json')
    config['max_environment_calls'] = 1
    actions = []
    result = run_policy('loop', 'task', lambda *_: call('execute_bash', {'command': 'pwd'}),
                        lambda *a: actions.append(a), config)
    assert result['status'] == 'environment_budget_exhausted'
    assert len(actions) == 1


def test_dag_summary_and_finalizer_share_global_budget():
    config = read(HERE / 'protocol.json')
    config['max_model_calls'] = 3
    def complete(messages, tools):
        if len(messages) == 2:
            return call('set_subgoal', {'subgoal': 'inspect', 'reason': 'orient', 'completion_condition': 'observed'})
        if messages[-1]['role'] == 'tool':
            return call('yield')
        raise AssertionError('unexpected request')
    # Runtime requires evidence to claim achieved; an incomplete summary is valid.
    requests = []
    def scripted(messages, tools):
        requests.append(messages)
        if len(requests) == 3:
            return {'content': json.dumps({'status': 'incomplete', 'observation': 'No work', 'unresolved': ['task'], 'evidence_ids': []})}
        return complete(messages, tools)
    result = run_policy('general_dag', 'task', scripted, lambda *_: {}, config)
    assert result['status'] == 'model_budget_exhausted'
    assert result['model_calls'] == 3 and result['summary_api_calls'] == 1


def test_invalid_finish_batch_executes_nothing():
    reply = call('finish')
    reply['tool_calls'] += call('execute_bash', {'command': 'pwd'})['tool_calls']
    actions = []
    result = run_policy('loop', 'task', lambda *_: reply, lambda *a: actions.append(a), read(HERE / 'protocol.json'))
    assert result['status'] == 'runtime_error' and not actions
