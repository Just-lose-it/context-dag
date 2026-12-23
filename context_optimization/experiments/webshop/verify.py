"""Verify the fixed 30-task cohort offline, including every archived raw byte."""
from collections import Counter
import hashlib
import json
from pathlib import Path
import zipfile

HERE = Path(__file__).resolve().parent
METHODS = ('react', 'voting', 'llmcompiler', 'dag', 'rlm')


def verify():
    expected = json.loads((HERE / 'original_files.json').read_text(encoding='utf-8'))
    grouped = {}
    for key, digest in expected.items():
        archive, member = key.split('!', 1)
        grouped.setdefault(archive, {})[member] = digest
    results = json.loads((HERE / 'results.json').read_text(encoding='utf-8'))
    summary = json.loads((HERE / 'summary.json').read_text(encoding='utf-8'))
    selection = json.loads((HERE / 'selection.json').read_text(encoding='utf-8'))['records']
    assert [r['number'] for r in results] == list(range(1, 31))
    assert [r['case'] for r in results] == list(range(30))
    assert len(selection) == 270
    assert len({(r['case'], r['method'], r['sample']) for r in selection}) == 270
    count = 0
    for archive, members in grouped.items():
        with zipfile.ZipFile(HERE / archive) as records:
            assert set(records.namelist()) == set(members), archive
            for member, digest in members.items():
                assert hashlib.sha256(records.read(member)).hexdigest() == digest, (archive, member)
                count += 1
    for case in results:
        with zipfile.ZipFile(HERE / case['records']) as records:
            case_rows = [r for r in selection if r['case'] == case['case']]
            assert len(case_rows) == 9
            for row in case_rows:
                prefix = row['archive_prefix']
                native = json.loads(records.read(prefix + '/episode/result.json'))
                assert native == row['original_selection_record']['result']
                prompts = json.loads(records.read(prefix + '/full_prompts.json'))
                task = json.loads(records.read(prefix + '/preflight_initial_observation.json'))['observation']
                expected_task = json.loads((HERE / 'cases' / Path(case['records']).parent.name / 'task.json').read_text(encoding='utf-8'))
                assert hashlib.sha256(task.encode('utf-8')).hexdigest() == expected_task['initial_observation_sha256']
                instruction_forms = [case['instruction'], json.dumps(case['instruction'], ensure_ascii=False)[1:-1]]
                assert any(text in (message.get('content') or '') for message in prompts[0]['request']['messages'] for text in instruction_forms), (case['case'], row['method'])
                raw = [n for n in records.namelist() if n.startswith(prefix + '/episode/provider/')
                       and n.endswith('.json') and not n.endswith('_error.json')]
                assert len(prompts) == len(raw) == native['model_calls']
                assert native['model_calls'] <= 100 and native['environment_calls'] <= 100
                assert native.get('real_environment_calls', 0) <= 50
                if row['method'] == 'rlm':
                    decisions = {n.split('/rlm/')[1].split('/')[0] for n in records.namelist()
                                 if n.startswith(prefix + '/episode/rlm/')}
                    assert decisions == {'decision_000'}
                visible = case['methods'][row['method']] if row['sample'] == 1 else case['react_samples'][row['sample'] - 1]
                assert visible['original_result'] == native
                assert visible['score'] == native['score']
            candidates = [(json.dumps(s['prediction'], sort_keys=True, ensure_ascii=False), s)
                          for s in case['react_samples'] if s.get('prediction')]
            counts = Counter(key for key, _ in candidates)
            winner = max(candidates, key=lambda p: counts[p[0]])[1] if candidates else None
            vote = case['methods']['react_trajectory_voting_5']
            assert vote['score'] == (winner['score'] if winner else 0)
            assert vote['winner_sample'] == (winner['sample'] if winner else None)
            assert vote['model_calls'] == sum(s['model_calls'] for s in case['react_samples'])
            assert vote['reported_tokens'] == sum(s['reported_tokens'] for s in case['react_samples'])
    for method in METHODS + ('react_trajectory_voting_5',):
        scores = [r['methods'][method]['score'] for r in results]
        assert abs(summary[method]['mean_score_100'] - 100 * sum(scores) / 30) < 1e-9
        assert summary[method]['full_success'] == sum(s == 1 for s in scores)
    for row in json.loads((HERE / 'source/native_manifest.json').read_text(encoding='utf-8')):
        assert hashlib.sha256((HERE / 'source' / row['snapshot']).read_bytes()).hexdigest() == row['sha256']
    dataset = HERE.parents[1] / 'datasets/webshop'
    server = json.loads((dataset / 'server_source_manifest.json').read_text(encoding='utf-8'))
    for row in server['files']:
        assert hashlib.sha256((dataset / 'server' / row['path']).read_bytes()).hexdigest() == row['sha256']
    frozen = HERE / 'source/adapter'
    for name in ('adapted/config.json', 'dag_adapted/dag_config.json', 'dag_adapted/core/runtime.py', 'dag_adapted/core/prompts_en.md', 'adapted/rlm_method.py', 'adapted/compiler_method.py'):
        assert (HERE / name).read_bytes() == (frozen / name).read_bytes(), name
    assert (dataset / 'environment.py').read_bytes() == (frozen / 'environment.py').read_bytes()
    for name, digest in json.loads((HERE / 'artifact_hashes.json').read_text(encoding='utf-8')).items():
        assert hashlib.sha256((HERE / name).read_bytes()).hexdigest() == digest, name
    return {'verified': True, 'cases': 30, 'selected_episodes': 270, 'raw_files': count,
            'case_archives': len(grouped), 'score_and_vote_recomputed': True,
            'model_calls_match_complete_requests_and_raw_responses': True,
            'rlm_single_completion_cases': 30, 'new_model_calls': 0}


if __name__ == '__main__':
    print(json.dumps(verify(), ensure_ascii=False, indent=2))
