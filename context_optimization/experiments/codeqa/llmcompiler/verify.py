"""Offline integrity and score verification; does not import a model client."""
from pathlib import Path
import hashlib
import json
import zipfile

HERE = Path(__file__).resolve().parent
CORE = HERE.parents[2]

def digest(data):
    return hashlib.sha256(data).hexdigest()

def main():
    results = json.loads((HERE / 'results.json').read_text(encoding='utf-8'))
    selection = json.loads((HERE / 'selection.json').read_text(encoding='utf-8'))
    originals = json.loads((HERE / 'original_files.json').read_text(encoding='utf-8'))
    assert len(selection) == len(results['cases']) == 50
    assert [int(r['case'][:2]) for r in results['cases']] == list(range(1,51))
    files = 0
    for chosen, row in zip(selection, results['cases']):
        assert chosen['case'] == row['case']
        archive_path = HERE / chosen['archive']
        assert digest(archive_path.read_bytes()) == chosen['archive_sha256']
        with zipfile.ZipFile(archive_path) as archive:
            assert archive.testzip() is None
            manifest = originals[row['case']]
            assert set(archive.namelist()) == set(manifest)
            for name, expected in manifest.items():
                assert digest(archive.read(name)) == expected, (row['case'],name)
                files += 1
            recorded = json.loads(archive.read('result.json'))
            for field in ['case','answer','status','predicted','expected','correct','model_calls','environment_calls','usage']:
                assert row[field] == recorded[field], (row['case'],field)
            for name in ['result.json','config.json','task.json','environment.json']:
                assert (HERE / 'cases' / row['case'] / name).read_bytes() == archive.read(name)
            if 'hashes.json' in manifest:
                frozen = json.loads(archive.read('hashes.json'))
                assert all(digest(archive.read(name.replace('\\','/'))) == value for name,value in frozen.items())
        predicted = recorded.get('answer')
        assert recorded['predicted'] == ('ABCD'[int(predicted)] if predicted in ('0','1','2','3') else None)
        assert recorded['correct'] == (recorded['predicted'] is not None and recorded['predicted'] == recorded['expected'])
    assert sum(r['correct'] for r in results['cases']) == results['correct'] == 25
    assert results['accuracy'] == .5
    assert results['usage'] == {f:sum(r['usage'][f] for r in results['cases']) for f in ['prompt_tokens','completion_tokens','total_tokens']}
    provenance=json.loads((CORE/'llmcompiler/provenance.json').read_text(encoding='utf-8'))
    for name, expected in provenance['files'].items():
        assert digest((CORE/'llmcompiler/upstream'/name).read_bytes()) == expected
    assert digest((CORE/'llmcompiler/paper/2312.04511.pdf').read_bytes()) == provenance['paper']['sha256']
    report={'cases':50,'correct':25,'accuracy':.5,'raw_files_verified':files,
            'upstream_files_verified':len(provenance['files']), 'live_model_api_calls':0,
            'failed_cases':[{k:r[k] for k in ['case','error_type','error']} for r in results['cases'] if r['status']!='concluded']}
    (HERE/'verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__ == '__main__':
    main()
