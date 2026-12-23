"""Offline prompt preview ONLY. No API, credential, or WebShop initialization."""
import argparse
import json
from pathlib import Path
from types import SimpleNamespace
import sys
sys.path[:0] = [str(Path(__file__).resolve().parent), str(Path(__file__).resolve().parents[4])]
from adapter import HERE, PREFIXES, build_prompt, verify_upstream
from common import METHODS, load_config, budget_messages
from method_prompts import rlm_prompt, compiler_prompts
from action_protocol import tool_messages, tool_payload


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--task-type', choices=PREFIXES, default='webshop')
    parser.add_argument('--method', choices=METHODS, default='react')
    args = parser.parse_args()
    config = load_config()
    budget = SimpleNamespace(config=config, method=args.method, count=1, analysis_calls=0,
        budget_details={'root_rounds_remaining': config['rlm']['max_iterations'] - 1,
                        'planning_rounds_remaining': config['llmcompiler']['max_replans'] - 1})
    verify_upstream()
    observation = '[CURRENT OBSERVATION AND TASK PLACEHOLDER; NOT AN EXPERIMENT]'
    prompt, keys = build_prompt(args.task_type, observation, config)
    if args.method == 'rlm':
        prompt, _ = rlm_prompt(args.task_type, config)
    elif args.method == 'llmcompiler':
        plan, joinner, _ = compiler_prompts(args.task_type, config)
        prompt = 'PLANNER EXAMPLES\n' + plan + '\nJOINNER\n' + joinner
    print(json.dumps({'mode': 'offline_preview', 'examples': keys,
                      'same_task_and_action_protocol_for_react_and_voting': True}, ensure_ascii=False))
    if args.method in ('react', 'voting'):
        payload = tool_payload({'messages': tool_messages(prompt)})
        payload['messages'] = budget_messages(budget, payload['messages'])
        print(json.dumps(payload, ensure_ascii=False, indent=2))
    else:
        print(budget_messages(budget, [{'role': 'system', 'content': prompt}])[0]['content'])


if __name__ == '__main__':
    main()
