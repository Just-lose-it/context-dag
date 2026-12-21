"""Current benchmark prompt adapter; the published prompt and RLM snapshots stay intact."""
import argparse
from pathlib import Path
import re

HERE = Path(__file__).resolve().parent
GUIDANCE_PATH = HERE.parents[2] / 'experiment_support/repl_output_guidance.txt'
TEMPLATE_PATH = HERE / 'cases/01_66f57379821e116aacb33b7a/system.txt'
METADATA = r'Your context is a str with \d+ total characters, and is broken up into chunks of char lengths: \[[^\]]*\]\.'


def add_output_guidance(published_prompt):
    guidance = GUIDANCE_PATH.read_text(encoding='utf-8').strip()
    marker = 'You will only be able to see truncated outputs from the REPL environment, so you should use the query LLM function on variables you want to analyze. You will find this function especially useful when you have to analyze the semantics of the context. Use these variables as buffers to build up your final answer.'
    if published_prompt.count(marker) != 1:
        raise ValueError('Expected published REPL output paragraph exactly once')
    return published_prompt.replace(marker, marker + '\n\n' + guidance, 1)


def build_system_prompt(context):
    # The frozen published-prompt instance is a template only: replace its
    # context metadata, preserving every other original instruction verbatim.
    original = TEMPLATE_PATH.read_text(encoding='utf-8')
    metadata = (f'Your context is a str with {len(context)} total characters, and is broken up '
                f'into chunks of char lengths: {[len(context)]}.')
    original, count = re.subn(METADATA, lambda _: metadata, original)
    if count != 1:
        raise ValueError('Published prompt metadata differs')
    return add_output_guidance(original)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--context-file', type=Path, required=True)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    if args.output.exists():
        raise ValueError('Refusing to overwrite an existing prompt artifact')
    args.output.write_text(build_system_prompt(args.context_file.read_text(encoding='utf-8')), encoding='utf-8')


if __name__ == '__main__':
    main()
