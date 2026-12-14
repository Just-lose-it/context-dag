"""Dataset-specific environments behind the unchanged bash/editor tool interface."""
import hashlib
import json
from pathlib import Path
import subprocess
import time
import uuid

ROOT=Path(__file__).resolve().parent
REPO=next(p for p in ROOT.parents if (p/'context_optimization').is_dir() and (p/'src').is_dir())


def read(p):return json.loads(Path(p).read_text(encoding='utf-8-sig'))
def write(p,x):Path(p).parent.mkdir(parents=True,exist_ok=True);Path(p).write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')


def command(args,*,input=None,check=True,timeout=120):
    result=subprocess.run(['docker',*args],input=input.encode() if isinstance(input,str) else input,capture_output=True,timeout=timeout)
    result.stdout=result.stdout.decode('utf-8',errors='replace');result.stderr=result.stderr.decode('utf-8',errors='replace')
    if check and result.returncode:raise RuntimeError('Docker: '+(result.stderr+result.stdout)[-2000:])
    return result


class FileBox:
    def __init__(self,case,image,out):self.case,self.image,self.out,self.name=case,image,out,None
    def start(self):
        public=Path(self.case['public_dir']);archive=public/'data.tar.gz'
        assert hashlib.sha256(archive.read_bytes()).hexdigest()==self.case['public_archive_sha256']
        self.name='pattern-scout-'+uuid.uuid4().hex[:12]
        script=("import time,tarfile;from pathlib import Path;p=Path('/testbed/data');p.mkdir();"
            "a=tarfile.open('/testbed/input/data.tar.gz');"
            "assert all(m.isfile() and not m.name.startswith('/') and '..' not in Path(m.name).parts for m in a.getmembers());"
            "a.extractall(p,filter='data');[d.chmod(0o555) for d in p.rglob('*') if d.is_dir()];p.chmod(0o555);"
            "Path('/tmp/pattern-ready').touch();time.sleep(86400)")
        command(['run','-d','--name',self.name,'--network','none','--read-only','--user','0:0',
            '--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','1g','--cpus','2',
            '--tmpfs','/testbed:rw,uid=65534,gid=65534,mode=1777,size=134217728',
            '--tmpfs','/tmp:rw,uid=65534,gid=65534,mode=1777,size=67108864',
            '--mount',f'type=bind,source={public},target=/testbed/input,readonly',
            '--mount',f'type=bind,source={ROOT / "tools/editor.py"},target=/opt/editor.py,readonly',
            '--workdir','/testbed','--entrypoint','python',self.image,'-c',script])
        command(['exec','--user','65534:65534',self.name,'python','-c',
            "import time;from pathlib import Path\nfor i in range(300):\n if Path('/tmp/pattern-ready').exists():break\n time.sleep(0.1)\nelse:raise RuntimeError('Input not ready')"],timeout=40)
        actual=json.loads(command(['exec','--user','65534:65534',self.name,'python','-c',
            "import hashlib,json;from pathlib import Path;p=Path('/testbed/data');print(json.dumps({str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob('*') if f.is_file()}))"]).stdout)
        assert actual==self.case['files_sha256']
        return dict(network='none',model_tool_user='65534:65534',input_hashes_match=True,evaluator_mounted=False,image=self.image)
    def execute(self,name,args):
        if name=='execute_bash':
            script="import subprocess,sys\np=subprocess.run(['bash','-lc',sys.argv[1]],capture_output=True,timeout=90)\nsys.stdout.buffer.write(p.stdout);sys.stderr.buffer.write(p.stderr);sys.exit(p.returncode)"
            p=command(['exec','--user','65534:65534','-i',self.name,'python','-c',script,args['command']],check=False,timeout=105)
            return dict(stdout=p.stdout[:24000],stderr=p.stderr[:12000],exit_code=p.returncode,output_clipped=len(p.stdout)>24000 or len(p.stderr)>12000)
        if name=='str_replace_editor':
            p=command(['exec','--user','65534:65534','-i',self.name,'python','/opt/editor.py'],input=json.dumps(args),check=False)
            return json.loads(p.stdout) if p.returncode==0 else {'error':p.stderr}
        raise ValueError('Unknown environment tool')
    def capture(self):
        artifact=self.case.get('artifact') or {'code':'solution.py','plan':'plan.json'}.get(self.case['kind'])
        if not artifact:return None
        p=command(['exec','--user','65534:65534',self.name,'cat','/testbed/'+artifact],check=False)
        if p.returncode:return None
        (self.out/artifact).write_text(p.stdout,encoding='utf-8');return p.stdout
    def close(self):
        if self.name:command(['rm','-f',self.name],check=False,timeout=30)


