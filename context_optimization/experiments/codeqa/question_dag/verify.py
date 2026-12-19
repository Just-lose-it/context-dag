"""Offline verification of all selected raw records, including the API failure."""
import hashlib
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent


def verify():
    expected = json.loads((HERE / 'original_files.json').read_text(encoding='utf-8'))
    grouped = {}
    for key, digest in expected.items():
        archive, member = key.split('!', 1)
        grouped.setdefault(archive, {})[member] = digest
    count = 0
    for archive, members in grouped.items():
        with zipfile.ZipFile(HERE / archive) as records:
            assert set(records.namelist()) == set(members), archive
            for member, digest in members.items():
                assert hashlib.sha256(records.read(member)).hexdigest() == digest, (archive, member)
                count += 1
    rows = json.loads((HERE / 'results.json').read_text(encoding='utf-8'))
    assert len(rows) == 50 and len({r['case'] for r in rows}) == 50
    assert sum(r['correct'] is True for r in rows) == 39
    assert sum(r['rlm']['correct'] is True for r in rows) == 37
    assert [r['case'][:2] for r in rows if not r['answer_format_valid']] == ['22']
    for row in rows:
        folder = HERE / row['run']
        with zipfile.ZipFile(folder / 'records.zip') as records:
            result = json.loads(records.read('result.json'))
            assert (folder / 'result.json').read_bytes() == records.read('result.json')
            assert row['correct'] == result['correct']
            assert row['predicted'] == result['predicted']
            task = json.loads(records.read('task.json'))['original_task']
            baseline = HERE.parent / 'rlm/cases' / row['case']
            assert task == (baseline / 'task.txt').read_text(encoding='utf-8')
    checks = json.loads((HERE / 'verification.json').read_text(encoding='utf-8'))
    assert len(checks) == 51 and all(c['passed'] for c in checks)
    hashes = json.loads((HERE / 'artifact_hashes.json').read_text(encoding='utf-8'))
    for name, digest in hashes.items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, name
    return {'cases': 50, 'raw_runs': len(grouped), 'raw_files': count,
            'correct': 39, 'rlm_correct': 37, 'verified': True}


if __name__ == '__main__':
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
