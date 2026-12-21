"""Recorded client used by the selected single-loop experiment."""
from copy import deepcopy
import json
from pathlib import Path
from threading import Lock
import time
import urllib.request
from context_optimization.ordinary_loop.runtime import BudgetExceeded
from context_optimization.ordinary_loop.request_contract import work_schema
from context_optimization.experiment_support.client import NoRedirect

def write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value, ensure_ascii=False, indent=2), encoding='utf-8')


class Model:
    def __init__(self, config, key, out):
        self.config, self.key, self.out = config, key, out
        self.lock = Lock()
        self.count = 0
        self.records = []

    def __call__(self, messages, tools):
        with self.lock:
            if self.count >= self.config['max_model_calls']:
                raise BudgetExceeded('Global model budget exhausted')
            self.count += 1
            index = self.count
        payload = {k: self.config[k] for k in ('model', 'thinking', 'temperature', 'max_tokens')}
        if 'top_p' in self.config:
            payload['top_p'] = self.config['top_p']
        payload['messages'] = deepcopy(messages)
        if tools:
            schema = work_schema(tools)
            schema['properties']['actions']['minItems'] = 0
            payload['response_format'] = {'type': 'json_schema', 'json_schema': {
                'name': 'agent_step', 'strict': True, 'schema': schema}}
        started = time.perf_counter()
        request = urllib.request.Request(self.config['base_url'] + '/chat/completions',
            data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json',
                                                       'Authorization': 'Bearer ' + self.key})
        try:
            # Credentials are confined to the request header, never recorded.
            opener = urllib.request.build_opener(NoRedirect)
            with opener.open(request, timeout=self.config['timeout_seconds']) as response:
                value = json.load(response)
        except Exception as exc:
            write(self.out / 'provider' / f'{index:03d}_error.json',
                  {'request': payload, 'error_type': type(exc).__name__})
            raise
        record = {'request': payload, 'response': value, 'elapsed_seconds': time.perf_counter() - started}
        write(self.out / 'provider' / f'{index:03d}.json', record)
        with self.lock:
            self.records.append(record)
        choice = value['choices'][0]
        if choice.get('finish_reason') == 'length':
            return {'content': '', '_truncated': True}
        if choice.get('finish_reason') != 'stop':
            return {'content': '', '_invalid': True}
        reply = choice['message']
        if not tools:
            return {'content': reply.get('content') or ''}
        try:
            import jsonschema
            decoded = json.loads(reply['content'])
            jsonschema.validate(decoded, schema)
        except (ValueError, KeyError, TypeError, jsonschema.ValidationError):
            return {'content': '', '_invalid': True}
        return {'content': decoded['content'], 'tool_calls': [
            {'id': f'call_{index}_{i}', 'type': 'function', 'function': {
                'name': a['tool'], 'arguments': json.dumps(a['arguments'], ensure_ascii=False)}}
            for i, a in enumerate(decoded['actions'])]}
