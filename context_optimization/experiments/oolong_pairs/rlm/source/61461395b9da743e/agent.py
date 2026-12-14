"""Pinned RLM driver; transport and observation only, no algorithm/prompt edits."""
from pathlib import Path
import json,sys,os,time,asyncio,threading,urllib.request,traceback,hashlib,importlib
sys.path.insert(0,'/opt/vendor')
from rlm import RLM
from rlm.clients.base_lm import BaseLM
from rlm.core.types import UsageSummary,ModelUsageSummary
from rlm.environments.local_repl import LocalREPL
from rlm.logger import RLMLogger

CONFIG=json.loads(Path('/opt/config.json').read_text());OUT=Path('/testbed/logs');OUT.mkdir()
CURRENT_EXECUTION=None;execution_count=0;log_lock=threading.Lock()
def write(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2,default=str),encoding='utf8')
def log(event):
    with log_lock,(OUT/'execution.jsonl').open('a',encoding='utf8') as f:f.write(json.dumps(event,ensure_ascii=False,default=str)+'\n')

class BrokerClient(BaseLM):
    def __init__(self,model_name,**kwargs):
        super().__init__(model_name=model_name);self.lock=threading.Lock();self.tls=threading.local();self.calls=0;self.input=0;self.output=0
    def completion(self,prompt,model=None):
        messages=[{'role':'user','content':prompt}] if isinstance(prompt,str) else prompt
        payload={'messages':messages,'model':model or self.model_name,'execution_id':CURRENT_EXECUTION}
        req=urllib.request.Request(os.environ['BROKER_URL'],data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'})
        with urllib.request.urlopen(req,timeout=300) as r:reply=json.load(r)
        if 'error' in reply:raise RuntimeError(reply['error'])
        u=reply['usage'];self.tls.last=ModelUsageSummary(1,u['prompt_tokens'],u['completion_tokens'])
        with self.lock:self.calls+=1;self.input+=u['prompt_tokens'];self.output+=u['completion_tokens']
        return reply['choices'][0]['message'].get('content') or ''
    async def acompletion(self,prompt,model=None):return await asyncio.to_thread(self.completion,prompt,model)
    def get_usage_summary(self):
        with self.lock:return UsageSummary({self.model_name:ModelUsageSummary(self.calls,self.input,self.output)})
    def get_last_usage(self):return UsageSummary({self.model_name:getattr(self.tls,'last',ModelUsageSummary(0,0,0))})

# Supported BaseLM transport injection; RLM scheduler, REPL and parsing stay original.
importlib.import_module('rlm.core.rlm').get_client=lambda backend,kwargs:BrokerClient(**kwargs)
original_execute=LocalREPL.execute_code
def traced_execute(env,code):
    global CURRENT_EXECUTION,execution_count
    execution_count+=1;CURRENT_EXECUTION=execution_count;start=time.time()
    log(dict(event='code_start',execution_id=execution_count,time=start,code=code))
    try:
        result=original_execute(env,code)
        log(dict(event='code_complete',execution_id=execution_count,time=time.time(),seconds=time.time()-start,code=code,stdout=result.stdout,stderr=result.stderr,subcalls=len(result.rlm_calls),variable_names=sorted(env.locals)))
        return result
    finally:CURRENT_EXECUTION=None
LocalREPL.execute_code=traced_execute

def main():
    import tarfile
    public=Path('/input/data.tar.gz')
    with tarfile.open(public) as archive:
        assert all(m.isfile() and '..' not in Path(m.name).parts and not m.name.startswith('/') for m in archive.getmembers())
        archive.extractall('/testbed/data',filter='data')
    ctx=Path('/testbed/data/records.txt').read_text(encoding='utf8')
    task=Path('/opt/task.txt').read_text(encoding='utf8')
    prompt=Path('/opt/system_prompt.txt').read_text(encoding='utf8')
    Path('/testbed/work').mkdir()
    # Same filesystem adaptation as DAG, while RLM additionally gets context as a variable.
    start=time.time();status='concluded';error=None;answer=None
    try:
        rlm=RLM(backend='openai',backend_kwargs={'model_name':CONFIG['model']},environment='local',environment_kwargs={},max_depth=CONFIG['max_depth'],max_iterations=CONFIG['max_iterations'],custom_system_prompt=prompt,logger=RLMLogger(str(OUT),'official'),verbose=False)
        result=rlm.completion(ctx,root_prompt=task)
        answer=str(result.response);(OUT/'answer.txt').write_text(answer,encoding='utf8')
    except Exception as exc:
        status='failed';error=f'{type(exc).__name__}: {exc}';(OUT/'error.txt').write_text(traceback.format_exc(),encoding='utf8')
    write(OUT/'agent_result.json',dict(status=status,error=error,answer=answer,seconds=time.time()-start,context_sha256=hashlib.sha256(ctx.encode()).hexdigest(),executions=execution_count,artifact_exists=Path('/testbed/output.txt').exists()))
    # Public execution artifacts only; evaluator and actual API key are never mounted.
    print('AGENT_FINISHED',status,flush=True)
if __name__=='__main__':
    main()
    # Keep tmpfs mounted until the host has copied logs/artifacts and removes us.
    time.sleep(86400)
