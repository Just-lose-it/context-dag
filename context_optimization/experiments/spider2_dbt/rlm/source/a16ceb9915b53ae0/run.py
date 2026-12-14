"""Pinned RLM, two native DBT tasks, isolated REPL, shared root/sub budget."""
from pathlib import Path
import argparse
from collections import Counter
import concurrent.futures
import hashlib
import html
import io
import json
import queue
import re
import socket
import subprocess
import sys
import threading
import tarfile
import time
import traceback

ROOT = Path(__file__).resolve().parent
SOURCE = ROOT/'source'
DATA = Path('D:/datasets/rlm_spider_dbt_20261211')
sys.path.insert(0,str(SOURCE))
import adapters
import grading
from sandbox import command, read, write
from rlm import RLM
from rlm.core.comms_utils import socket_request
from rlm.core.types import REPLResult, RLMChatCompletion, QueryMetadata
from rlm.environments.base_env import BaseEnv
from rlm.logger import RLMLogger
import rlm.core.rlm as rlm_module
import openai

adapters.DATA = DATA

class Budget:
    def __init__(self, limit=100):
        self.limit, self.count = limit, 0
        self.lock = threading.Lock()

    def reserve(self):
        with self.lock:
            if self.count >= self.limit:
                raise RuntimeError('Global model-call budget exhausted (root + sub; 100)')
            self.count += 1
            return self.count

