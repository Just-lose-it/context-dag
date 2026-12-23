import json
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
import sys

import pytest

from context_optimization.experiments.codeqa.question_dag import codeqa_adapter
from context_optimization.experiments.codeqa.question_dag.repl_environment import ReplProcess, VENDOR, verify_vendor

from .source_layout import CORE
BRIDGE = CORE / 'repl_bridge.py'


@pytest.fixture
def source(tmp_path):
    path = tmp_path / 'context.txt'
    path.write_text('first line\n中文 source\nlast line', encoding='utf-8')
    return path


def process(source):
    # Trusted test snippets only; production always launches inside Docker.
    return ReplProcess([sys.executable, str(BRIDGE), '--vendor', str(VENDOR), '--context', str(source)], timeout=10)


def test_vendor_is_byte_identical_to_frozen_rlm():
    manifest = verify_vendor()
    origin = Path(__file__).resolve().parents[1] / 'rlm/source'
    assert manifest['commit'] == '18a936836103b62ed35770ed7001c22f114aea9a'
    for name in manifest['files']:
        assert (VENDOR / name).read_bytes() == (origin / name).read_bytes()


def test_actual_repl_persists_context_variables_and_captures_errors(source):
    repl = process(source)
    try:
        one = repl.execute("counter = 1\nprint(context is context_0)\nprint(context[:10])")
        assert one['raw']['stdout'] == 'True\nfirst line\n'
        two = repl.execute("counter += 2\nprint(counter)\nprint(context.splitlines()[1])")
        assert two['raw']['stdout'] == '3\n中文 source\n'
        failed = repl.execute("print('before')\nraise ValueError('bad input')")
        assert failed['raw']['stdout'] == 'before\n'
        assert 'ValueError: bad input' in failed['raw']['stderr']
        assert repl.execute('print(counter)')['raw']['stdout'] == '3\n'
    finally:
        repl.close()


def test_model_call_helpers_are_not_exposed(source):
    repl = process(source)
    try:
        for name in ['llm_query', 'llm_query_batched']:
            assert 'NameError' in repl.execute('print(' + name + ')')['raw']['stderr']
    finally:
        repl.close()


def test_formatter_limits_visible_output_but_preserves_variable(source):
    repl = process(source)
    try:
        result = repl.execute("large = 'x' * 22000\nprint(large)")
        assert len(result['raw']['stdout']) == 22001
        assert 'chars...]' in result['output'] and len(result['output']) < 21000
        assert repl.execute('print(len(large))')['raw']['stdout'] == '22000\n'
    finally:
        repl.close()


def test_parallel_node_processes_have_isolated_stdout_cwd_and_namespaces(source, tmp_path):
    a, b = process(source), process(source)
    def code(own, other, label):
        return (f"import os, time\nopen({str(own)!r}, 'w').close()\n"
                f"deadline = time.monotonic() + 5\nwhile not os.path.exists({str(other)!r}):\n"
                "    if time.monotonic() > deadline: raise RuntimeError('serialized execution')\n"
                f"    time.sleep(0.01)\nvalue = {label!r}\nprint(value)\nprint(os.getcwd())")
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            x = pool.submit(a.execute, code(tmp_path / 'a', tmp_path / 'b', 'node-A'))
            y = pool.submit(b.execute, code(tmp_path / 'b', tmp_path / 'a', 'node-B'))
            ra, rb = x.result(), y.result()
        assert not ra['raw']['stderr'] and not rb['raw']['stderr']
        assert ra['raw']['stdout'].splitlines()[0] == 'node-A'
        assert rb['raw']['stdout'].splitlines()[0] == 'node-B'
        assert ra['raw']['stdout'].splitlines()[1] != rb['raw']['stdout'].splitlines()[1]
        assert a.execute('print(value)')['raw']['stdout'] == 'node-A\n'
        assert b.execute('print(value)')['raw']['stdout'] == 'node-B\n'
    finally:
        a.close()
        b.close()


def test_multiple_prints_share_one_limit_and_later_calls_read_retained_buffer(source):
    repl = process(source)
    try:
        first = repl.execute("parts = ['x' * 12000, 'y' * 12000]\nprint(parts[0])\nprint(parts[1])")
        assert len(first['raw']['stdout']) == 24002
        assert 'chars...]' in first['output']
        assert 'y' * 12000 not in first['output']
        second = repl.execute('print(parts[1])')
        assert second['raw']['stdout'] == 'y' * 12000 + '\n'
        assert 'y' * 12000 in second['output'] and 'chars...]' not in second['output']
    finally:
        repl.close()


def test_old_environment_tools_are_replaced_and_task_uses_rlm_format(tmp_path, monkeypatch):
    data = tmp_path / 'data'
    public = data / 'cases/case/public'
    public.mkdir(parents=True)
    (data / 'manifest.json').write_text(json.dumps({'records': [{'case': 'case'}]}))
    (public / 'question.json').write_text(json.dumps({'question': 'Question?', **{'choice_' + c: c for c in 'ABCD'}}))
    monkeypatch.setattr(codeqa_adapter, 'DATA', data)
    names = {t['function']['name'] for t in codeqa_adapter.build_codeqa(lambda *_: None).TOOLS}
    assert names == {'repl', 'spawn', 'yield', 'mend', 'read_dag'}
    task = codeqa_adapter.task_text('case')
    assert task.startswith('You are a helpful assistant that can answer questions about code repositories.')
    assert '0: A\n1: B\n2: C\n3: D (indexed from 0 to 3).' in task
    assert 'repl' not in task and 'Coordinate conventions' not in task and 'JSON' not in task


def test_question_text_matches_frozen_rlm_inputs():
    reference = Path(__file__).resolve().parents[1] / 'rlm/cases'
    cases = json.loads((codeqa_adapter.DATA / 'manifest.json').read_text(encoding='utf-8'))['records']
    for row in cases:
        original = (reference / row['case'] / 'task.txt').read_text(encoding='utf-8')
        assert codeqa_adapter.task_text(row['case']) == original
