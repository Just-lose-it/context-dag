"""Prepare, verify and score DAG continuations. No API client is constructed.

CLI supports only prepare and baseline-only. A future authorized controller
must inject complete(messages, tools) into run_case; there is no paid-run CLI.
"""
from context_optimization.handoff_study.common.experiments import snapshot_code
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import argparse
from copy import deepcopy
import hashlib
import json
from pathlib import Path

from context_optimization.general_dag.runtime import Node
from context_optimization.handoff_study.adapters.swe_gym.handoff_v3 import validate
from .runtime import initial_messages, run, toolset
from .scoring import score

ROOT = Path(__file__).resolve().parent.parent
REPO_ROOT = ROOT.parents[3]
HERE = Path(__file__).resolve().parent
CASES = ('06_dask__dask-6749', '07_Project-MONAI__MONAI-5686',
         '10_pydantic__pydantic-8511', '15_getmoto__moto-5960', '20_conan-io__conan-15121')


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def write_new(path, value):
    with path.open('x', encoding='utf-8') as output:
        json.dump(value, output, ensure_ascii=False, indent=2)
        output.write('\n')


def prepare(out):
    """Freeze references and five exact first requests; never read credentials."""
    release = EXPERIMENTS_ROOT / 'swe_gym/_versions/v3_subgoal_handoff'
    frozen = read(release / 'release.lock.json')
    records = {r['case']: r for r in frozen['records']}
    ready = {r['case']: r for r in read(DATASETS_ROOT / 'swe_gym/environment_readiness/priority_six.lock.json')['records']}
    configs, requests = {}, {}
    dependencies = [HERE / 'runtime.py', HERE / 'driver.py', HERE / 'scoring.py',
                    (REPO_ROOT / 'context_optimization') / 'general_dag/runtime.py', ROOT / 'runtime.py',
                    ROOT / 'handoff_v3.py', ROOT / 'priority_evaluation.py',
                    ROOT / 'run_local_pilot.py',
                    ROOT.parents[1] / 'common/client.py', ROOT.parents[1] / 'common/io.py',
                    ROOT.parents[1] / 'common/legacy_dag.py',
                    ROOT.parents[1] / 'common/paths.py', ROOT.parents[1] / 'common/prompts.py',
                    ROOT.parents[1] / 'common/experiments.py']
    hashes = {str(p.relative_to(REPO_ROOT)): digest(p) for p in dependencies}
    hashes[str((release / 'release.lock.json').relative_to(REPO_ROOT))] = digest(release / 'release.lock.json')
    for case in CASES:
        item = records[case]
        bundle_path = DATASETS_ROOT / 'swe_gym/prepared' / case / 'bundle.json'
        summary_path = release / item['summary']
        if digest(bundle_path) != item['bundle_sha256'] or digest(summary_path) != item['summary_sha256']:
            raise RuntimeError('Frozen handoff changed: ' + case)
        bundle, summary = read(bundle_path), read(summary_path)
        validate(bundle, summary)
        source = EXPERIMENTS_ROOT / 'swe_gym' / ('pydantic-8511-five-arm-v1' if case.startswith('10_') else 'priority-five-v1-' + case)
        source_lock = source / 'experiment.lock.json'
        config = deepcopy(read(source_lock))
        if not ready[case]['ready'] or config['image_id'] != ready[case]['image_id'] or config['base_commit'] != ready[case]['commit']:
            raise RuntimeError('Readiness differs from original campaign: ' + case)
        # The immutable image already contains prefix edits and reproduction files.
        checkpoint = source / ('full_history' if case.startswith('10_') else config['order'][0]) / 'initial_tracked.patch'
        if not checkpoint.exists():
            raise RuntimeError('Missing original checkpoint snapshot: ' + str(checkpoint))
        config.update(methods=['general_dag_subgoals'], order=['general_dag_subgoals'],
                      max_nodes=12, max_workers=1, max_turns=24, max_environment_calls=30,
                      max_history_calls=6, expected_failures=ready[case]['expected_failures'],
                      product_paths=config.get('product_paths', ['pydantic']), editor='/opt/editor.py',
                      virtual_root=read(DATASETS_ROOT / 'swe_gym/environment_readiness' / case / 'manifest.json')['virtual_root'],
                      scope='Independent General DAG v1 condition; not v1/v2/v3 paired results.',
                      budget_policy='24 model calls / 30 environment calls / 6 history reads globally, including all DAG stages and consolidation; no retries or extensions.',
                      summary_cost_policy='Reuse v3 frozen local subgoal summaries; zero new summary API calls.',
                      context_policy='Full within-node transcripts retained; explicit source results cross contexts. This differs from v3 downstream residency.',
                      execution='Deterministic serial nodes, one shared isolated checkpoint; no parallel writes.',
                      evaluation='Existing priority evaluator; Pydantic additionally retains exact original reproduction output. Product diff relative to base includes checkpoint edits.')
        paths = {'bundle': bundle_path, 'summary': summary_path, 'original_config': source_lock,
                 'checkpoint': checkpoint,
                 'readiness': DATASETS_ROOT / 'swe_gym/environment_readiness' / case / 'readiness.json',
                 'manifest': DATASETS_ROOT / 'swe_gym/environment_readiness' / case / 'manifest.json',
                 'evaluator': (REPO_ROOT / 'context_optimization') / 'datasets/swe_gym/selection/cases' / case / 'evaluator_only/reference_and_tests.json'}
        expansions = DATASETS_ROOT / 'swe_gym/environment_readiness' / case / 'test_id_expansions.json'
        if expansions.exists():
            paths['test_id_expansions'] = expansions
        config['inputs'] = {k: {'path': str(p.relative_to(REPO_ROOT)), 'sha256': digest(p)} for k, p in paths.items()}
        config.pop('hashes', None)
        payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                   'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'],
                   'messages': initial_messages(bundle, summary, Node('A', 'Continue and complete the original coding task from this handoff.')),
                   'tools': toolset(bundle), 'tool_choice': 'auto'}
        configs[case], requests[case] = config, payload
    out.mkdir(parents=True, exist_ok=False)
    for case in CASES:
        folder = out / case
        folder.mkdir()
        write_new(folder / 'experiment.lock.json', configs[case])
        write_new(folder / 'first_request.offline.json', requests[case])
    manifest = {'version': 'general-dag-handoff-v1', 'status': 'prepared_offline_not_executed',
                'model_api_calls': 0, 'summary_api_calls': 0, 'cases': list(CASES),
                'implementation_hashes': hashes,
                'artifacts': {str(p.relative_to(out)): digest(p) for p in sorted(out.glob('*/*.json'))}}
    write_new(out / 'release.lock.json', manifest)
    return manifest


