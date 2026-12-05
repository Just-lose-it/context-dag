"""Dataset prompt adaptations shared by handoff experiment entries.

The DAG worker/root/summary/finalizer protocol lives in general_dag/runtime.py.
This file owns dataset-specific task text and worker/finalizer additions. Keep
original questions intact; answers and relevance labels are evaluation-only.
Historical frozen releases and the original benchmark policies are not changed.
"""
import json

from context_optimization.general_dag.runtime import TOOL_NOTE


DATASET_PROMPTS = {
    'swe_gym': {
        'coding_tools': True,
        'worker_suffix': '',
        'finalizer_suffix': '',
    },
    'musique': {
        'coding_tools': False,
        'worker_suffix': '\nUse read_document and search_documents to inspect the supplied paragraphs.',
        'finalizer_suffix': ' Return only the answer and sp JSON object required by original_task.',
    },
    'oolong': {
        'coding_tools': False,
        'worker_suffix': '',
        'finalizer_suffix': '',
    },
    'browsecomp': {
        'coding_tools': False,
        'worker_suffix': '',
        'finalizer_suffix': '',
    },
}

MUSIQUE_TASK = (
    'Answer the question using only the 20 supplied paragraphs. Return a JSON object '
    'with answer and sp, where sp is a list of ["P<idx> <title>", 0] pairs identifying all supporting paragraphs.\n'
    'Question: {question}\nParagraph index:\n{paragraph_index}'
)
BROWSECOMP_TASK_SUFFIX = (
    '\n\nUse the supplied offline corpus of 1,000 documents. Search it with '
    'search_documents and read pages with read_document. Cite document IDs supporting your answer.'
)
OOLONG_TASK_SUFFIX = (
    '\n\nThe supplied dataset contains 3,182 questions and '
    '{context_chars:,} characters, stored in {block_count} consecutive blocks.\n'
    '{context_header}'
)
OOLONG_BLOCK_INDEX_PREFIX = '\nAvailable evidence block IDs: '


def apply_dataset_prompts(module, dataset, *, legacy=False):
    """Adapt a fresh runtime, preserving the existing prompt text byte-for-byte.

    SWE-Gym uses the shared coding prompt and the original issue as its task.
    The legacy milestone adapter separates its coding note with two newlines.
    Call once on a newly built runtime, before running any model requests.
    """
    spec = DATASET_PROMPTS[dataset]
    if not spec['coding_tools']:
        separator = '\n\n' if legacy else '\n'
        module.WORKER_PROMPT = module.WORKER_PROMPT.removesuffix(separator + TOOL_NOTE)
    module.WORKER_PROMPT += spec['worker_suffix']
    module.FINALIZER_PROMPT += spec['finalizer_suffix']
    return module


def musique_task(question, paragraphs):
    return MUSIQUE_TASK.format(question=question, paragraph_index=json.dumps(
        [{'id': d['id'], 'title': d['title']} for d in paragraphs]))


def browsecomp_task(question):
    return question + BROWSECOMP_TASK_SUFFIX


def oolong_task(question, context, blocks, *, include_block_ids=True):
    task = question + OOLONG_TASK_SUFFIX.format(
        context_chars=len(context), block_count=len(blocks),
        context_header=context.split('Date:', 1)[0])
    if include_block_ids:
        task += OOLONG_BLOCK_INDEX_PREFIX + json.dumps(list(blocks))
    return task
