"""Resolve frozen logical snapshot names to maintained implementation files."""
from pathlib import Path
HERE = Path(__file__).resolve().parent
CORE = HERE.parents[2] / 'general_dag_mend'
def source_file(name):
    if name.startswith('general_dag/'):
        return CORE / name.split('/', 1)[1]
    if name in {'checkpoint.py', 'request_contract.py', 'repl_bridge.py', 'recovery.py'} or name.startswith('rlm_repl_vendor/'):
        return CORE / name
    return HERE / name
