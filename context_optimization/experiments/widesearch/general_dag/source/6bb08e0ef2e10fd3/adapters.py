from pathlib import Path
import json,shutil,time,uuid,hashlib,urllib.parse,ipaddress,socket,subprocess,ast
import sandbox
from sandbox import FileBox,command,read,write
ROOT=Path(__file__).resolve().parent;DATA=Path('D:/datasets/scope_handoff_20261210')
def rpc(container,route,payload):
 script="import urllib.request,json,sys;data=sys.stdin.buffer.read();r=urllib.request.urlopen(urllib.request.Request('http://127.0.0.1:8123/'+sys.argv[1],data=data,headers={'Content-Type':'application/json'}),timeout=90);sys.stdout.buffer.write(r.read())"
 p=command(['exec','-i',container,'python','-c',script,route],input=json.dumps(payload),check=False,timeout=105)
 if p.returncode:raise RuntimeError(p.stderr[-2000:])
 return json.loads(p.stdout)
def valid_url(url):
 u=urllib.parse.urlsplit(url)
 if u.scheme not in ('http','https') or not u.hostname or u.username or u.password:raise ValueError('Only public HTTP(S) source URLs')
 if u.hostname.lower() in ('huggingface.co','raw.githubusercontent.com','github.com','datasets-server.huggingface.co'):raise ValueError('Benchmark repositories and gold-answer hosts are excluded from web evidence')
 if u.hostname.lower()=='localhost' or u.hostname.lower().endswith(('.localhost','.local','.internal')):raise ValueError('Nonpublic hostname rejected')
 try:literal=ipaddress.ip_address(u.hostname)
 except ValueError:literal=None
 if literal is not None and not literal.is_global:raise ValueError('Nonpublic literal address rejected')
 # Public DNS names are resolved by the purpose-built web service, whose own network protections apply.
 # Host DNS here is proxy-mapped and cannot establish the target website address.
 return url
