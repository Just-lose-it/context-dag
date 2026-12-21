"""Read-only integrity verification of migrated records; no model calls."""
import hashlib
import json
from pathlib import Path
from .choice_extraction import extract
HERE = Path(__file__).resolve().parent
DATA = HERE.parents[2] / 'datasets/codeqa/final50'


def verify():
    originals = json.loads((HERE / 'original_files.json').read_text(encoding='utf-8'))
    for name, record in originals.items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == record['sha256'], name
    results = json.loads((HERE / 'results.json').read_text(encoding='utf-8'))
    manifest = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records']
    assert [r['case'] for r in results['cases']] == [r['case'] for r in manifest]
    counts = {'model_calls': 0, 'environment_calls': 0, 'correct': 0, 'total_tokens': 0}
    for row in results['cases']:
        directory = HERE / 'cases' / row['case']
        raw = json.loads((directory / 'result.json').read_text(encoding='utf-8'))
        choice, rule = extract(raw['answer'])
        assert choice == row['predicted'] and (choice == row['expected']) == row['correct']
        assert row['record'] == 'cases/' + row['case'] + '/result.json'
        calls = [json.loads(p.read_text(encoding='utf-8')) for p in sorted((directory / 'provider').glob('*.json'))]
        assert len(calls) == row['model_calls']
        for call in calls:
            request = call['request']
            assert request['temperature'] == 0 and request['thinking'] == {'type': 'disabled'}
            assert request['model'] == call['response']['model'] == 'DeepSeek-V4.1-Flash'
            assert request['max_tokens'] == 3072
        counts['model_calls'] += row['model_calls']
        counts['environment_calls'] += row['environment_calls']
        counts['correct'] += row['correct']
        counts['total_tokens'] += row['usage']['total_tokens']
    assert counts == {'model_calls': 454, 'environment_calls': 364, 'correct': 27, 'total_tokens': 4111337}
    artifact_path = HERE / 'artifact_hashes.json'
    if artifact_path.exists():
        for name, digest in json.loads(artifact_path.read_text(encoding='utf-8')).items():
            assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, name
    return {'passed': True, 'original_files_verified': len(originals), 'cases': 50,
            'correct': 27, 'recorded_model_calls': 454, 'migration_model_calls': 0}


if __name__ == '__main__':
    print(json.dumps(verify(), ensure_ascii=False))
