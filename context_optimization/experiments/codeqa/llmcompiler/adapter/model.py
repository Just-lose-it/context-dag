"""Recorded chat endpoint bridge; no changes to upstream planner/agent classes."""
import asyncio
from copy import deepcopy
import json
from threading import Lock
import time
import urllib.request

from bootstrap import baseline
from recovery import NativeFormatError, repair_prompt, validate_response
from langchain.chat_models.base import BaseChatModel
from langchain.pydantic_v1 import PrivateAttr
from langchain.schema import AIMessage, ChatGeneration, ChatResult


class RecordedTransport:
    def __init__(self, config, key, out, tool_resource=None):
        self.config, self.key, self.out = config, key, out
        self.count, self.records, self.lock = 0, [], Lock()
        self.recoveries = []
        self.tool_resource = tool_resource

    def _request(self, messages, stop=None, role='text'):
        reference = baseline()
        if self.tool_resource is not None and self.tool_resource.fatal:
            if getattr(self.tool_resource, 'fatal_kind', None) == 'budget':
                raise reference.BudgetExceeded(self.tool_resource.fatal)
            raise RuntimeError(self.tool_resource.fatal)
        with self.lock:
            if self.count >= self.config['max_model_calls']:
                raise reference.BudgetExceeded('Global model budget exhausted')
            self.count += 1
            index = self.count
        payload = {k: self.config[k] for k in ('model', 'thinking', 'temperature', 'max_tokens')}
        if 'top_p' in self.config:
            payload['top_p'] = self.config['top_p']
        payload['messages'] = deepcopy(messages)
        if stop:
            payload['stop'] = stop
        if self.config['base_url'] != 'https://llmapi.paratera.com/v1':
            raise ValueError('Unexpected model endpoint')
        request = urllib.request.Request(self.config['base_url'] + '/chat/completions',
            data=json.dumps(payload).encode(), headers={'Content-Type': 'application/json',
                                                       'Authorization': 'Bearer ' + self.key})
        started = time.perf_counter()
        try:
            with urllib.request.build_opener(reference.NoRedirect).open(
                    request, timeout=self.config['timeout_seconds']) as response:
                value = json.load(response)
        except Exception as exc:
            reference.write(self.out / 'provider' / f'{index:03d}_error.json',
                {'request': payload, 'error_type': type(exc).__name__})
            raise
        record = {'index': index, 'request_role': role, 'request': payload, 'response': value,
                  'elapsed_seconds': time.perf_counter() - started}
        reference.write(self.out / 'provider' / f'{index:03d}.json', record)
        with self.lock:
            self.records.append(record)
        return record

    def call_native(self, messages, stop=None, role='text'):
        history = deepcopy(messages)
        while True:
            record = self._request(history, stop=stop, role=role)
            try:
                return validate_response(record['response'], role)
            except NativeFormatError as exc:
                feedback = repair_prompt(role, str(exc))
                event = {'failed_request_index': record['index'], 'role': role,
                         'reason': str(exc), 'actions_executed_from_invalid_response': False,
                         'feedback': feedback, 'raw_response_ref': f"provider/{record['index']:03d}.json"}
                self.recoveries.append(event)
                baseline().write(self.out / 'recovery' / f"{record['index']:03d}.json", event)
                # Match the single-loop policy: retain the original task/history,
                # append a correction, and count every regeneration in one budget.
                # Raw malformed output stays in the evidence log, never executes.
                history.append({'role': 'user', 'content': feedback})

    def call(self, messages, stop=None):
        return self.call_native(messages, stop=stop, role='text')


class EndpointChat(BaseChatModel):
    """Implement the chat hooks used by the pinned upstream version."""
    _transport = PrivateAttr()

    def __init__(self, transport, **kwargs):
        super().__init__(**kwargs)
        self._transport = transport

    @property
    def _llm_type(self):
        return 'recorded-paratera-llmcompiler'

    def _messages(self, messages):
        roles = {'human': 'user', 'ai': 'assistant', 'system': 'system'}
        return [{'role': roles[message.type], 'content': message.content} for message in messages]

    def _generate(self, messages, stop=None, run_manager=None, **kwargs):
        content = self._invoke(messages, stop, 'joinner')
        return ChatResult(generations=[ChatGeneration(message=AIMessage(content=content))])

    def _invoke(self, messages, stop, role):
        native = getattr(self._transport, 'call_native', None)
        if native is not None:
            return native(self._messages(messages), stop=stop, role=role)
        return self._transport.call(self._messages(messages), stop=stop)

    async def _agenerate(self, messages, stop=None, run_manager=None, **kwargs):
        return await asyncio.to_thread(self._generate, messages, stop, run_manager, **kwargs)

    async def _call_async(self, messages, callbacks=None, stop=None, **kwargs):
        # Planner.run_llm calls this method in the authors' pinned source.
        content = await asyncio.to_thread(self._invoke, messages, stop, 'planner')
        return AIMessage(content=content)
