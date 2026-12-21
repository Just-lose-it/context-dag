"""Resolve maintained interfaces and unchanged upstream; no temporary workspace dependency."""
from pathlib import Path
import sys
HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
PROJECT = HERE.parents[4]
UPSTREAM = PROJECT / 'context_optimization/llmcompiler/upstream'
DEPENDENCIES = PACKAGE / '.dependencies'
sys.dont_write_bytecode = True
for path in (PROJECT / 'src', PROJECT, UPSTREAM, DEPENDENCIES):
    sys.path.insert(0, str(path))
def baseline():
    import reference
    return reference
