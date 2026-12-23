"""Execute the pinned authors' function, without importing their experiment driver."""
from functools import lru_cache
import hashlib
from pathlib import Path
from types import SimpleNamespace

SOURCE = Path(__file__).resolve().parent.parent / 'upstream/action_selection.py'
SOURCE_SHA256 = 'ed66a62339a0d56305fcc662a2cc2471aac2d9d985bb08926719a52843b69949'
COMMIT = '8c0e67d7ff71d45af5ee5ba98437a7294fe87b2e'


def source_function():
    raw = SOURCE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != SOURCE_SHA256:
        raise ValueError('Pinned upstream voting source changed')
    text = raw.decode('utf-8')
    # Original file mixes tabs/spaces; expand indentation only, not its logic.
    return text


@lru_cache(maxsize=1)
def compiled_function():
    return compile(source_function(), str(SOURCE) + ':action_selection', 'exec')


def load_action_selection(llm):
    namespace = {'args': SimpleNamespace(score='majority', verbose=False), 'llm': llm}
    exec(compiled_function(), namespace)
    return namespace['action_selection']


def select(actions, history, complete):
    lookahead = []

    def llm(prompt, *, k, stop):
        if k != 1 or stop != ['\n']:
            raise ValueError('Unexpected upstream continuation interface')
        # A single text-facing callback bridges to the requested tool protocol.
        answer = complete(prompt)
        lookahead.append({'prompt': prompt, 'response': answer})
        return answer

    action_selection = load_action_selection(llm)
    action, suffix = action_selection(actions, '', history)
    return {'action': action, 'thought_suffix': suffix}, {
        'initial_candidates': list(actions), 'selected': action,
        'thought_suffix': suffix, 'lookahead': lookahead,
        'selection_implementation': 'upstream/action_selection.py:action_selection',
        'upstream_commit': COMMIT, 'upstream_source_sha256': SOURCE_SHA256}
