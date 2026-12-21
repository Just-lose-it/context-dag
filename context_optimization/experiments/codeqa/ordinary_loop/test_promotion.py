"""Offline replay checks; no provider or Docker calls."""
import ast
from copy import deepcopy
import io
import json
from pathlib import Path
import re
from types import SimpleNamespace
from unittest.mock import patch
from context_optimization.ordinary_loop import runtime
from context_optimization.ordinary_loop.request_contract import guarded_complete
from .client import Model
from .codeqa_adapter import task_text
HERE = Path(__file__).resolve().parent


def test_prompt_and_promoted_loop_match_executed_source():
    assert runtime.PROMPT_PATH.read_bytes() == (HERE / 'source/single_prompt.txt').read_bytes()
    def source(path, name):
        text = path.read_text(encoding='utf-8')
        return ast.get_source_segment(text, next(n for n in ast.parse(text).body if isinstance(n, ast.FunctionDef) and n.name == name))
    original = source(HERE / 'source/run_executed.py', 'single')
    promoted = source(Path(runtime.__file__), 'run').replace('def run(', 'def single(', 1).replace(
        "PROMPT_PATH.read_text(encoding='utf-8')", "(HERE / 'single_prompt.txt').read_text(encoding='utf-8')", 1)
    assert promoted == original


def test_all_fifty_recorded_requests_and_answers_replay_exactly(tmp_path):
    results = json.loads((HERE / 'results.json').read_text(encoding='utf-8'))['cases']
    for result in results:
        directory = HERE / 'cases' / result['case']
        calls = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((directory / 'provider').glob('*.json'))]
        observations = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((directory / 'observations').glob('*.json'))]
        indices = {'model': 0, 'tool': 0}
        def recorded_open(request, timeout):
            index = indices['model']
            expected = calls[index]
            assert json.loads(request.data) == expected['request'], (result['case'], index + 1)
            indices['model'] += 1
            return io.BytesIO(json.dumps(expected['response']).encode())
        def execute(name, arguments):
            raise AssertionError('Node-local execution expected')
        def for_node(node, name, arguments):
            expected = observations[indices['tool']]
            assert (node, name, arguments) == (expected['node'], expected['tool'], expected['arguments'])
            indices['tool'] += 1
            return deepcopy(expected['observation'])
        execute.for_node = for_node
        config = json.loads((directory / 'config.json').read_text(encoding='utf-8'))
        first = calls[0]['request']['messages']
        length = int(re.search(r'with (\d+) total characters', first[1]['content']).group(1))
        assert task_text(result['case']) == first[2]['content']
        with patch('urllib.request.build_opener', return_value=SimpleNamespace(open=recorded_open)):
            model = Model(config, 'offline-replay-no-credential', tmp_path / result['case'])
            answer, history = runtime.run(task_text(result['case']), guarded_complete(model), execute,
                config['max_model_calls'], context_metadata={
                    'context_type': 'str', 'context_total_length': length, 'context_lengths': [length]})
        assert answer == result['answer'], result['case']
        assert indices == {'model': result['model_calls'], 'tool': result['environment_calls']}
        assert len(history) > 3
