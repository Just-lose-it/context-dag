"""CodeQA task wording preserved from the selected experiment."""
from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import DATA, task_text as original_task_text

def task_text(case):
    text = original_task_text(case)
    suffix = ' (indexed from 0 to 3).'
    if not text.endswith(suffix):
        raise ValueError('Unexpected original task suffix')
    return text[:-len(suffix)] + '\n\n(indexed from 0 to 3).'