class RemoteREPL(BaseEnv):
    box = None
    out = None
    log = None

    def __init__(self,lm_handler_address,context_payload,depth=1,**kwargs):
        super().__init__(depth=depth)
        self.address = lm_handler_address
        archive=io.BytesIO()
        with tarfile.open(fileobj=archive,mode='w') as tar:
            tar.add(SOURCE/'rlm',arcname='rlm_code',filter=lambda i:None if '__pycache__' in i.name else i)
            tar.add(ROOT/'repl_server.py',arcname='repl_server.py')
        command(['exec','--user','65534:65534','-i',self.box.name,'python','-c',"import tarfile,sys;tarfile.open(fileobj=sys.stdin.buffer,mode='r|').extractall('/tmp',filter='data')"],input=archive.getvalue())
        self.proc = subprocess.Popen(['docker','exec','--user','65534:65534','-i',self.box.name,'python','-u','/tmp/repl_server.py'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.PIPE,text=True,encoding='utf-8',bufsize=1)
        self.messages = queue.Queue()
        self.stderr = []
        def reader():
            for line in self.proc.stdout:
                self.messages.put(line)
            self.messages.put(None)
        def errors():
            for line in self.proc.stderr:
                self.stderr.append(line)
        threading.Thread(target=reader,daemon=True).start()
        threading.Thread(target=errors,daemon=True).start()
        self.send({'op':'init','context':context_payload,'depth':depth})
        assert self.receive()['type']=='ready'

    def setup(self):
        pass

    def load_context(self, context_payload):
        raise RuntimeError('Nonpersistent single-task adapter initializes context exactly once')

    def send(self,value):
        self.proc.stdin.write(json.dumps(value,ensure_ascii=False)+'\n')
        self.proc.stdin.flush()

    def receive(self):
        while True:
            line = self.messages.get(timeout=100)
            if line is None:
                raise RuntimeError('REPL exited: '+''.join(self.stderr)[-3000:])
            if line.startswith('__RLM_RPC__'):
                return json.loads(line[len('__RLM_RPC__'):])
            self.log('execution.jsonl',{'type':'uncaptured_process_output','text':line,'started':time.time()})

    def execute_code(self,code):
        started = time.time()
        self.log('execution.jsonl',dict(type='code_start',started=started,code=code))
        self.send({'op':'execute','code':code})
        while True:
            response = self.receive()
            if response['type']=='lm_request':
                self.log('execution.jsonl',dict(type='subquery_handoff',started=time.time(),request=response['request']))
                result = socket_request(self.address,response['request'],timeout=300)
                self.send(result)
                continue
            assert response['type']=='result',response
            result = response['result']
            self.log('execution.jsonl',dict(type='code_complete',started=started,duration=time.time()-started,code=code,**result))
            return REPLResult(stdout=result['stdout'],stderr=result['stderr'],locals=result['locals'],execution_time=result['execution_time'],rlm_calls=[RLMChatCompletion.from_dict(c) for c in result['rlm_calls']])

    def cleanup(self):
        if self.proc.poll() is None:
            self.send({'op':'close'})
            try:
                self.proc.wait(timeout=10)
            except subprocess.TimeoutExpired:
                self.proc.kill()
        (self.out/'repl_server_stderr.txt').write_text(''.join(self.stderr),encoding='utf-8')

def get_environment(environment,environment_kwargs):
    assert environment=='local'
    return RemoteREPL(**environment_kwargs)

rlm_module.get_environment = get_environment

def make_context(case):
    project = Path(case['project_dir'])
    files=[]
    for p in sorted(project.rglob('*')):
        if p.is_file() and not any(s in ('dbt_packages','target','logs','.git') for s in p.relative_to(project).parts):
            files.append(str(p.relative_to(project)).replace('\\','/'))
    return case['question']+'\n\nPUBLIC PROJECT FILE INVENTORY (vendored dbt packages omitted):\n'+'\n'.join(files)+'\n\nRead file contents and the native DuckDB schemas/data through the REPL. The current REPL working directory is temporary; use absolute /testbed/project paths or subprocess cwd. Child calls receive only their explicit text and return proposals for the root to apply. No reference outputs or grading feedback are available during the run. Root + sub calls share a 100-call budget; root has 30 iterations, followed by the official finalizing call if needed.'

def make_prompt(context):
    template=(ROOT/'prompt_template.txt').read_text(encoding='utf-8')
    m=QueryMetadata(context)
    return re.sub(r'Your context is a str with \d+ total characters, and is broken up into chunks of char lengths: \[\d+\]\.',f'Your context is a str with {m.context_total_length} total characters, and is broken up into chunks of char lengths: {m.context_lengths}.',template,count=1)

def qualify():
    checks=[]
    for case in read(ROOT/'cases.json'):
        out=ROOT/'qualification'/case['id']/str(time.time_ns());out.mkdir(parents=True,exist_ok=False)
        box=adapters.BenchBox(case,'context-scope-dbt:20261210',out)
        try:
            env=box.start()
            # End-to-end persistent official REPL + batched subcall transport, mocked at provider boundary.
            from rlm.core.lm_handler import LMHandler
            from rlm.core.types import UsageSummary, ModelUsageSummary
            class MockClient:
                model_name='mock'
                def completion(self,prompt,model=None):return 'mock:'+str(prompt)
                async def acompletion(self,prompt,model=None):return self.completion(prompt)
                def get_last_usage(self):return UsageSummary({'mock':ModelUsageSummary(1,1,1)})
                def get_usage_summary(self):return self.get_last_usage()
            # A standalone deterministic pipe reply validates bridge serialization without network/model cost.
            RemoteREPL.box,RemoteREPL.out=box,out
            RemoteREPL.log=staticmethod(lambda filename,event:None)
            # Use official handler with a mock client; no paid/model API involved.
            handler=LMHandler(MockClient());handler.start()
            repl=None
            try:
                repl=RemoteREPL((handler.host,handler.port),'public-context',depth=1)
                a=repl.execute_code("x=41\nprint(context)\nprint(llm_query_batched(['a','b']))")
                b=repl.execute_code("x+=1\nprint(x)\nfrom pathlib import Path\nprint(Path('/gold').exists())\nprint(Path('/testbed/project/dbt_project.yml').exists())")
                assert 'public-context' in a.stdout and 'mock:a' in a.stdout and 'mock:b' in a.stdout,(a.stdout,a.stderr)
                assert b.stdout.strip().splitlines()==['42','False','True'],(b.stdout,b.stderr)
                write(out/'repl_check.json',dict(first=a.to_dict(),second=b.to_dict()))
            finally:
                if repl:repl.cleanup()
                handler.stop()
            no_op=grading.dbt_score(case,box.workspace,out/'no_op')
            private=read(Path(case['public_dir']).parent/'evaluator_only.json')
            positive=grading.dbt_score(case,Path(private['gold']).parent,out/'positive')
            assert not no_op['success'] and positive['success'],(no_op,positive)
            checks.append(dict(case=case['id'],environment=env,no_op=no_op,positive=positive,pipe_batch_and_persistence=True))
        finally:
            box.close()
    budget=Budget(100)
    def reserve(_):
        try:return budget.reserve()
        except RuntimeError:return None
    with concurrent.futures.ThreadPoolExecutor(max_workers=12) as pool:
        reserved=list(pool.map(reserve,range(125)))
    assert sorted(x for x in reserved if x is not None)==list(range(1,101))
    write(ROOT/'qualification.json',dict(success=True,cases=checks,concurrent_global_budget_test=True))
    print('QUALIFICATION PASSED',flush=True)

def run_case(case,key):
    out=ROOT/'runs'/case['id'];out.mkdir(parents=True,exist_ok=False)
    budget=Budget()
    log_lock=threading.Lock()
    def log(filename,event):
        with log_lock,(out/filename).open('a',encoding='utf-8') as f:
            f.write(json.dumps(event,ensure_ascii=False,default=str)+'\n')
    original_create=openai.resources.chat.completions.Completions.create
    original_acreate=openai.resources.chat.completions.AsyncCompletions.create
    def begin(kw):
        ident=budget.reserve()
        kw.update(temperature=0,max_tokens=3072,extra_body={'thinking':{'type':'disabled'}})
        role='root' if any(m['role']=='system' for m in kw['messages']) else 'sub'
        meta=dict(call_id=ident,role=role,started=time.time())
        log('api_calls.jsonl',dict(type='api_start',request=kw,**meta))
        return meta
    def end(meta,response=None,error=None):
        log('api_calls.jsonl',dict(type='api_error' if error else 'api_complete',duration=time.time()-meta['started'],response=response.model_dump(mode='json') if response else None,error=repr(error) if error else None,**meta))
    def create(client,*args,**kw):
        meta=begin(kw)
        try:
            response=original_create(client,*args,**kw);end(meta,response=response);return response
        except Exception as e:end(meta,error=e);raise
    async def acreate(client,*args,**kw):
        meta=begin(kw)
        try:
            response=await original_acreate(client,*args,**kw);end(meta,response=response);return response
        except Exception as e:end(meta,error=e);raise
    original_init=openai.OpenAI.__init__
    original_ainit=openai.AsyncOpenAI.__init__
    def init(client,*args,**kw):kw.update(max_retries=0,timeout=180);original_init(client,*args,**kw)
    def ainit(client,*args,**kw):kw.update(max_retries=0,timeout=180);original_ainit(client,*args,**kw)
    openai.OpenAI.__init__=init;openai.AsyncOpenAI.__init__=ainit
    openai.resources.chat.completions.Completions.create=create
    openai.resources.chat.completions.AsyncCompletions.create=acreate
    context=make_context(case);prompt=make_prompt(context)
    (out/'context.txt').write_text(context,encoding='utf-8');(out/'system_prompt.txt').write_text(prompt,encoding='utf-8');(out/'query.txt').write_text(case['question'],encoding='utf-8')
    config=dict(case=case['id'],model='DeepSeek-V4.1-Flash',base_url='https://llmapi.paratera.com/v1',temperature=0,max_output_tokens=3072,thinking={'type':'disabled'},max_model_calls=100,max_depth=1,max_iterations=30,retries=0,official_commit='18a936836103b62ed35770ed7001c22f114aea9a',environment='Pinned LocalREPL in network-none native DBT container; stdin/stdout model-query bridge',prompt_change='Replace example region only with DBT project work example; same original RLM instruction prefix/suffix',context_sha256=hashlib.sha256(context.encode()).hexdigest(),prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(),reference_not_mounted=True)
    write(out/'config.json',config)
    box=adapters.BenchBox(case,'context-scope-dbt:20261210',out)
    started=time.time();summary={}
    try:
        write(out/'environment.json',box.start())
        RemoteREPL.box,RemoteREPL.out=box,out;RemoteREPL.log=staticmethod(log)
        rlm=RLM(backend='openai',backend_kwargs=dict(model_name=config['model'],api_key=key,base_url=config['base_url']),environment='local',max_depth=1,max_iterations=30,custom_system_prompt=prompt,logger=RLMLogger(log_dir=str(out),file_name='official'),verbose=False)
        result=rlm.completion(context,root_prompt=case['question'])
        (out/'answer.txt').write_text(str(result.response),encoding='utf-8')
        summary.update(status='completed',usage=result.usage_summary.to_dict())
    except Exception as e:
        summary.update(status='failed',error=type(e).__name__+': '+str(e))
        (out/'error.txt').write_text(traceback.format_exc(),encoding='utf-8')
    finally:
        if hasattr(box,'workspace'):
            summary['artifact']=box.capture()
        box.close()
        openai.OpenAI.__init__=original_init;openai.AsyncOpenAI.__init__=original_ainit
        openai.resources.chat.completions.Completions.create=original_create
        openai.resources.chat.completions.AsyncCompletions.create=original_acreate
    if summary.get('artifact'):
        summary['evaluation']=grading.dbt_score(case,box.workspace,out/'evaluation')
    summary.update(api_calls=budget.count,duration=time.time()-started)
    events=[json.loads(line) for line in (out/'api_calls.jsonl').read_text(encoding='utf-8').split('\n') if line]
    summary['calls_by_role']=dict(Counter(e['role'] for e in events if e['type']=='api_start'))
    summary['tokens']={k:sum(e['response']['usage'].get(k,0) or 0 for e in events if e['type']=='api_complete') for k in ('prompt_tokens','completion_tokens','total_tokens')}
    write(out/'summary.json',summary)
    print(json.dumps(dict(case=case['id'],**summary),ensure_ascii=False),flush=True)

def main():
    parser=argparse.ArgumentParser();parser.add_argument('--qualify',action='store_true');parser.add_argument('--key-port',type=int);args=parser.parse_args()
    if args.qualify:
        qualify();return
    assert read(ROOT/'qualification.json')['success']
    print('WAITING_FOR_KEY '+str(args.key_port),flush=True)
    with socket.socket() as listener:
        listener.bind(('127.0.0.1',args.key_port));listener.listen(1);connection,_=listener.accept()
        with connection:key=connection.recv(4096).decode().strip()
    for case in read(ROOT/'cases.json'):
        print('START '+case['id'],flush=True);run_case(case,key)

if __name__=='__main__':main()
