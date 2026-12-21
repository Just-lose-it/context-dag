"""One isolated DAG REPL process per native tool task; upstream schedules concurrency."""
import asyncio
import json
from threading import Lock
import time

from bootstrap import baseline
from prompts import REPL_TOOL_DESCRIPTION
from src.tools.base import Tool


class ReplResource:
    def __init__(self, sandbox, config, out):
        self.sandbox, self.config, self.out = sandbox, config, out
        self.lock, self.count, self.rows, self.fatal = Lock(), 0, [], None
        self.fatal_kind = None
        self.active, self.peak_active = 0, 0

    @staticmethod
    def node_id(index):
        name = ''
        while index:
            index, remainder = divmod(index - 1, 26)
            name = chr(65 + remainder) + name
        return name

    def execute(self, code):
        # Lock bookkeeping only. Each call owns a different existing DAG REPL
        # process; do not serialize its startup/execution behind this lock.
        with self.lock:
            if not isinstance(code, str):
                return json.dumps({'error': 'Only repl with Python code is available', 'executed': False})
            if self.count >= self.config['max_environment_calls']:
                self.fatal = 'Global environment budget exhausted'
                self.fatal_kind = 'budget'
                return json.dumps({'error': self.fatal, 'executed': False})
            self.count += 1
            index = self.count
            self.active += 1
            self.peak_active = max(self.peak_active, self.active)
        node = self.node_id(index)
        started = time.time()
        try:
            observation = self.sandbox.execute_for_node(node, 'repl', {'code': code})
        except Exception as exc:
            observation = {'error_type': type(exc).__name__, 'error': str(exc), 'executed': False}
            if not isinstance(exc, (ValueError, TypeError)):
                with self.lock:
                    self.fatal = 'REPL infrastructure failure: ' + type(exc).__name__
                    self.fatal_kind = 'infrastructure'
        finally:
            # A tool task is complete; later tasks use native observation
            # substitution, never another task's Python variables.
            close = getattr(self.sandbox, 'close_node', None)
            try:
                if close:
                    close(node)
            except Exception as exc:
                with self.lock:
                    self.fatal = 'REPL cleanup failure: ' + type(exc).__name__
                    self.fatal_kind = 'infrastructure'
            with self.lock:
                self.active -= 1
        row = {'index': index, 'node': node, 'tool': 'repl', 'arguments': {'code': code},
               'started': started, 'finished': time.time(), 'observation': observation}
        with self.lock:
            self.rows.append(row)
        baseline().write(self.out / 'observations' / f'{index:03d}.json', row)
        return json.dumps(observation, ensure_ascii=False)

    async def repl(self, *args):
        try:
            if len(args) != 1:
                return json.dumps({'error': 'repl requires exactly one Python code string', 'executed': False})
            return await asyncio.to_thread(self.execute, args[0])
        except Exception as exc:
            # An escaping exception would leave the original scheduler's event
            # unset. Return a completed error and stop before another model call.
            self.fatal = 'REPL adapter failure: ' + type(exc).__name__
            self.fatal_kind = 'infrastructure'
            return json.dumps({'error_type': type(exc).__name__, 'error': self.fatal, 'executed': False})

    def tool(self):
        # Only describe the real per-call scope; tool execution is unchanged.
        return Tool(name='repl', func=self.repl,
                    description='repl(code: str) -> str:\n' + REPL_TOOL_DESCRIPTION,
                    stringify_rule=lambda args: 'repl(' + repr(args[0]) + ')')
