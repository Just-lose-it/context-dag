"""CodeQA adapter for the isolated history-reference General DAG copy.

The caller supplies model completion and sandbox execution callbacks. Importing
or testing this module performs no API requests and starts no containers.
"""
import json
from pathlib import Path
from context_optimization.general_dag_mend.runtime import build

CODEQA = Path(__file__).resolve().parents[3] / 'datasets' / 'codeqa'
DATA = CODEQA / 'final50'


def task_text(case):
    records = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records']
    if case not in {r['case'] for r in records}:
        raise ValueError('Case must be present in the frozen CodeQA final50 manifest')
    question = json.loads((DATA / 'cases' / case / 'public' / 'question.json').read_text(encoding='utf-8'))
    prefix = (
        'Answer the following CodeQA multiple-choice question using only the supplied original code context.\n'
        'The complete original context is stored at /testbed/input/context.txt; it is not an executable repository checkout.\n'
        'The question and choices are also stored at /testbed/input/question.json. Input files are read-only.\n'
        'Use the available environment tools to inspect the text. Commands start in /testbed; you may create scratch files there. Network access is disabled.\n'
        'Return a final JSON object with answer (exactly one of A, B, C, D) and evidence (a concise explanation citing relevant code locations or identifiers).\n\n'
    )
    return prefix + 'Question: ' + question['question'] + '\nOptions:\n' + '\n'.join(
        letter + '. ' + question['choice_' + letter] for letter in 'ABCD')


def context_metadata(case):
    # Count Unicode characters in the public source, not bytes or question text.
    text = (DATA / 'cases' / case / 'public/context.txt').read_text(encoding='utf-8')
    return {'context_type': 'str', 'context_total_length': len(text),
            'context_lengths': [len(text)]}


def build_codeqa(execute):
    tools = json.loads((CODEQA / 'tools.json').read_text(encoding='utf-8'))
    return build(tools, execute)


def run_codeqa(case, complete, execute, *, trace=None):
    config = json.loads(Path(__file__).with_name('config.json').read_text(encoding='utf-8'))
    return build_codeqa(execute).run(
        task_text(case), complete, trace=trace, context_metadata=context_metadata(case),
        max_nodes=config['max_nodes'], max_turns=config['finalizer_turn_limit'],
        max_workers=1, max_model_calls=config['max_model_calls'],
        worker_turn_limit=config['per_node_turn_limit'])
