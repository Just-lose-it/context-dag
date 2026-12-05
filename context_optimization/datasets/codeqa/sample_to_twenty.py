"""Freeze sixteen random unseen CodeQA IDs before preparing their task contents."""
from pathlib import Path
import hashlib
import json
import random
import secrets

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]


def read(p):
    return json.loads(p.read_text(encoding='utf-8'))


def write(p, value):
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def digest(p):
    return hashlib.sha256(p.read_bytes()).hexdigest()


def main():
    manifest_path = HERE / 'manifest.json'
    manifest = read(manifest_path)
    source = Path(manifest['source'])
    assert digest(source) == manifest['source_sha256']
    rows = json.loads(source.read_text(encoding='utf-8-sig'))
    pool = {r['_id']: r for r in rows if r['domain'] == 'Code Repository Understanding' and r['sub_domain'] == 'Code repo QA'}
    assert len(pool) == 50
    excluded = {r['id'] for r in manifest['records']} | set(manifest['excluded_known_diagnostic_ids'])
    for lock in (REPO / 'context_optimization/dag_loop_comparison/codeqa/runs').glob('*/experiment.lock.json'):
        for item in read(lock).get('plan', []):
            excluded.add(item['case'].split('_', 1)[1])
    candidates = sorted(set(pool) - excluded)
    seed = secrets.randbits(64)
    selected = random.Random(seed).sample(candidates, 16)
    round_name = 'round_03'
    selection_path = HERE / 'sampling' / (round_name + '.json')
    if selection_path.exists():
        raise FileExistsError('Selection already frozen; do not resample')
    archive = HERE / 'versions/manifest_before_round_03.json'
    archive.parent.mkdir(exist_ok=True)
    with archive.open('xb') as f:
        f.write(manifest_path.read_bytes())
    # Freeze IDs and the full eligible pool before any content-dependent processing.
    selection = {'round': round_name, 'method': 'random.Random(seed).sample(sorted(unseen_ids), 16)',
                 'seed': seed, 'candidate_ids': candidates, 'excluded_ids': sorted(excluded),
                 'selected_ids': selected, 'selection_before_model_runs': True,
                 'selection_filters': 'CodeQA membership and unused ID only; no answer, length or difficulty filtering',
                 'source_sha256': manifest['source_sha256']}
    write(selection_path, selection)
    start = max(int(r['case'].split('_', 1)[0]) for r in manifest['records']) + 1
    added = []
    for number, ident in enumerate(selected, start):
        row = pool[ident]
        case = f'{number:02d}_' + ident
        folder = HERE / 'cases' / case
        public = folder / 'public'
        public.mkdir(parents=True, exist_ok=False)
        (public / 'context.txt').write_bytes(row['context'].encode('utf-8'))
        write(public / 'question.json', {k: row[k] for k in ['question', 'choice_A', 'choice_B', 'choice_C', 'choice_D']})
        write(folder / 'evaluator_only.json', {'id': ident, 'answer': row['answer']})
        record = {'case': case, 'id': ident, 'difficulty': row['difficulty'], 'length': row['length'],
                  'context_characters': len(row['context']), 'context_sha256': digest(public / 'context.txt'),
                  'source_record_context_equal': True, 'sampling_round': round_name}
        added.append(record)
        for p in sorted(folder.rglob('*')):
            if p.is_file():
                manifest['artifacts'][str(p.relative_to(HERE)).replace('\\', '/')] = digest(p)
    for rel, expected in read(archive)['artifacts'].items():
        assert digest(HERE / rel) == expected
    manifest['records'].extend(added)
    manifest.setdefault('sampling_rounds', []).append({'path': str(selection_path.relative_to(HERE)).replace('\\', '/'),
                                                    'cases': [r['case'] for r in added]})
    manifest['artifacts'][str(selection_path.relative_to(HERE)).replace('\\', '/')] = digest(selection_path)
    write(manifest_path, manifest)
    print(json.dumps({'sampling': selection, 'prepared_records': added}, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
