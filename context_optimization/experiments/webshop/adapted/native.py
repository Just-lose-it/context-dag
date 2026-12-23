"""Resolve only the frozen final-comparison implementations; no downloads or execution."""
from pathlib import Path
import importlib
import sys
from common import ROOT

sys.dont_write_bytecode = True

BASE = ROOT.parents[1]
RLM_SOURCE = BASE / 'experiments/codeqa/rlm/source'
COMPILER_SOURCE = BASE / 'llmcompiler/upstream'
# Already present dependencies from the completed CodeQA compiler experiment.
DEPENDENCIES = BASE / 'experiments/codeqa/llmcompiler/.dependencies'


def load(name, source):
    for path in (DEPENDENCIES, source):
        if str(path) not in sys.path:
            sys.path.insert(0, str(path))
    module = importlib.import_module(name)
    if not Path(module.__file__).resolve().is_relative_to(source.resolve()):
        raise RuntimeError('An unrelated native package was imported: ' + name)
    return module


def load_rlm():
    return load('rlm', RLM_SOURCE)


def load_compiler():
    return load('src.llm_compiler.llm_compiler', COMPILER_SOURCE)