class BenchBox(FileBox):
 def __init__(self,*args):super().__init__(*args);self.backend=None
 def start(self):
  if self.case['dataset']=='Spider2-DBT':return self.start_dbt()
  env=super().start()
  if self.case['dataset']=='AppWorld':
   native=DATA/'appworld_native';(native/'experiments/outputs').mkdir(parents=True,exist_ok=True)
   state=self.out/'native_state';state.mkdir(parents=True,exist_ok=True)
   self.backend='scope-app-'+uuid.uuid4().hex[:12]
   command(['run','-d','--name',self.backend,'--network','none','--read-only','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','1g','--cpus','2','--pids-limit','128','--tmpfs','/tmp:rw,size=67108864','--mount',f'type=bind,source={native},target=/world,readonly','--mount',f'type=bind,source={state},target=/world/experiments/outputs','--mount',f'type=bind,source={ROOT/"tools/app_backend.py"},target=/backend.py,readonly','--env','APPWORLD_ROOT=/world','--env','BENCH_TASK_ID='+self.case['native_task_id'],'--workdir','/world','context-scope-appworld:20261210','python','/backend.py'])
   for _ in range(100):
    p=command(['exec',self.backend,'test','-f','/tmp/appworld-ready'],check=False)
    if p.returncode==0:break
    time.sleep(.2)
   else:
    log=command(['logs',self.backend],check=False).stdout;raise RuntimeError('AppWorld startup failed: '+log[-2000:])
   public=rpc(self.backend,'public',{});assert public['instruction'] in self.case['question']
   raw=json.dumps(public,ensure_ascii=False,indent=2)
   p=command(['exec','-i',self.name,'python','-c',"import sys;open('/testbed/appworld_public.json','w').write(sys.stdin.read())"],input=raw)
   self.initial_grade=rpc(self.backend,'evaluate',{})
   write(self.out/'initial_native_grade.json',self.initial_grade)
   env.update(native_backend='appworld==0.1.3.post1',backend_image=command(['image','inspect','context-scope-appworld:20261210','--format','{{.Id}}']).stdout.strip(),simulated_world=True,public_metadata_sha256=hashlib.sha256(raw.encode()).hexdigest(),agent_has_no_native_private_files=True)
  if self.case['dataset']=='WideSearch':env.update(web_bridge='Explicit public search/read requests through unchanged execute_bash; purpose-built web tool serviced outside network-none container; requests and responses recorded',search_qualification='Required before paid calls')
  return env
 def start_dbt(self):
  public=Path(self.case['public_dir']);assert hashlib.sha256((public/'data.tar.gz').read_bytes()).hexdigest()==self.case['public_archive_sha256']
  src=Path(self.case['project_dir']).parent
  for rel,h in self.case['native_files_sha256'].items():assert hashlib.sha256((src/rel).read_bytes()).hexdigest()==h
  self.workspace=DATA/'dbt_workspaces'/uuid.uuid4().hex[:10];self.workspace.parent.mkdir(parents=True,exist_ok=True);shutil.copytree(self.case['project_dir'],self.workspace);db=Path(self.case['starting_db']);shutil.copyfile(db,self.workspace/db.name);write(self.out/'workspace_location.json',dict(path=str(self.workspace),reason='Short D-drive path preserves native project files without Windows MAX_PATH failures.'))
  self.name='scope-dbt-'+uuid.uuid4().hex[:12]
  script="import tarfile,time;from pathlib import Path;p=Path('/testbed/data');p.mkdir();a=tarfile.open('/testbed/input/data.tar.gz');assert all(m.isfile() and not m.name.startswith('/') and '..' not in Path(m.name).parts for m in a.getmembers());a.extractall(p,filter='data');p.chmod(0o555);Path('/tmp/pattern-ready').touch();time.sleep(86400)"
  command(['run','-d','--name',self.name,'--network','none','--read-only','--user','0:0','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','1g','--cpus','2','--tmpfs','/testbed:rw,uid=65534,gid=65534,mode=1777,size=134217728','--tmpfs','/tmp:rw,uid=65534,gid=65534,mode=1777,size=67108864','--mount',f'type=bind,source={public},target=/testbed/input,readonly','--mount',f'type=bind,source={ROOT/"tools/editor.py"},target=/opt/editor.py,readonly','--mount',f'type=bind,source={self.workspace},target=/testbed/project','--workdir','/testbed','--entrypoint','python','context-scope-dbt:20261210','-c',script])
  for _ in range(100):
   if command(['exec',self.name,'test','-f','/tmp/pattern-ready'],check=False).returncode==0:break
   time.sleep(.1)
  actual=json.loads(command(['exec',self.name,'python','-c',"from pathlib import Path;import hashlib,json;p=Path('/testbed/data');print(json.dumps({str(f.relative_to(p)):hashlib.sha256(f.read_bytes()).hexdigest() for f in p.rglob('*') if f.is_file()}))"]).stdout);assert actual==self.case['files_sha256']
  check=command(['exec',self.name,'python','-c',"import duckdb,sys; c=duckdb.connect(sys.argv[1],read_only=True);print(c.execute('show tables').fetchall());c.close()",'/testbed/project/'+db.name]);(self.out/'initial_tables.txt').write_text(check.stdout)
  return dict(network='none',input_hashes_match=True,native_project_hashes_match=True,agent_image=command(['image','inspect','context-scope-dbt:20261210','--format','{{.Id}}']).stdout.strip(),native_environment='DuckDB 1.2.2, dbt-duckdb 1.9.6, pandas 2.2.3; writable project bind mount for native DB output',evaluator_mounted=False,tool_schema_unchanged=True,memory='1g',cpus=2)
 def execute(self,name,args):
  result=super().execute(name,args)
  if name!='execute_bash' or result.get('exit_code')!=0:return result
  line=result['stdout'].strip()
  if not line.startswith('__BENCH_REQUEST__ '):return result
  try:
   payload=json.loads(line.removeprefix('__BENCH_REQUEST__ '))
   if payload['service']=='appworld':
    assert self.backend and self.case['dataset']=='AppWorld'
    value=rpc(self.backend,'execute',dict(code=payload['code']));return dict(stdout=str(value.get('output',value))[:24000],stderr='',exit_code=0,output_clipped=len(str(value))>24000)
   assert payload['service']=='web' and self.case['dataset']=='WideSearch'
   if payload['op']=='read':valid_url(payload['url'])
   else:assert payload['op']=='search' and 0<len(payload['query'])<=600
   bridge=ROOT/'research/web_bridge';bridge.mkdir(exist_ok=True);id=uuid.uuid4().hex
   write(bridge/(id+'.request.json'),dict(case=self.case['id'],request=payload))
   target=bridge/(id+'.response.json');start=time.monotonic()
   while not target.exists():
    if time.monotonic()-start>150:raise TimeoutError('Public web bridge did not return within 150 seconds')
    time.sleep(.2)
   value=read(target);raw=json.dumps(value,ensure_ascii=False);return dict(stdout=raw[:24000],stderr='',exit_code=0,output_clipped=len(raw)>24000)
  except Exception as e:return dict(stdout='',stderr=type(e).__name__+': '+str(e),exit_code=1,output_clipped=False)
 def capture(self):
  if self.case['dataset']=='Spider2-DBT':
   db=self.workspace/Path(self.case['starting_db']).name
   return dict(path=str(db),sha256=hashlib.sha256(db.read_bytes()).hexdigest(),bytes=db.stat().st_size)
  if self.case['dataset']=='AppWorld':return rpc(self.backend,'evaluate',{})
  return None
 def close(self):
  if self.backend:command(['rm','-f',self.backend],check=False,timeout=30);self.backend=None
  super().close()
