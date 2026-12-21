"""CodeQA adapter for the isolated history-reference General DAG copy.

The caller supplies model completion and sandbox execution callbacks. Importing
or testing this module performs no API requests and starts no containers.
"""
import json
from pathlib import Path
from context_optimization.general_dag_mend.runtime import build
from context_optimization.general_dag_mend.legacy_runtime import function_tool

CODEQA = Path(__file__).resolve().parents[3] / 'datasets' / 'codeqa'
DATA = CODEQA / 'final50'


def task_text(case):
    records = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records']
    if case not in {r['case'] for r in records}:
        raise ValueError('Case must be present in the frozen CodeQA final50 manifest')
    question = json.loads((DATA / 'cases' / case / 'public' / 'question.json').read_text(encoding='utf-8'))
    return (
        'You are a helpful assistant that can answer questions about code repositories. '
        'You must answer the given question: ' + question['question'] +
        ' based on the stored context answer with exactly one number choice using only the choices provided:\n' +
        '\n'.join(str(index) + ': ' + question['choice_' + letter]
                  for index, letter in enumerate('ABCD')) +
        ' (indexed from 0 to 3).'
    )


def context_metadata(case):
    # Count Unicode characters in the public source, not bytes or question text.
    text = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
    return {'context_type': 'str', 'context_total_length': len(text),
            'context_lengths': [len(text)]}


def build_codeqa(execute):
    return build([repl_tool()], execute)


def repl_tool():
    return function_tool('repl',
        'Execute Python in this node persistent RLM REPL. The full source is the str variable context. '
        'Use print to inspect slices, regex matches or computed results. Variables persist within this node; '
        'other nodes have separate namespaces. Model-call helpers are not available.',
        {'code': {'type': 'string'}}, ['code'])


def run_codeqa(case, complete, execute, *, trace=None):
    config = json.loads(Path(__file__).with_name('codeqa_config.json').read_text(encoding='utf-8'))
    return build_codeqa(execute).run(
        task_text(case), complete, trace=trace, context_metadata=context_metadata(case),
        max_nodes=config['max_nodes'], max_turns=config['finalizer_turn_limit'],
        max_workers=config['max_workers'], max_model_calls=config['max_model_calls'],
        worker_turn_limit=config['per_node_turn_limit'])
