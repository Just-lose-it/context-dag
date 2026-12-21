"""Replay malformed provider output through the unchanged compiler, without API calls."""
import asyncio
import io
import json
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap import PACKAGE, baseline
import run
from model import RecordedTransport
from recovery import NativeFormatError, validate_plan
from repl_tool import ReplResource
from test_adapter import FakeSandbox
from src.llm_compiler.output_parser import LLMCompilerPlanParser
from src.llm_compiler.task_fetching_unit import TaskFetchingUnit
from src.utils.logger_utils import enable_logging


def completion(text, finish='stop'):
    return {'choices': [{'finish_reason': finish, 'message': {'content': text}}],
            'usage': {'prompt_tokens': 10, 'completion_tokens': 5, 'total_tokens': 15}}


class Responses:
    def __init__(self, values):
        self.values = iter(values)
        self.requests = []

    def open(self, request, timeout):
        self.requests.append(json.loads(request.data))
        value = next(self.values)
        if isinstance(value, Exception):
            raise value
        return io.StringIO(json.dumps(value))


class RecoveryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        enable_logging(False)

    async def test_actual_third_response_recovers_before_any_execution(self):
        fixture = Path(__file__).resolve().parent / 'fixtures/malformed_provider.json'
        original_bytes = fixture.read_bytes()
        invalid = json.loads(original_bytes)['response']
        self.assertEqual(invalid['choices'][0]['finish_reason'], 'length')
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            resource = ReplResource(FakeSandbox(), run.configuration(), target)
            transport = RecordedTransport(run.configuration(), 'fake-key', target, resource)
            opener = Responses([invalid,
                completion('1. repl("saved = 41; print(saved + 1)")\n2. join()'),
                completion('Thought: Verified.\nAction: Finish(1)')])
            compiler = run.build(transport, resource, run.configuration())
            with patch('urllib.request.build_opener', return_value=opener):
                answer = await asyncio.wait_for(compiler.arun('Synthetic question; choose 0 to 3.'), 5)
            self.assertEqual(answer, '1')
            self.assertEqual(resource.count, 1)
            self.assertEqual(resource.rows[0]['observation']['output'], '42\n')
            self.assertEqual(transport.count, 3)
            self.assertEqual([r['request_role'] for r in transport.records], ['planner', 'planner', 'joinner'])
            self.assertEqual(len(transport.recoveries), 1)
            self.assertFalse(transport.recoveries[0]['actions_executed_from_invalid_response'])
            self.assertTrue(json.loads((target / 'provider/001.json').read_text(encoding='utf-8'))['response'] == invalid)
            self.assertEqual(opener.requests[0]['messages'], opener.requests[1]['messages'][:-1])
            self.assertIn('Regenerate the entire current plan', opener.requests[1]['messages'][-1]['content'])
            self.assertEqual(sum(r['response']['usage']['total_tokens'] for r in transport.records),
                             invalid['usage']['total_tokens'] + 30)
        self.assertEqual(fixture.read_bytes(), original_bytes)

    def test_malformed_plans_are_rejected_before_scheduler(self):
        for plan in ('', '1. repl("print(1)")', '1. join()\n2. join()',
                     '2. join()', '1. repl("a")\n1. join()',
                     '1. search("a")\n2. join()', '1. repl()\n2. join()',
                     '1. repl("a", "b")\n2. join()', '1. repl(42)\n2. join()',
                     '1. repl("print($2)")\n2. join()',
                     '<｜｜DSML｜｜ calls>\n1. join()'):
            with self.subTest(plan=plan), self.assertRaises(NativeFormatError):
                validate_plan(plan)
        validate_plan('1. repl("print(1)")\n2. join()<END_OF_PLAN>')

    def test_repeated_bad_output_exhausts_original_budget(self):
        config = run.configuration()
        config['max_model_calls'] = 2
        with tempfile.TemporaryDirectory() as tmp:
            transport = RecordedTransport(config, 'fake-key', Path(tmp))
            opener = Responses([completion('1. repl("print(1)")', 'length')] * 2)
            with patch('urllib.request.build_opener', return_value=opener):
                with self.assertRaises(baseline().BudgetExceeded):
                    transport.call_native([], role='planner')
            self.assertEqual(len(opener.requests), 2)
            self.assertEqual(len(transport.records), 2)
            self.assertEqual(len(transport.recoveries), 2)

    async def test_joinner_repair_and_replanning_keep_observations_without_repeating_tools(self):
        with tempfile.TemporaryDirectory() as tmp:
            target = Path(tmp)
            resource = ReplResource(FakeSandbox(), run.configuration(), target)
            transport = RecordedTransport(run.configuration(), 'fake-key', target, resource)
            opener = Responses([
                completion('1. repl("saved = 41; print(saved)")\n2. join()'),
                completion('<｜｜DSML｜｜ invoke name="join">'),
                completion('Thought: Need next step.\nAction: Replan(Check saved)'),
                completion('1. repl("print(41 + 1)")', 'length'),
                completion('1. repl("print(41 + 1)")\n2. join()'),
                completion('Thought: Verified.\nAction: Finish(1)')])
            with patch('urllib.request.build_opener', return_value=opener):
                answer = await asyncio.wait_for(run.build(transport, resource, run.configuration()).arun('Synthetic'), 5)
            self.assertEqual(answer, '1')
            self.assertEqual(resource.count, 2)
            self.assertEqual(resource.rows[-1]['observation']['output'], '42\n')
            self.assertEqual([r['role'] for r in transport.recoveries], ['joinner', 'planner'])
            self.assertIn('Previous Plan:', opener.requests[4]['messages'][1]['content'])

    async def test_tool_errors_finish_scheduler_events(self):
        with tempfile.TemporaryDirectory() as tmp:
            resource = ReplResource(FakeSandbox(), run.configuration(), Path(tmp))
            for plan in ('1. repl("a", "b")\n2. join()', '1. repl("raise ValueError(1)")\n2. join()'):
                unit = TaskFetchingUnit()
                tasks = LLMCompilerPlanParser([resource.tool()]).parse(plan)
                unit.set_tasks(tasks)
                await asyncio.wait_for(unit.schedule(), 2)
                self.assertFalse(json.loads(tasks[1].observation)['executed'])

    def test_request_failure_and_refusal_are_not_format_retried(self):
        for value, expected in ((OSError('synthetic network failure'), OSError),
                                ({'choices': [{'finish_reason': 'content_filter', 'message': {'content': ''}}]}, ValueError)):
            with tempfile.TemporaryDirectory() as tmp:
                transport = RecordedTransport(run.configuration(), 'fake-key', Path(tmp))
                opener = Responses([value])
                with patch('urllib.request.build_opener', return_value=opener):
                    with self.assertRaises(expected):
                        transport.call_native([], role='planner')
                self.assertEqual(len(opener.requests), 1)
                self.assertEqual(transport.recoveries, [])


if __name__ == '__main__':
    unittest.main()
