"""Run one authorized CodeQA retry with the continuation copy, preserving evidence."""
from pathlib import Path
import hashlib
import importlib.util
import json
import os
import shutil
import sys
import time
import traceback

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[2]
if __name__ == '__main__':
    sys.modules['run_codeqa_retry'] = sys.modules[__name__]
sys.path[:0] = [str(HERE), str(REPO), str(REPO / 'src')]
from context_optimization._local.general_dag_continuation.general_dag import runtime as continuation

spec = importlib.util.spec_from_file_location('retry_experiment', REPO / 'context_optimization/experiments/codeqa/experiment.py')
experiment = importlib.util.module_from_spec(spec)
spec.loader.exec_module(experiment)
experiment.dag = continuation


def run_case(case, out, *, image_id=None):
    if os.name == 'nt' and not str(out).startswith('\\\\?\\'):
        out = Path('\\\\?\\' + str(out.resolve()))
    from codeqa_policy import policy
    from case_execution import run_arm
    experiment.policy = policy
    config = experiment.read(HERE / 'codeqa_config.json')
    assert config['thinking'] == {'type': 'disabled'}
    assert config['max_model_calls'] == 64
    assert os.environ.get(config['model']['api_key_env'])
    experiment.verify_data(experiment.DATA)
    out.mkdir(parents=True, exist_ok=False)
    print('OUTPUT=' + str(out), flush=True)
    experiment.write(out / 'config.json', config)
    paths = [Path(__file__), HERE / 'codeqa_policy.py', HERE / 'case_execution.py', HERE / 'codeqa_config.json', HERE / 'run_codeqa_batch.py', HERE / 'run_wrong_cases.py', *experiment.source_paths(), Path(continuation.__file__).with_name('legacy_runtime.py'), Path(continuation.__file__).with_name('response_utils.py')]
    hashes = {}
    for path in dict.fromkeys(paths):
        rel = path.relative_to(REPO)
        dest = out / 'source_snapshot' / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(path, dest)
        hashes[rel.as_posix()] = hashlib.sha256(path.read_bytes()).hexdigest()
    experiment.write(out / 'provenance.json', {
        'case': case, 'runtime': str(Path(continuation.__file__).relative_to(REPO)),
        'source_sha256': hashes, 'manifest_sha256': experiment.digest(experiment.DATA / 'manifest.json'),
        'scope': 'Independent continuation run; frozen historical experiment lock is not applicable to this modified runtime.',
        'prompts': {name: getattr(continuation, name) for name in ('WORKER_PROMPT', 'SUMMARY_PROMPT', 'FINALIZER_PROMPT', 'ROOT_TASK', 'TOOL_NOTE')},
    })
    image = image_id if image_id is not None else experiment.read(experiment.DATA / 'environment_preflight.json')['records'][0]['image_id']
    try:
        result = run_arm(case, 'general_dag', out / case / 'general_dag', config, image)
    except Exception as exc:
        result = {'status': 'infrastructure_failure', 'case': case, 'error': type(exc).__name__ + ': ' + str(exc)}
        (out / 'error.txt').write_text(traceback.format_exc(), encoding='utf-8')
    experiment.write(out / 'summary.json', result)
    secret = os.environ[config['model']['api_key_env']].encode()
    assert all(secret not in p.read_bytes() for p in out.rglob('*') if p.is_file())
    experiment.write(out / 'credential_check.json', {'credential_persisted': False})
    print(json.dumps(result, ensure_ascii=False), flush=True)
    return result


def main():
    run_case('01_66f57379821e116aacb33b7a', HERE / 'runs' / time.strftime('%Y%m%d_%H%M%S'))


if __name__ == '__main__':
    main()
