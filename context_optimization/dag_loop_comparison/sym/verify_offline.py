"""Exercise both full controllers with fake replies and real Docker evaluation.

This does not make model API calls. Its outputs are not experimental results.
"""
import argparse
import json
import os
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[3]))
from context_optimization.dag_loop_comparison.sym import runner
from context_optimization.handoff_study.common import client


class FakeClient:
    arm = None

    def __init__(self, key, config, out):
        self.calls = []
        self.step = 0

    def call(self, payload, label):
        self.step += 1
        names = {t['function']['name'] for t in payload.get('tools', [])}
        def tool(name, args=None):
            return {'content': None, 'tool_calls': [{'id': 'fake' + str(self.step), 'type': 'function',
                    'function': {'name': name, 'arguments': json.dumps(args or {})}}]}
        if payload['messages'][0]['content'] == runner.dag.SUMMARY_PROMPT:
            message = {'content': json.dumps({'status': 'incomplete', 'observation': 'Smoke only; no source edits.',
                       'unresolved': ['Original task remains unresolved'], 'evidence_ids': []})}
        elif not names:
            message = {'content': 'Controller smoke only. Original coding task remains unresolved.'}
        elif self.arm == 'loop':
            message = tool('execute_bash', {'command': 'pwd'}) if self.step == 1 else tool('finish')
        elif names == {'check_subgoal'}:
            message = tool('check_subgoal', {'complete': True, 'reason': 'pwd returned /testbed'})
        elif names == {'spawn', 'yield'}:
            message = tool('yield')
        elif self.step == 1:
            message = tool('set_subgoal', {'subgoal': 'Check working directory', 'reason': 'Controller smoke',
                                          'completion_condition': 'pwd returns /testbed'})
        else:
            message = tool('execute_bash', {'command': 'pwd'})
        self.calls.append({'label': label, 'model': 'DETERMINISTIC_FAKE_NO_API',
                           'usage': {'total_tokens': 0}, 'elapsed_seconds': 0})
        return {'message': message, 'finish_reason': 'tool_calls' if message.get('tool_calls') else 'stop'}


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--output', type=Path, required=True)
    args = p.parse_args()
    args.output.mkdir(parents=True, exist_ok=False)
    runner.verify_lock()
    original_client = client.Client
    key_name = runner.read(runner.HERE / 'protocol.json')['model']['api_key_env']
    original_key = os.environ.get(key_name)
    client.Client = FakeClient
    os.environ[key_name] = 'OFFLINE_FAKE_NOT_A_CREDENTIAL'
    results = []
    try:
        for arm in ('loop', 'general_dag'):
            FakeClient.arm = arm
            result = runner.run_arm('20_conan-io__conan-15121', arm, args.output / arm,
                                    runner.read(runner.HERE / 'protocol.json'))
            assert result['status'] == 'concluded', result['status']
            assert result['score']['status'] == 'scored'
            assert result['score']['failures'] == 1 and result['score']['regression_passed']
            assert result['environment_calls'] == 1
            results.append(result)
        assert results[1]['summary_api_calls'] == 1
        runner.write(args.output / 'SMOKE_ONLY.json', {'real_model_api_calls': 0,
                     'not_experimental_results': True, 'both_controllers_passed': True})
        print(json.dumps({'both_controllers_passed': True, 'real_model_api_calls': 0}))
    finally:
        client.Client = original_client
        if original_key is None:
            os.environ.pop(key_name, None)
        else:
            os.environ[key_name] = original_key


if __name__ == '__main__':
    main()
