"""Shared WebShop input, transport, budgets, scoring and failure policy for ALL arms."""
from copy import deepcopy
from pathlib import Path
from threading import Lock
import hashlib
import json
import re
import time
import urllib.request

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
METHODS = ('react', 'voting', 'rlm', 'llmcompiler')
PREFIXES = {'webshop': 'webshop'}
PROMPTS = ROOT / 'task_examples.json'


class BudgetExceeded(RuntimeError):
    pass


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        raise RuntimeError('API redirects are disabled')


def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def load_config():
    config = json.loads((HERE / 'config.json').read_text(encoding='utf-8'))
    if config['examples_per_task'] != 1 or config['example_indices'] != [0]:
        raise ValueError('The shared WebShop source example 0 is required')
    if config['network_retries'] != 0:
        raise ValueError('Network retries must remain disabled')
    if config['rlm']['max_depth'] != 1:
        raise ValueError('Pinned RLM backend implements the frozen depth=1 configuration')
    for name in ('react', 'rlm', 'llmcompiler'):
        for key in ('temperature', 'top_p'):
            if config[name][key] != config['sampling'][key]:
                raise ValueError(f'Non-mechanism sampling mismatch: {name}.{key}')
    return config


def examples(task_type, config):
    if config['examples_per_task'] != 1 or config['example_indices'] != [0]:
        raise ValueError('The shared WebShop source example 0 is required')
    data = json.loads(PROMPTS.read_text(encoding='utf-8'))
    keys = [f'{PREFIXES[task_type]}_{i}' for i in config['example_indices']]
    return [(key, re.sub(r'^Action: think\[(.*)\]$', r'> think: \1', data[key], flags=re.M).replace('Action: ', '> ').replace('Observation: ', '')) for key in keys]


def normalize_action(text):
    if not isinstance(text, str) or not text.strip():
        raise ValueError('Empty action')
    line = text.strip().splitlines()[0].strip()
    if line.startswith('>'):
        line = line[1:].strip()
    if not line:
        raise ValueError('Empty action')
    return line


def response_usage(value):
    usage = value.get('usage') if isinstance(value, dict) else None
    return usage if isinstance(usage, dict) else {}


def response_feedback(messages, value, error):
    try:
        message = value['choices'][0]['message']
        raw = message.get('content')
        if message.get('tool_calls') or not isinstance(raw, str):
            raw = json.dumps(message, ensure_ascii=False)
    except (KeyError, IndexError, TypeError, AttributeError):
        raw = json.dumps(value, ensure_ascii=False)
    return deepcopy(messages) + [{'role': 'user', 'content': json.dumps({
        'error': 'invalid_response', 'message': getattr(error, 'message', str(error))
        + '. Return a complete response in the requested format.',
        'previous_response': raw, 'action_executed': False}, ensure_ascii=False)}]


