"""Guard responsibility boundaries and source provenance after relocation."""
import ast
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))
from context_optimization.experiments.codeqa import experiment


def test_codeqa_snapshot_includes_relocated_dependencies():
    paths = experiment.source_paths()
    assert all(path.is_file() for path in paths)
    required = {
        'datasets/codeqa/data.py', 'datasets/codeqa/evaluation.py',
        'datasets/codeqa/environment.py', 'datasets/codeqa/editor.py',
        'datasets/codeqa/tools.json', 'experiment_support/client.py',
        'experiment_support/io.py',
    }
    assert required <= {path.relative_to(REPO / 'context_optimization').as_posix() for path in paths}


def test_dataset_and_support_layers_do_not_depend_on_experiments():
    root = REPO / 'context_optimization'
    for layer in ('datasets', 'experiment_support', 'experiments'):
        for path in (root / layer).rglob('*.py'):
            if any(part in {'cases', 'prepared', 'environment_readiness', 'results', 'runs', '__pycache__'}
                   for part in path.relative_to(root / layer).parts):
                continue
            tree = ast.parse(path.read_text(encoding='utf-8-sig'))
            imports = []
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    imports.append(node.module)
                elif isinstance(node, ast.Import):
                    imports.extend(alias.name for alias in node.names)
            assert not any(name.startswith(('context_optimization.handoff_study',
                                            'context_optimization.dag_loop_comparison')) for name in imports), path
            if layer in {'datasets', 'experiment_support'}:
                assert not any(name.startswith('context_optimization.experiments') for name in imports), path