def load_case(release, case):
    if case not in CASES:
        raise ValueError('Case not in this five-case experiment')
    lock = read(release / 'release.lock.json')
    base = REPO_ROOT
    for path, sha in lock['implementation_hashes'].items():
        if digest(base / path) != sha:
            raise RuntimeError('Frozen implementation changed: ' + path)
    for path, sha in lock['artifacts'].items():
        if digest(release / path) != sha:
            raise RuntimeError('Prepared artifact changed: ' + path)
    config = read(release / case / 'experiment.lock.json')
    for record in config['inputs'].values():
        if digest(base / record['path']) != record['sha256']:
            raise RuntimeError('Frozen input changed: ' + record['path'])
    bundle = read(base / config['inputs']['bundle']['path'])
    summary = read(base / config['inputs']['summary']['path'])
    validate(bundle, summary)
    return config, bundle, summary


def default_docker(out):
    from context_optimization.handoff_study.adapters.swe_gym.run_local_pilot import Docker
    return Docker(out)


def verify_agent(docker, agent, config):
    if docker.exec(agent, ['git', 'rev-parse', 'HEAD']).stdout.strip() != config['base_commit']:
        raise RuntimeError('Wrong checkpoint commit')
    actual = docker.exec(agent, ['git', 'diff', '--binary']).stdout
    expected = (REPO_ROOT / config['inputs']['checkpoint']['path']).read_text(encoding='utf-8')
    if actual.replace('\r\n', '\n') != expected.replace('\r\n', '\n'):
        raise RuntimeError('Checkpoint product edits differ from original experiment')
    return actual


def verify_baseline(result, config):
    if (result['status'] != 'scored' or result['failures'] != config['expected_failures']
            or result['target_passed'] or not result['regression_passed']
            or result.get('original_reproduction_passed') is True):
        raise RuntimeError('Baseline no longer matches frozen experiment')


