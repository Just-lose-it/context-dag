"""Verify the Voting@5 extension and exact reuse of the committed three-sample pool."""
import argparse
import hashlib
import json
from pathlib import Path
from .extend import summary
from .runner import aggregate, HERE, USAGE_KEYS


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def audit(root):
    root = Path(root)
    protocol, total = read(root / 'protocol.json'), read(root / 'summary.json')
    reference_path = HERE / 'results.json'
    assert hashlib.sha256(reference_path.read_bytes()).hexdigest() == protocol['reference_sha256']
    assert hashlib.sha256((root / 'extend.py').read_bytes()).hexdigest() == protocol['source_sha256']
    if (root / 'RESUMED.json').exists():
        resumed = read(root / 'RESUMED.json')
        assert hashlib.sha256((root / 'resume_extend.py').read_bytes()).hexdigest() == resumed['controller_sha256']
    reference = read(reference_path)
    previous = {r['case']: r for r in reference['cases']}
    assert [r['case'] for r in total['cases']] == [r['case'] for r in protocol['selection']]
    assert len(total['cases']) == 50
    requests, hashed_files, superseded_requests = 0, 0, 0
    for row in total['cases']:
        old = previous[row['case']]
        assert row['samples'][:3] == old['samples'], row['case']
        assert [s['sample_index'] for s in row['samples']] == [1, 2, 3, 4, 5]
        assert len({s['worker_pid'] for s in row['samples'][3:]}) == 2
        first_original = read(HERE / Path(old['record']).parent / 'sample_01/provider/001.json')['request']
        for sample in row['samples'][3:]:
            folder = root / sample['replacement_record'] if sample.get('replacement_record') else root / row['case'] / ('sample_%02d' % sample['sample_index'])
            assert read(folder / 'result.json') == {k: v for k, v in sample.items() if k not in ('sample_index', 'worker_pid', 'replacement_record')}
            for name, digest in read(folder / 'hashes.json').items():
                assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
                hashed_files += 1
            environment = read(folder / 'environment.json')
            assert environment['gold_mounted'] is False and environment['network'] == 'none'
            assert environment['llm_helpers_enabled'] is False
            selected = next(x for x in protocol['selection'] if x['case'] == row['case'])
            assert environment['context_sha256'] == selected['context_sha256']
            assert hashlib.sha256(read(folder / 'task.json')['task'].encode()).hexdigest() == selected['task_sha256']
            calls = [read(p) for p in sorted((folder / 'provider').glob('*.json'))]
            assert calls[0]['request'] == first_original, ('Initial model input drift', row['case'])
            usage = {k: 0 for k in USAGE_KEYS}
            for call in calls:
                requests += 1
                assert 'response' in call
                assert call['response']['model'] == protocol['per_rollout_config']['model']
                for key in ('model', 'thinking', 'temperature', 'top_p', 'max_tokens'):
                    assert call['request'].get(key) == protocol['per_rollout_config'].get(key)
                for key in usage:
                    usage[key] += call['response'].get('usage', {}).get(key, 0) or 0
            assert usage == sample['usage'] and len(calls) == sample['model_calls']
        voted = aggregate(row['samples'])
        assert all(row[key] == value for key, value in voted.items())
        assert row['correct'] == (row['predicted'] is not None and row['predicted'] == row['expected'])
        for original in row.get('superseded_samples', []):
            folder = root / row['case'] / ('sample_%02d' % original['sample_index'])
            assert read(folder / 'result.json') == {k: v for k, v in original.items() if k not in ('sample_index', 'worker_pid')}
            assert original['error_type'] == 'TimeoutError'
            for name, digest in read(folder / 'hashes.json').items():
                assert hashlib.sha256((folder / name).read_bytes()).hexdigest() == digest
                hashed_files += 1
            for path in (folder / 'provider').glob('*.json'):
                call = read(path)
                assert 'response' in call
                assert call['request']['temperature'] == 1.0 and call['request']['top_p'] == 0.9
                superseded_requests += 1
    replay = summary(total['cases'])
    assert all(total[key] == value for key, value in replay.items())
    assert total['actual_incremental_model_calls'] == requests + superseded_requests
    return {'passed': True, 'questions': 50, 'reused_rollouts': 150, 'new_rollouts': 100,
            'checked_new_requests': requests, 'superseded_requests': superseded_requests,
            'actual_new_requests': requests + superseded_requests, 'checked_new_hashed_files': hashed_files,
            'initial_model_inputs_match_voting3': True, 'original_samples_unchanged': True,
            'correct': total['correct'], 'replacement_attempts': total['replacement_attempts'],
            'incremental_usage': total['incremental_usage'], 'actual_incremental_usage': total['actual_incremental_usage'],
            'total_usage': total['usage']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    result = audit(args.root)
    (args.root / 'audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result))


if __name__ == '__main__':
    main()
