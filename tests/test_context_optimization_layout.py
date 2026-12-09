"""Guard responsibility boundaries and source provenance after relocation."""
import ast
import json
from pathlib import Path
import sys

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO))


def test_codeqa_method_records_retain_shared_samples_and_provenance():
    root = REPO / 'context_optimization'
    manifest = json.loads((root / 'datasets/codeqa/final50/manifest.json').read_text(encoding='utf-8'))
    expected = {row['case'] for row in manifest['records']}
    for method in ('general_dag', 'common_loop', 'rlm'):
        directory = root / 'experiments/codeqa' / method
        results = json.loads((directory / 'results.json').read_text(encoding='utf-8'))
        assert {row['case'] for row in results['cases']} == expected
        assert (directory / 'config.json').is_file()
        assert (directory / 'artifact_hashes.json').is_file()
        for row in results['cases']:
            record = (directory / row['record']).resolve()
            assert record.is_relative_to(directory.resolve()) and record.is_file()
        if method == 'general_dag':
            assert (directory / 'source_index.json').is_file()
            assert (directory / 'historical30/results.json').is_file()
        else:
            assert (directory / 'source/choice_extraction.py').is_file()


def test_dataset_and_support_layers_do_not_depend_on_experiments():
    root = REPO / 'context_optimization'
    for layer in ('datasets', 'experiment_support', 'experiments'):
        for path in (root / layer).rglob('*.py'):
            if any(part in {'cases', 'prepared', 'environment_readiness', 'results', 'runs', '__pycache__',
                            'source_snapshot', 'source', 'historical30', 'previous_incorrect', 'reruns'}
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