def run_case(release, case, out, *, complete=None, docker_factory=default_docker):
    """No complete means baseline-only, with zero model/API calls.

    complete is an externally authorized callback, not a client created here.
    Score results never enter the callback's messages or tools.
    """
    config, bundle, summary = load_case(release, case)
    out.mkdir(parents=True, exist_ok=False)
    snapshot_code(out, 'swe_gym')
    write_new(out / 'experiment.lock.json', config)
    docker = docker_factory(out)
    docker.image_id = config['image_id']
    observations = []
    model_records = []
    try:
        agent = docker.start()
        initial = verify_agent(docker, agent, config)
        (out / 'initial_tracked.patch').write_text(initial, encoding='utf-8')
        baseline = score(docker, '', out, 'baseline', config)
        write_new(out / 'baseline_score.json', baseline)
        verify_baseline(baseline, config)
        if complete is None:
            result = {'status': 'baseline_verified_no_model_called', 'model_api_calls': 0, 'baseline': baseline}
            write_new(out / 'result.json', result)
            return result

        def execute(name, args):
            if name == 'execute_bash':
                p = docker.exec(agent, ['timeout', '-k', '5s', '90s', 'bash', '-lc', args['command']], check=False, timeout=110)
                value = {'stdout': p.stdout[:24000], 'stderr': p.stderr[:12000], 'exit_code': p.returncode,
                         'output_clipped': len(p.stdout) > 24000 or len(p.stderr) > 12000}
            elif name == 'str_replace_editor':
                if args.get('command') == 'view' and args.get('path') == '/workspace':
                    value = {'observation': config['virtual_root']}
                else:
                    p = docker.exec(agent, ['python', config['editor']], input=json.dumps(args), check=False)
                    value = json.loads(p.stdout) if p.returncode == 0 else {'error': p.stderr}
            else:
                raise PermissionError('Unknown environment tool')
            item = {'tool': name, 'arguments': deepcopy(args), 'result': deepcopy(value)}
            observations.append(item)
            write_new(out / ('observation_%03d.json' % len(observations)), item)
            return value

        def recorded_complete(messages, tools):
            request = {k: config[k] for k in ('temperature', 'thinking')}
            request.update(model=config['model']['requested_model'], max_tokens=config['max_output_tokens'],
                           messages=messages, tools=tools, tool_choice='auto')
            index = len(model_records) + 1
            write_new(out / ('request_%03d.json' % index), request)
            record = {'request': request}
            model_records.append(record)
            response = complete(messages, tools)
            # Optional envelope allows the existing client controller to supply
            # actual usage without sending usage fields into node messages.
            if 'message' in response:
                record.update(usage=response.get('usage'), reply=response['message'])
            else:
                record.update(usage=None, reply=response)
            write_new(out / ('response_%03d.json' % index), record)
            if response.get('finish_reason') == 'length':
                raise RuntimeError('Truncated response; no partial tools executed')
            return record['reply']

        try:
            result = run(bundle, summary, recorded_complete, execute, environment_verified=True,
                         **{k: config[k] for k in ('max_turns', 'max_environment_calls', 'max_history_calls', 'max_nodes')})
            write_new(out / 'continuation.json', result)
        except Exception as error:
            result = {'status': 'execution_error', 'model_calls': len(model_records),
                      'environment_calls': len(observations), 'history_calls': None,
                      'dag_reads': None, 'spawn_calls': None, 'nodes': []}
            write_new(out / 'continuation_error.json', {'type': type(error).__name__, 'error': str(error)})
        finally:
            docker.exec(agent, ['git', 'add', '-N', '--', '.'], check=False)
            # Full base-relative product diff preserves Conan's existing edit.
            patch = docker.exec(agent, ['git', 'diff', config['base_commit'], '--binary', '--', *config['product_paths']]).stdout
            (out / 'candidate.patch').write_text(patch, encoding='utf-8')
        scored = score(docker, patch, out, 'candidate', config)
        write_new(out / 'score.json', scored)
        metrics = {k: result[k] for k in ('status', 'model_calls', 'environment_calls', 'history_calls', 'dag_reads', 'spawn_calls')}
        metrics.update(nodes=len(result['nodes']), score=scored, summary_api_calls=0)
        usages = [r.get('usage') for r in model_records]
        metrics['usage_complete'] = all(u is not None for u in usages)
        metrics['recorded_usage'] = {k: sum((u or {}).get(k, 0) for u in usages)
                                     for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
        write_new(out / 'metrics.json', metrics)
        return metrics
    except Exception as error:
        write_new(out / 'execution_error.json', {'type': type(error).__name__, 'error': str(error), 'task_scored': False})
        raise
    finally:
        docker.cleanup()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('action', choices=['prepare', 'baseline-only'])
    parser.add_argument('--release', type=Path, required=True)
    parser.add_argument('--case', choices=CASES)
    parser.add_argument('--output', type=Path)
    args = parser.parse_args()
    if args.action == 'prepare':
        prepare(args.release)
    else:
        if not args.case or not args.output:
            parser.error('baseline-only requires --case and --output (new directory)')
        run_case(args.release, args.case, args.output)


if __name__ == '__main__':
    main()