class SWEBox:
    def __init__(self,case,image,out):
        from tools import swe_environment as swe
        swe.REPO=REPO;swe.DATA=REPO/'context_optimization/datasets/swe_gym/dag_loop'
        self.support=swe;self.case=case;self.out=out
        self.private=read(Path(case['public_dir']).parent/'evaluator_only.json')
        self.task=self.private['task'];self.docker=swe.Docker(self.task['image_id']);self.name=None
    def start(self):
        self.name=self.docker.start();state=self.docker.clean(self.name,self.task['base_commit'])
        self.docker.isolate_history(self.name,self.task['base_commit'])
        baseline=self.support.evaluate(self.docker,self.task,self.private['evaluator'],'',self.out/'baseline')
        if baseline!=self.private['expected_baseline']:raise RuntimeError('SWE baseline drift; no model calls allowed')
        return dict(**state,image=self.task['image_id'],network='none',baseline_verified=True,later_git_history_removed=True,evaluator_mounted=False)
    def execute(self,name,args):
        if name=='execute_bash':
            p=self.docker.exec(self.name,['timeout','-k','5s','90s','bash','-lc','cd /testbed && '+args['command']],check=False,timeout=110)
            return dict(stdout=p.stdout[:24000],stderr=p.stderr[:12000],exit_code=p.returncode,output_clipped=len(p.stdout)>24000 or len(p.stderr)>12000)
        if name=='str_replace_editor':
            p=self.docker.exec(self.name,['python',self.task['editor']],input=json.dumps(args),check=False)
            return json.loads(p.stdout) if p.returncode==0 else {'error':p.stderr}
        raise ValueError('Unknown environment tool')
    def capture(self):
        self.docker.exec(self.name,['git','add','-N','--',*self.task['product_paths']])
        patch=self.docker.exec(self.name,['git','diff','--binary',self.task['base_commit'],'--',*self.task['product_paths']]).stdout
        (self.out/'candidate.patch').write_text(patch,encoding='utf-8');return patch
    def score(self,patch):
        return self.support.evaluate(self.docker,self.task,self.private['evaluator'],patch or '',self.out/'evaluation')
    def close(self):self.docker.close()


def evaluate_code(code,tests,image,out):
    image=read(ROOT/'grader_image.json')['image_id']
    script=("import io,json,unittest\nns={'__name__':'candidate_module'}\n"
        +f"exec(compile({code!r},'solution.py','exec'),ns)\nexec(compile({tests!r},'hidden_tests.py','exec'),ns)\n"
        +"stream=io.StringIO();suite=unittest.defaultTestLoader.loadTestsFromTestCase(ns['TestCases']);"
         "r=unittest.TextTestRunner(stream=stream,verbosity=2).run(suite);print(stream.getvalue());"
         "print('EVAL_RESULT '+json.dumps({'success':r.wasSuccessful(),'tests':r.testsRun,'failures':len(r.failures),'errors':len(r.errors)}))\n")
    p=command(['run','--rm','-i','--network','none','--read-only','--user','65534:65534',
        '--cap-drop','ALL','--security-opt','no-new-privileges','--memory','1g','--cpus','2','--pids-limit','128',
        '--tmpfs','/testbed:rw,uid=65534,gid=65534,mode=1777,size=134217728',
        '--tmpfs','/tmp:rw,uid=65534,gid=65534,mode=1777,size=67108864',
        '--workdir','/testbed','--entrypoint','python',image,'-'],input=script,check=False,timeout=120)
    out.mkdir(parents=True,exist_ok=True);(out/'tests.txt').write_text(p.stdout+p.stderr,encoding='utf-8')
    line=next((x for x in reversed(p.stdout.splitlines()) if x.startswith('EVAL_RESULT ')),None)
    return json.loads(line[len('EVAL_RESULT '):]) if line else dict(success=False,status='candidate_or_test_execution_error',exit_code=p.returncode)
