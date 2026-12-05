"""Single-sentence ablation of the fresh-start General DAG prompt."""
from . import scratch_run, driver

SENTENCE = 'Each agent must limit its work to a single well-defined subtask or a single well-defined phase of the overall task.'


def main():
    scratch = scratch_run.isolated_module('scratch_run.py', '_subtask_prompt_scratch')
    original = scratch.SYSTEM
    scratch.SYSTEM = original + '\n' + SENTENCE + '\n'
    assert scratch.SYSTEM.removesuffix('\n' + SENTENCE + '\n') == scratch_run.SYSTEM
    # This new entry point changes only the system text, not budgets or tools.
    scratch.main()


if __name__ == '__main__':
    main()
