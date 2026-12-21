"""Node-local persistent RLM REPL processes inside the read-only task container."""
import hashlib
import json
from pathlib import Path
from queue import Queue, Empty
import re
import subprocess
from threading import Lock, Thread

from context_optimization.datasets.codeqa.environment import Sandbox as BaseSandbox

HERE = Path(__file__).resolve().parent
from .codeqa_adapter import DATA
from .source_layout import CORE
VENDOR = CORE / 'rlm_repl_vendor'


def verify_vendor():
    manifest = json.loads((VENDOR / 'manifest.json').read_text(encoding='utf-8'))
    for name, expected in manifest['files'].items():
        if hashlib.sha256((VENDOR / name).read_bytes()).hexdigest() != expected:
            raise ValueError('RLM vendor source changed: ' + name)
    return manifest


class ReplProcess:
    def __init__(self, command, *, timeout=90, terminate=None):
        self.timeout, self.terminate = timeout, terminate
        self.lock, self.frames = Lock(), Queue()
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.PIPE, text=True, encoding='utf-8', errors='replace', bufsize=1)
        self.pid = None
        def read_frames():
            try:
                for line in self.process.stdout:
                    try:
                        self.frames.put(json.loads(line))
                    except ValueError:
                        self.frames.put({'type': 'error', 'error': 'Invalid REPL transport: ' + line[:500]})
            finally:
                self.frames.put({'type': 'eof'})
        Thread(target=read_frames, daemon=True).start()
        ready = self._receive()
        if ready.get('type') != 'ready':
            self.close()
            raise RuntimeError('REPL initialization failed: ' + str(ready))
        self.pid = ready['pid']
        self.context_chars = ready['context_chars']

    def _receive(self):
        try:
            frame = self.frames.get(timeout=self.timeout)
        except Empty:
            self.close()
            raise TimeoutError('REPL execution timed out; this node process was stopped') from None
        if frame.get('type') == 'eof':
            self.process.wait(timeout=3)
            raise RuntimeError('REPL process exited: ' + self.process.stderr.read()[-2000:])
        return frame

    def execute(self, code):
        with self.lock:
            self.process.stdin.write(json.dumps({'op': 'execute', 'code': code}) + '\n')
            self.process.stdin.flush()
            frame = self._receive()
            if frame.get('type') != 'result':
                raise RuntimeError('REPL protocol error: ' + str(frame))
            return frame

    def close(self):
        if self.process.poll() is None:
            try:
                self.process.stdin.write('{"op":"close"}\n')
                self.process.stdin.flush()
                self.process.wait(timeout=2)
            except (OSError, ValueError, subprocess.TimeoutExpired):
                if self.terminate and self.pid:
                    self.terminate(self.pid)
                self.process.kill()
                self.process.wait(timeout=3)
        for stream in [self.process.stdin, self.process.stdout, self.process.stderr]:
            if stream:
                stream.close()


class Sandbox(BaseSandbox):
    def __init__(self, case, image_id, log_dir=None):
        super().__init__(case, image_id)
        self.nodes, self.node_lock, self.counts = {}, Lock(), {}
        self.log_dir = Path(log_dir) if log_dir else None

    def start(self):
        import uuid
        manifest = verify_vendor()
        self.name = 'codeqa-repl-' + uuid.uuid4().hex[:12]
        public = (DATA / 'cases' / self.case / 'public').resolve()
        self.call(['run', '-d', '--name', self.name, '--network', 'none', '--read-only',
            '--user', '65534:65534', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
            '--pids-limit', '128', '--memory', '1g', '--cpus', '2',
            '--tmpfs', '/testbed:rw,uid=65534,gid=65534,size=134217728',
            '--tmpfs', '/tmp:rw,uid=65534,gid=65534,size=134217728',
            '--mount', 'type=bind,source=' + str(public) + ',target=/testbed/input,readonly',
            '--mount', 'type=bind,source=' + str(VENDOR.resolve()) + ',target=/opt/rlm_vendor,readonly',
            '--mount', 'type=bind,source=' + str((CORE / 'repl_bridge.py').resolve()) + ',target=/opt/repl_bridge.py,readonly',
            '--workdir', '/testbed', '--entrypoint', 'python', self.image_id,
            '-c', 'import time;time.sleep(86400)'])
        expected = next(r for r in json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))['records'] if r['case'] == self.case)['context_sha256']
        actual = self.call(['exec', self.name, 'python', '-c',
            "import hashlib;print(hashlib.sha256(open('/testbed/input/context.txt','rb').read()).hexdigest())"]).stdout.strip()
        if actual != expected:
            raise RuntimeError('Mounted context checksum differs')
        return {'context_sha256': actual, 'image_id': self.image_id, 'network': 'none',
            'input_mount_readonly': True, 'gold_mounted': False, 'host_workspace_mounted': False,
            'repl_commit': manifest['commit'], 'repl_per_node_process': True, 'llm_helpers_enabled': False}

    def execute_for_node(self, node_id, name, args):
        if name != 'repl' or set(args) != {'code'} or not isinstance(args['code'], str):
            raise ValueError('Only repl with Python code is available')
        if not re.fullmatch('[A-Z]+', node_id):
            raise ValueError('Invalid node ID')
        with self.node_lock:
            process = self.nodes.get(node_id)
            if process is None:
                def terminate(pid):
                    self.call(['exec', self.name, 'python', '-c',
                        'import os,signal,sys;os.kill(int(sys.argv[1]),signal.SIGKILL)', str(pid)], check=False)
                process = ReplProcess(['docker', 'exec', '-i', self.name, 'python', '/opt/repl_bridge.py',
                    '--vendor', '/opt/rlm_vendor', '--context', '/testbed/input/context.txt'], terminate=terminate)
                self.nodes[node_id] = process
        frame = process.execute(args['code'])
        self.counts[node_id] = self.counts.get(node_id, 0) + 1
        relative = Path(node_id) / ('exec_%03d.json' % self.counts[node_id])
        if self.log_dir:
            target = self.log_dir / relative
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(json.dumps(frame['raw'], ensure_ascii=False, indent=2), encoding='utf-8')
        return {'output': frame['output'], 'raw_trajectory_ref': 'repl/' + relative.as_posix()}

    def execute(self, name, args):
        raise ValueError('REPL execution requires a node ID')

    def close_node(self, node_id):
        with self.node_lock:
            process = self.nodes.pop(node_id, None)
        if process:
            process.close()

    def close(self):
        try:
            for node_id in list(self.nodes):
                self.close_node(node_id)
        finally:
            super().close()
