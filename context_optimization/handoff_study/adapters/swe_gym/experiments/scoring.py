"""Reuse priority scoring, preserving Pydantic's original exact-output check."""
from context_optimization.handoff_study.adapters.swe_gym.priority_evaluation import score as priority_score


def score(docker, patch, out, label, config):
    result = priority_score(docker, patch, out, label, config)
    if not config['case'].startswith('10_') or result['status'] != 'scored':
        return result
    name = docker.start()
    if patch:
        docker.exec(name, ['git', 'reset', '--hard', config['base_commit']])
        applied = docker.exec(name, ['git', 'apply', '--whitespace=nowarn', '-'], input=patch, check=False)
        if applied.returncode:
            return {'status': 'patch_apply_error', 'stderr': applied.stderr}
    repro = docker.exec(name, ['timeout', '30s', 'python', 'reproduce_error.py'], check=False)
    (out / (label + '_original_reproduction.txt')).write_text(repro.stdout + repro.stderr, encoding='utf-8')
    passed = repro.returncode == 0 and repro.stdout.strip() == 'x(y=3) a(b=1)'
    result.update(original_reproduction_passed=passed, original_reproduction_exit=repro.returncode,
                  original_reproduction_applicable=True,
                  task_completed=result['all_official_passed'] and passed)
    return result
