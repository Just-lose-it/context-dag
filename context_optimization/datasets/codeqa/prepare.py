"""Prepare exactly two hash-selected original CodeQA tasks; no model calls."""
from pathlib import Path
import hashlib
import json

REPO = Path(__file__).resolve().parents[3]
WORKSPACE = REPO.parent
HERE = Path(__file__).resolve().parent


def sha(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def write(p, d):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def main():
    source = WORKSPACE / 'rlm/reproduction/sources/longbench_v2.json'
    rows = json.loads(source.read_text(encoding='utf-8-sig'))
    known = json.loads((WORKSPACE / 'rlm/reproduction/samples/codeqa.json').read_text(encoding='utf-8'))['provenance']['id']
    candidates = [r for r in rows if r['domain'] == 'Code Repository Understanding' and r['sub_domain'] == 'Code repo QA']
    assert len(candidates) == 50 and len({r['_id'] for r in candidates}) == 50
    seed = '20261205-codeqa-v1:'
    selected = sorted((r for r in candidates if r['_id'] != known),
                      key=lambda r: hashlib.sha256((seed + r['_id']).encode()).hexdigest())[:2]
    records = []
    for i, row in enumerate(selected, 1):
        case = f'{i:02d}_' + row['_id']
        folder = HERE / 'cases' / case
        if folder.exists():
            raise FileExistsError('Refuse to overwrite prepared task: ' + case)
        public = folder / 'public'
        public.mkdir(parents=True)
        (public / 'context.txt').write_bytes(row['context'].encode('utf-8'))
        task = {k: row[k] for k in ('question', 'choice_A', 'choice_B', 'choice_C', 'choice_D')}
        write(public / 'question.json', task)
        write(folder / 'evaluator_only.json', {'id': row['_id'], 'answer': row['answer']})
        records.append({'case': case, 'id': row['_id'], 'difficulty': row['difficulty'],
                        'length': row['length'], 'context_characters': len(row['context']),
                        'context_sha256': sha(public / 'context.txt'), 'source_record_context_equal': True})
    artifacts = {str(p.relative_to(HERE)).replace('\\', '/'): sha(p) for p in sorted((HERE / 'cases').rglob('*')) if p.is_file()}
    revisions = json.loads((WORKSPACE / 'rlm/reproduction/sources/revisions.json').read_text(encoding='utf-8'))
    write(HERE / 'manifest.json', {'dataset': 'LongBench-v2 Code Repository Understanding / Code repo QA',
          'source': str(source), 'source_sha256': sha(source),
          'provenance': revisions['zai-org/LongBench-v2'], 'candidate_tasks': 50,
          'selection': 'First two SHA256(seed + id) ranks, excluding known prior RLM diagnostic; no outcome or length filtering',
          'seed': seed, 'excluded_known_diagnostic_ids': [known], 'records': records, 'artifacts': artifacts,
          'model_api_calls': 0, 'gold_exposed_to_agent': False})
    print(json.dumps(records, indent=2))


if __name__ == '__main__':
    main()