def budget_messages(client, messages, role='decision', request_number=None):
    """One dispatch-time budget paragraph, shared by all WebShop adapters."""
    config, method = client.config, client.method
    messages = deepcopy(messages)
    for message in messages:
        if message['role'] == 'system' and re.search(r'(?m)^Budget status: ', message['content']):
            message['content'] = re.sub(r'(?m)^Budget status: [^\n]*(?:\n|$)', '', message['content']).rstrip()
    context = {}
    if method == 'dag':
        for message in messages[1:4]:
            try:
                value = json.loads(message.get('content') or '')
            except (TypeError, ValueError):
                continue
            if isinstance(value, dict) and any(k in value for k in ('node', 'finalizer_round', 'purpose')):
                context = value
                break
    if role == 'rlm_submodel' or context.get('purpose') == 'node_summary':
        return messages
    world = getattr(client, 'world', None)
    if world is not None:
        with world.lock:
            real = world.calls
            environment = real + world.exploration_calls + world.replay_calls
    else:
        real = environment = getattr(client, 'environment_calls', 0)
    detail = getattr(client, 'budget_details', {})
    other = []
    if method == 'voting':
        other += [f"candidates/decision {config['voting']['k']}",
                  f"no-progress patience remaining {detail.get('patience_remaining', 5)}/5"]
    if method in ('rlm', 'llmcompiler'):
        from branch_support.session import RESOURCE_LIMIT
        other += [f"analysis calls remaining {max(0, config['max_analysis_calls'] - client.analysis_calls)}/{config['max_analysis_calls']}",
                  f'parallel model calls/private copies at most {RESOURCE_LIMIT}']
    if method == 'rlm':
        other += [f"root regular rounds remaining in this completion {detail.get('root_rounds_remaining', config['rlm']['max_iterations'])}/{config['rlm']['max_iterations']} (native fallback may follow)",
                  f"recursion depth at most {config['rlm']['max_depth']}",
                  f"REPL execution timeout {config['repl_timeout_seconds']}s and returned output at most {config['output_limit_characters']} characters"]
    if method == 'llmcompiler':
        other += [f"planning rounds remaining in the current planning run {detail.get('planning_rounds_remaining', config['llmcompiler']['max_replans'])}/{config['llmcompiler']['max_replans']}"]
    if method == 'dag':
        graph = config['dag']
        other += [f"new nodes remaining {world.budget_nodes_remaining()}/{graph['max_nodes']} total nodes",
                  f"parallel workers at most {graph['max_workers']}"]
        limit = graph['finalizer_turn_limit'] if 'finalizer_round' in context else min(graph['worker_turn_limit'], graph['finalizer_turn_limit'])
        turns = sum(m['role'] == 'assistant' for m in messages) + 1
        other += [f'current node regular rounds remaining {max(0, limit - turns)}/{limit} (one native closing response may follow)']
        other += [f"worker/finalizer regular round limits {graph['worker_turn_limit']}/{graph['finalizer_turn_limit']}"]
    paragraph = (
        f"Budget status: model calls remaining {max(0, config['max_model_calls'] - (client.count if request_number is None else request_number))}/{config['max_model_calls']} "
        f"(this request counted; all roles share the total); environment steps remaining {max(0, config['max_environment_calls'] - environment)}/{config['max_environment_calls']} "
        f"(real actions + private exploration + replay); real actions remaining {max(0, config['max_decisions'] - real)}/{config['max_decisions']}; "
        + ('other limits: ' + ', '.join(other) + '; ' if other else '')
        + f"response output at most {config['max_tokens']} tokens, API timeout {config['timeout_seconds']}s, retries {config['network_retries']}, no episode token cap. "
        'These are shared remaining counts at dispatch; parallel work also consumes them.'
    )
    if messages and messages[0]['role'] == 'system':
        messages[0]['content'] += '\n\n' + paragraph
    else:
        messages.insert(0, {'role': 'system', 'content': paragraph})
    return messages


