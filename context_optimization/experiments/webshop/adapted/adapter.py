"""Isolated WebShop ReAct/step-voting adapters. Importing performs no I/O."""
from common import SharedClient, run_session
from copy import deepcopy
from pathlib import Path
import hashlib
import json
import re
import time
import urllib.request
from action_protocol import INSTRUCTION, tool_messages, tool_payload, decode_tool_response
from upstream_voting import select as upstream_select

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
PROMPTS = ROOT / 'task_examples.json'
PREFIXES = {'webshop': 'webshop'}


class BudgetExceeded(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError('API redirects are disabled')


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def build_prompt(task_type, initial_observation, config):
    if config['examples_per_task'] != 1 or config['example_indices'] != [0]:
        raise ValueError('The shared WebShop source example 0 is required')
    from common import examples
    source = examples(task_type, config)
    data, keys = dict(source), [key for key, _ in source]
    # Keep every source turn and fact; the client renders them as tool messages.
    prompt = (INSTRUCTION + '\n'
              + ''.join(f'\n[Example {i + 1}]\n' + data[key] for i, key in enumerate(keys))
              + '\n[Current task]\n'
              + initial_observation + '\n>')
    return prompt, keys


class ModelClient(SharedClient):
    """Same transport/budgets, with structured action output for ReAct/Voting."""
    def payload(self, prompt, stop=None):
        if self.method not in ('react', 'voting'):
            return super().payload(prompt, stop)
        return tool_payload(super().payload(tool_messages(prompt)))

    def decode_response(self, value):
        if self.method not in ('react', 'voting'):
            return super().decode_response(value)
        return decode_tool_response(value)

    def __call__(self, prompt):
        if self.method not in ('react', 'voting'):
            return super().__call__(prompt)
        return self.request(prompt)


def select_step(complete, history, method, config):
    if method not in ('react', 'voting'):
        raise ValueError(method)
    k = config[method]['k']
    if (method == 'react' and k != 1) or k < 1:
        raise ValueError('Invalid sampling configuration')
    # The original WebShop driver bypasses action_selection for k=1.
    actions = [complete(history) for _ in range(k)]
    if any(not action for action in actions):
        raise ValueError('Empty candidate; environment unchanged')
    if method == 'react' or k == 1:
        action = actions[0].strip()
        return {'action': action, 'thought_suffix': ''}, {
            'initial_candidates': actions, 'selected': action,
            'selection_implementation': 'single_sample_no_selection'}
    return upstream_select(actions, history, complete)


def run_episode(env, complete, method, task_type, observation, config, output):
    def decide(history, selected_type, index):
        prompt, _ = build_prompt(selected_type, observation, config)
        prefix = prompt[:-len(observation + '\n>')]
        return select_step(complete, prefix + history, method, config)
    return run_session(env, decide, complete, method, task_type, observation, config, output)


def verify_upstream():
    manifest = json.loads((ROOT / 'sources.json').read_text(encoding='utf-8'))
    source = ROOT / 'upstream/WebShop.ipynb'
    if hashlib.sha256(source.read_bytes()).hexdigest() != manifest['webshop_environment']['notebook_sha256']:
        raise ValueError('WebShop source changed')
    return True
