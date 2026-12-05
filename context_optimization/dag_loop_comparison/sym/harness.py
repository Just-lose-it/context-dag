"""Shared isolated environment and independent official-test evaluation."""
from pathlib import Path
import hashlib
import json
import subprocess
import uuid
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[3]
HERE = Path(__file__).resolve().parent
DATA = REPO / 'context_optimization/datasets/swe_gym/dag_loop'


def read(p):
    return json.loads(Path(p).read_text(encoding='utf-8'))


def write(p, value):
    p = Path(p)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(value, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')


def digest(p):
    return hashlib.sha256(Path(p).read_bytes()).hexdigest()


class Docker:
    def __init__(self, image):
        self.image = image
        self.owned = []

    def call(self, args, *, input=None, check=True, timeout=300):
        p = subprocess.run(['docker', *args], input=input.encode() if isinstance(input, str) else input,
                           capture_output=True, timeout=timeout)
        p.stdout = p.stdout.decode('utf-8', errors='replace').replace('\r\n', '\n')
        p.stderr = p.stderr.decode('utf-8', errors='replace').replace('\r\n', '\n')
        if check and p.returncode:
            raise RuntimeError('Docker failed: ' + p.stderr[-2500:] + p.stdout[-1000:])
        return p

    def start(self, network='none'):
        name = 'dag-loop-' + uuid.uuid4().hex[:12]
        self.call(['run', '-d', '--name', name, '--network', network, '--cap-drop', 'ALL',
                   '--security-opt', 'no-new-privileges', '--pids-limit', '256', '--memory', '3g',
                   '--cpus', '2', self.image])
        self.owned.append(name)
        return name

    def exec(self, name, args, **kw):
        return self.call(['exec', '-i', name, *args], **kw)

    def clean(self, name, commit):
        # Only disposable containers created by this object; never touch host paths.
        if name not in self.owned:
            raise ValueError('Not an owned disposable container')
        self.exec(name, ['git', 'reset', '--hard', commit])
        script = '''from pathlib import Path
import subprocess
root=Path('/testbed').resolve()
assert root != Path('/') and (root/'.git').exists()
files=subprocess.check_output(['git','-c','safe.directory=/testbed','ls-files','--others','--exclude-standard','-z']).decode().split('\\0')
for f in filter(None,files):
 p=root/f
 assert p.resolve().is_relative_to(root), f
 if p.is_file() or p.is_symlink(): p.unlink()
for f in ('/tmp/pilot-editor-undo.json',):
 p=Path(f)
 if p.is_file(): p.unlink()
'''
        # Container Python can predate is_relative_to; use commonpath instead.
        script = script.replace("p.resolve().is_relative_to(root)", "__import__('os').path.commonpath([str(p.resolve()),str(root)]) == str(root)")
        self.exec(name, ['python', '-c', script])
        self.call(['exec', '-i', '--user', '0', name, 'python', '-c',
                   "from pathlib import Path\nfor f in ('/opt/prefix_edits.json','/opt/replay.py'):\n p=Path(f)\n if p.is_file(): p.unlink()"])
        state = self.exec(name, ['git', 'status', '--porcelain']).stdout
        actual = self.exec(name, ['git', 'rev-parse', 'HEAD']).stdout.strip()
        if state.strip() or actual != commit:
            raise RuntimeError('Repository is not a clean original base: ' + state)
        return {'commit': actual, 'git_status': state, 'history_supplied': False}

    def close(self):
        for name in self.owned:
            self.call(['rm', '-f', name], check=False, timeout=30)

    def isolate_history(self, name, commit):
        """Keep only the original commit/tree, excluding later Git objects/refs."""
        if name not in self.owned:
            raise ValueError('Not an owned disposable container')
        self.exec(name, ['git', 'checkout', '--detach', commit])
        refs = self.exec(name, ['git', 'for-each-ref', '--format=%(refname)']).stdout.splitlines()
        for ref in refs:
            self.exec(name, ['git', 'update-ref', '-d', ref])
        self.exec(name, ['python', '-c',
                        "from pathlib import Path; Path('.git/shallow').write_text(" + repr(commit + '\n') + ")"])
        self.exec(name, ['git', 'reflog', 'expire', '--expire=now', '--all'])
        self.exec(name, ['git', 'gc', '--prune=now'], timeout=180)
        self.exec(name, ['git', 'config', 'core.logAllRefUpdates', 'false'])


def evaluate(docker, task, evaluator, patch, output):
    output = Path(output)
    output.mkdir(parents=True, exist_ok=False)
    name = docker.start()
    docker.clean(name, task['base_commit'])
    for label, text in [('candidate', patch), ('tests', evaluator['test_patch'])]:
        if text:
            p = docker.exec(name, ['git', 'apply', '--whitespace=nowarn', '-'], input=text, check=False)
            if p.returncode:
                result = {'status': label + '_patch_apply_error', 'stderr': p.stderr}
                write(output / 'score.json', result)
                return result
    tests = task['test_ids']
    p = docker.exec(name, ['timeout', '-k', '5s', '240s', 'python', '-m', 'pytest', '-q',
                          '-o', 'addopts=', '--junitxml=/tmp/dag-loop.xml', *tests], check=False, timeout=260)
    (output / 'pytest.txt').write_text(p.stdout + p.stderr, encoding='utf-8')
    xml = docker.exec(name, ['cat', '/tmp/dag-loop.xml'], check=False)
    result = {'status': 'harness_error', 'returncode': p.returncode}
    if not xml.returncode:
        (output / 'junit.xml').write_text(xml.stdout, encoding='utf-8')
        nodes = ET.fromstring(xml.stdout).findall('.//testcase')
        failed = [n.attrib.get('name') for n in nodes if n.find('failure') is not None]
        errors = sum(n.find('error') is not None for n in nodes)
        skipped = sum(n.find('skipped') is not None for n in nodes)
        # Test selectors are expanded during preparation to exact pytest IDs.
        expected = [i.split('::')[-1] for i in tests]
        actual = [n.attrib.get('name') for n in nodes]
        valid = sorted(actual) == sorted(expected) and not errors and not skipped and p.returncode in (0, 1)
        targets = {i.split('::')[-1] for i in task['target_test_ids']}
        result.update(status='scored' if valid else 'harness_error', tests=len(nodes),
                      expected_tests=len(tests), failures=len(failed), failed_names=failed,
                      errors=errors, skipped=skipped,
                      target_passed=valid and not (set(failed) & targets),
                      regression_passed=valid and not (set(failed) - targets),
                      task_completed=valid and not failed and p.returncode == 0)
    write(output / 'score.json', result)
    return result


def env_tools():
    raw = read(REPO / 'context_optimization/datasets/swe_gym/selection/cases/10_pydantic__pydantic-8511/handoff_prefix_normalized.json')['tools']
    from context_optimization.handoff_study.adapters.swe_gym.runtime import environment_tools
    tools = [t for t in environment_tools(raw) if t['function']['name'] != 'finish']
    for t in tools:
        if t['function']['name'] == 'execute_bash':
            t['function']['description'] = 'Run bash in /testbed in an isolated Linux container, timeout 90 seconds, network disabled. No persistent sessions.'
        else:
            t['function']['description'] += ' Use absolute paths under /testbed.'
    return tools