class SharedClient:
    def __init__(self, config, method, key, output, opener=None):
        if method not in METHODS:
            raise ValueError(method)
        if config['base_url'] != 'https://llmapi.paratera.com/v1':
            raise ValueError('Unexpected endpoint')
        if not key:
            raise ValueError('Missing API credential')
        self.config, self.method, self.key, self.output = config, method, key, Path(output)
        self.opener = opener or urllib.request.build_opener(NoRedirect)
        self.count, self.analysis_calls, self.records = 0, 0, []
        self.fatal = None
        self.lock = Lock()

    def check(self):
        if self.fatal is not None:
            if self.method in ('react', 'voting'):
                raise self.fatal
            raise RuntimeError('Earlier method infrastructure/model failure') from self.fatal

    def payload(self, prompt, stop=None):
        messages = [{'role': 'user', 'content': prompt}] if isinstance(prompt, str) else deepcopy(prompt)
        value = {key: deepcopy(self.config[key]) for key in ('model', 'thinking', 'max_tokens')}
        # Multiple stochastic candidates are Voting's mechanism, not shared defaults.
        value.update({key: self.config[self.method][key] for key in ('temperature', 'top_p')})
        value['messages'] = messages
        if stop:
            value['stop'] = stop
        return value

    def request(self, prompt, *, stop=None, role='decision'):
        while True:
            self.check()
            with self.lock:
                self.check()
                if self.count >= self.config['max_model_calls']:
                    exc = BudgetExceeded('Per-episode model-call budget exhausted')
                    self.fatal = exc
                    raise exc
                index = self.count + 1
                payload = self.payload(prompt, stop)
                payload['messages'] = budget_messages(self, payload['messages'], role, request_number=index)
                req = urllib.request.Request(self.config['base_url'] + '/chat/completions',
                    data=json.dumps(payload).encode('utf-8'), headers={
                        'Content-Type': 'application/json', 'Authorization': 'Bearer ' + self.key})
                self.count = index
            start = time.perf_counter()
            try:
                with self.opener.open(req, timeout=self.config['timeout_seconds']) as response:
                    value = json.load(response)
            except Exception as exc:
                self.fatal = exc
                write(self.output / 'provider' / f'{index:04d}_error.json',
                      {'request': payload, 'role': role, 'error_type': type(exc).__name__})
                raise
            record = {'request': payload, 'response': value, 'role': role,
                      'elapsed_seconds': time.perf_counter() - start}
            write(self.output / 'provider' / f'{index:04d}.json', record)
            with self.lock:
                self.records.append(record)
            try:
                return self.decode_response(value)
            except (ValueError, KeyError, IndexError, TypeError, AttributeError) as exc:
                write(self.output / 'provider' / f'{index:04d}_error.json',
                      {'request': payload, 'role': role, 'error_type': type(exc).__name__,
                       'recoverable': True, 'action_executed': False})
                prompt = response_feedback(payload['messages'], value, exc)

    def decode_response(self, value):
        choice = value['choices'][0]
        text = choice['message'].get('content')
        if (choice.get('finish_reason') != 'stop' or choice['message'].get('tool_calls')
                or not isinstance(text, str) or not text.strip()):
            raise ValueError('Incomplete/invalid response; no actions executed')
        return text

    def __call__(self, prompt):
        return self.request(prompt, stop=['\n'])

    def analysis_call(self):
        self.check()
        with self.lock:
            if self.analysis_calls >= self.config['max_analysis_calls']:
                exc = BudgetExceeded('Per-episode analysis-tool budget exhausted')
                self.fatal = exc
                raise exc
            self.analysis_calls += 1
            return self.analysis_calls

    def usage(self):
        usage = {key: sum(response_usage(r['response']).get(key, 0) or 0 for r in self.records)
                 for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
        usage['requests_without_reported_usage'] = self.count - sum(bool(response_usage(r['response'])) for r in self.records)
        return usage


def initial_observation(obs):
    if not isinstance(obs, (list, tuple)) or len(obs) != 1 or not isinstance(obs[0], str):
        raise ValueError('Expected batch_size=1 text observation')
    return obs[0]


def run_session(env, decide, client, method, task_type, observation, config, output):
    """One immutable observation history; exactly one physical action per selected decision."""
    history, trace, calls = observation + '\n>', [], 0
    aligned = method in ('react', 'voting')
    won, score = False, 0.0
    patience = 0
    client.environment_calls = 0
    result = {'method': method, 'example_keys': [key for key, _ in examples(task_type, config)],
              'success': False, 'status': 'decision_budget_exhausted'}
    try:
        # A think line is not a physical action. Each turn still requires at
        # least one model call; retain the previous paths for the other arms.
        turn_limit = config['max_model_calls'] if aligned else config['max_decisions']
        action_limit = min(config['max_decisions'], config['max_environment_calls']) if aligned else config['max_environment_calls']
        for index in range(turn_limit):
            if calls >= action_limit:
                result['status'] = 'environment_budget_exhausted'
                break
            client.check() if hasattr(client, 'check') else None
            client.budget_details = {'patience_remaining': 5 - patience}
            selected, detail = decide(history, task_type, index)
            client.check() if hasattr(client, 'check') else None
            action = (selected['action'].strip() if aligned and selected['action'].strip().startswith('think:')
                      else normalize_action(selected['action']))
            suffix = selected.get('thought_suffix', '')
            if action.startswith('think:'):
                history += suffix + f' {action}\nOK.\n>'
                trace.append({'selection': detail, 'observation': 'OK.', 'thought_only': True})
            else:
                # Count every attempted transition, including environment exceptions.
                calls += 1
                client.environment_calls = calls
                obs, reward, done, info = env.step([action])
                if not (len(obs) == len(reward) == len(done) == 1 and len(info['won']) == 1):
                    raise ValueError('Invalid environment batch response')
                won = bool(info['won'][0])
                score = float(reward[0]) if done[0] else 0.0
                trace.append({'selection': detail, 'action': action, 'observation': obs[0],
                              'reward': reward[0], 'won': won, 'done': bool(done[0])})
                history += suffix + f' {action}\n{obs[0]}\n>'
                if won or done[0]:
                    result.update(success=won, status='success' if won else 'environment_terminated')
            write(Path(output) / 'trace.json', trace)
            if result['status'] in ('success', 'environment_terminated'):
                break
            if method == 'voting':
                # Retain the existing Voting patience limit.
                feedback = trace[-1]['observation']
                patience = patience + 1 if feedback in ('Nothing happens.', 'OK.') else 0
                if patience == 5:
                    result['status'] = 'patience_exhausted'
                    break
    except Exception as exc:
        result.update(status='success' if aligned and won else 'failed',
                      success=bool(aligned and won), error_type=type(exc).__name__)
    if aligned and not won and result['status'] != 'failed' and calls >= action_limit:
        result['status'] = 'environment_budget_exhausted'
    result.update(score=score, environment_calls=calls, model_calls=getattr(client, 'count', None),
                  analysis_calls=getattr(client, 'analysis_calls', 0),
                  usage=client.usage() if hasattr(client, 'usage') else {})
    if aligned:
        result.update(real_environment_calls=calls, exploration_environment_calls=0, replay_environment_calls=0)
    write(Path(output) / 'result.json', result)
    return result
