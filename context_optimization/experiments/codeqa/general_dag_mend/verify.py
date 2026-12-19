"""Verify the published evidence, source snapshots and selected result totals."""
from pathlib import Path
import hashlib
import json
import re

HERE = Path(__file__).resolve().parent


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def main():
    hashes = read(HERE / 'artifact_hashes.json')['files']
    actual = {p.relative_to(HERE).as_posix() for p in HERE.rglob('*') if p.is_file()
              and '__pycache__' not in p.parts
              and p.name not in ('artifact_hashes.json', 'verification.json')}
    assert set(hashes) == actual, 'Artifact membership changed'
    for name, expected in hashes.items():
        assert digest(HERE / name) == expected, name
    originals = read(HERE / 'original_files.json')['files']
    for row in originals:
        assert digest(HERE / row['path']) == row['sha256'], row['path']
    selected = read(HERE / 'selection.json')['cases']
    results = read(HERE / 'results.json')
    assert len(selected) == len(results['cases']) == 18
    assert len({r['case'] for r in selected}) == 18
    assert sum(r['original33_error'] for r in selected) == 17
    for choice, row in zip(selected, results['cases']):
        assert choice['case'] == row['case']
        d = HERE / row['path']
        result = read(d / 'result.json')
        for key in ('case', 'status', 'predicted', 'expected', 'correct', 'model_calls', 'usage'):
            assert row[key] == result[key], (row['case'], key)
        assert len(list((d / 'provider').glob('call_*.json'))) == row['model_calls']
        assert (HERE / row['source_snapshot']).is_dir()
        assert read(d / 'config.json') == read(HERE / 'config.json')
    assert sum(r['correct'] for r in results['cases']) == 6
    assert sum(r['correct'] for r in results['cases'] if r['original33_error']) == 5
    assert sum(r['status'] != 'concluded' for r in results['cases']) == 2
    assert sum(r['model_calls'] for r in results['cases']) == results['summary']['model_calls']
    assert sum(r['usage']['total_tokens'] for r in results['cases']) == results['summary']['total_tokens']
    # Report filenames only; never print a matched credential.
    suspect = []
    for name in hashes:
        data = (HERE / name).read_bytes()
        if re.search(rb'\bsk-[A-Za-z0-9_-]{16,}', data):
            suspect.append(name)
        if re.search(rb'"(?:api_key|authorization)"\s*:\s*"(?!\s*")[^"]+"', data, re.I):
            suspect.append(name)
        assert len(data) < 100_000_000, 'File exceeds GitHub limit: ' + name
    assert not suspect, 'Possible credentials in: ' + repr(suspect)
    print(json.dumps(dict(artifacts=len(hashes), byte_identical_originals=len(originals),
                          distinct_cases=18, original33_errors=17, original33_repaired=5,
                          failed_cases=2, model_calls=results['summary']['model_calls'],
                          total_tokens=results['summary']['total_tokens'],
                          credential_scan='passed', status='passed'), ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
