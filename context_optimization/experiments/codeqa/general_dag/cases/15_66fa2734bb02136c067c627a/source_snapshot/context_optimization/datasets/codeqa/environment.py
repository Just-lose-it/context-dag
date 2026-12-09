"""CodeQA read-only task mounts and isolated execution environment."""
import json
import subprocess
import uuid
from .data import DATA_ROOT as DATA
from context_optimization.experiment_support.io import read


class Sandbox:
    def __init__(self, case, image_id):
        self.case, self.image_id, self.name = case, image_id, None

    def call(self, args, *, input=None, check=True, timeout=120):
        p = subprocess.run(['docker', *args], input=input.encode() if isinstance(input, str) else input,
                           capture_output=True, timeout=timeout)
        p.stdout = p.stdout.decode('utf-8', errors='replace')
        p.stderr = p.stderr.decode('utf-8', errors='replace')
        if check and p.returncode:
            raise RuntimeError('Docker command failed: ' + p.stderr[-2000:])
        return p

    def start(self):
        self.name = 'codeqa-pair-' + uuid.uuid4().hex[:12]
        public = (DATA / 'cases' / self.case / 'public').resolve()
        editor = (DATA / 'editor.py').resolve()
        self.call(['run', '-d', '--name', self.name, '--network', 'none', '--read-only',
                   '--user', '65534:65534', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
                   '--pids-limit', '128', '--memory', '1g', '--cpus', '2',
                   '--tmpfs', '/testbed:rw,uid=65534,gid=65534,size=134217728',
                   '--tmpfs', '/tmp:rw,uid=65534,gid=65534,size=67108864',
                   '--mount', 'type=bind,source=' + str(public) + ',target=/testbed/input,readonly',
                   '--mount', 'type=bind,source=' + str(editor) + ',target=/opt/editor.py,readonly',
                   '--workdir', '/testbed', '--entrypoint', 'python', self.image_id,
                   '-c', 'import time; time.sleep(86400)'])
        expected = read(DATA / 'manifest.json')
        row = next(r for r in expected['records'] if r['case'] == self.case)
        actual = self.call(['exec', self.name, 'python', '-c',
                            "import hashlib;print(hashlib.sha256(open('/testbed/input/context.txt','rb').read()).hexdigest())"]).stdout.strip()
        if actual != row['context_sha256']:
            raise RuntimeError('Mounted context checksum differs')
        return {'context_sha256': actual, 'image_id': self.image_id, 'network': 'none',
                'input_mount_readonly': True, 'gold_mounted': False, 'host_workspace_mounted': False}

    def execute(self, name, args):
        if name == 'execute_bash':
            command = "import subprocess,sys\np=subprocess.run(['bash','-lc',sys.argv[1]],capture_output=True,timeout=90)\nsys.stdout.buffer.write(p.stdout);sys.stderr.buffer.write(p.stderr);sys.exit(p.returncode)"
            p = self.call(['exec', '-i', self.name, 'python', '-c', command, args['command']], check=False, timeout=105)
            return {'stdout': p.stdout[:24000], 'stderr': p.stderr[:12000], 'exit_code': p.returncode,
                    'output_clipped': len(p.stdout) > 24000 or len(p.stderr) > 12000}
        if name == 'str_replace_editor':
            p = self.call(['exec', '-i', self.name, 'python', '/opt/editor.py'], input=json.dumps(args), check=False)
            return json.loads(p.stdout) if not p.returncode else {'error': p.stderr}
        raise ValueError('Unknown tool')

    def close(self):
        if self.name:
            self.call(['rm', '-f', self.name], check=False, timeout=30)
