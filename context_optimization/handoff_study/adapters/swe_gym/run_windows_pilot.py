"""Restricted Windows compatibility pilot; no Docker or arbitrary host shell.

The tool facade restricts paths and commands. The Python audit guard is defense
in depth, not a substitute for an OS sandbox against hostile native code.
"""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
from context_optimization.handoff_study.common.experiments import snapshot_code
import argparse
from copy import deepcopy
import difflib
import hashlib
import json
import os
from pathlib import Path
import re
import shlex
import shutil
import socket
import subprocess
import sys
import uuid

ROOT=Path(__file__).resolve().parent
REPO_ROOT=ROOT.parents[3]
CACHE=REPO_ROOT.parent/'pilot-runtime'
sys.path.insert(0,str(REPO_ROOT))
from context_optimization.handoff_study.adapters.swe_gym.live_preflight import Client,write
from context_optimization.handoff_study.adapters.swe_gym.runtime import run
from context_optimization.handoff_study.adapters.swe_gym.container import editor as editor_module
VROOT='/workspace/python__mypy__0.820'
REPRO_FLAGS=['--follow-imports=silent','--show-error-codes','--warn-unused-ignores','--warn-redundant-casts','--strict','--show-traceback']


def copy_task(src,dst):
    shutil.copytree(src,dst,ignore=shutil.ignore_patterns('__pycache__','.mypy_cache','.pytest_cache','.pilot-tmp'))
    (dst/'.pilot-tmp').mkdir()


def environment(root):
    env={k:v for k,v in os.environ.items() if k.upper() in ('SYSTEMROOT','WINDIR','COMSPEC','PATH','SYSTEMDRIVE')}
    env.update(TEMP=str(root/'.pilot-tmp'),TMP=str(root/'.pilot-tmp'),USERPROFILE=str(root),PYTEST_DISABLE_PLUGIN_AUTOLOAD='1',PYTHONDONTWRITEBYTECODE='1',PYTHONIOENCODING='utf-8',PYTHONUTF8='1',PYTHONHASHSEED='0')
    return env


def execute_python(root,mode,args=()):
    command=[str(CACHE/'python39/python.exe'),str(ROOT/'guarded_run.py'),str(root),mode,*args]
    try:
        p=subprocess.run(command,cwd=root,env=environment(root),capture_output=True,timeout=90)
        return {'exit_code':p.returncode,'stdout':p.stdout.decode('utf-8',errors='replace'),'stderr':p.stderr.decode('utf-8',errors='replace')}
    except subprocess.TimeoutExpired as e:
        return {'exit_code':124,'stdout':(e.stdout or b'').decode('utf-8',errors='replace'),'stderr':'Time limit reached; child process terminated.'}


def diff_source(root):
    changes=[]
    originals=CACHE/'source'
    paths=set(p.relative_to(root) for p in root.rglob('*.py') if '.pilot-tmp' not in p.parts)
    paths.update(p.relative_to(originals) for p in originals.rglob('*.py') if '.pilot-tmp' not in p.parts)
    for rel in sorted(paths):
        old=(originals/rel).read_text(encoding='utf-8') if (originals/rel).exists() else ''
        new=(root/rel).read_text(encoding='utf-8') if (root/rel).exists() else ''
        if old!=new:changes.extend(difflib.unified_diff(old.splitlines(True),new.splitlines(True),fromfile='a/'+rel.as_posix(),tofile='b/'+rel.as_posix()))
    return ''.join(changes)


class Executor:
    def __init__(self,root,out):self.root=root.resolve();self.out=out;self.records=[];self.cwd=self.root
    def path(self,name):
        name=name.replace(VROOT,str(self.root)).replace('/testbed',str(self.root)).replace('/repo',str(self.root))
        p=Path(name)
        if not p.is_absolute():p=self.cwd/p
        p=p.resolve()
        if p!=self.root and self.root not in p.parents:raise ValueError('Path outside this task is unavailable')
        return p
    def visible(self,result):
        def replace(v):
            if isinstance(v,str):return v.replace(str(self.root),VROOT).replace(str(self.root).replace('\\','/'),VROOT)
            if isinstance(v,dict):return {k:replace(x) for k,x in v.items()}
            if isinstance(v,list):return [replace(x) for x in v]
            return v
        return replace(result)
    def shell(self,command):
        # Implement this one common output filter ourselves; never launch a shell.
        tail=re.search(r'\s+(?:2>&1\s+)?\|\s*tail\s+(?:-n\s+)?-?(\d+)\s*$',command)
        count=min(int(tail.group(1)),5000) if tail else None
        if tail:command=command[:tail.start()]
        command=re.sub(r'\s+2>&1\s*$','',command)
        command=re.sub(r'\s+2>\s*/dev/null','',command)
        if any(x in command for x in ('|',';','>','<','`')):
            raise ValueError('Unsupported shell operator; only a final tail filter is supported')
        result=self._shell_core(command)
        if count is not None:result['stdout']='\n'.join(result.get('stdout','').splitlines()[-count:]) if count else ''
        return result
    def _shell_core(self,command):
        outputs=[];exit_code=0
        # This is an explicit small command facade, not a shell interpreter.
        for part in command.split('&&'):
            part=re.sub(r'\s+2>\s*/dev/null','',part).strip()
            a=shlex.split(part)
            if not a:continue
            op=a[0];rest=a[1:]
            if op=='cd':self.cwd=self.path(rest[0]);continue
            if op=='pwd':outputs.append(str(self.cwd))
            elif op=='echo':outputs.append(' '.join(rest))
            elif op=='ls':
                paths=[x for x in rest if not x.startswith('-')]
                p=self.path(paths[0] if paths else '.')
                outputs.append('\n'.join(x.name for x in sorted(p.iterdir())) if p.is_dir() else p.name)
            elif op=='cat':outputs.extend(self.path(x).read_text(encoding='utf-8') for x in rest)
            elif op=='sed' and len(rest)==3 and rest[0]=='-n':
                m=re.fullmatch(r'(\d+),(\d+)p',rest[1])
                if not m:raise ValueError('Only sed -n START,ENDp FILE is supported')
                lines=self.path(rest[2]).read_text(encoding='utf-8').splitlines();start,end=map(int,m.groups());outputs.append('\n'.join(lines[start-1:end]))
            elif op in ('head','tail'):
                count=10
                if rest[:1]==['-n']:count=int(rest[1]);rest=rest[2:]
                elif rest and re.fullmatch(r'-[0-9]+',rest[0]):count=int(rest[0][1:]);rest=rest[1:]
                lines=self.path(rest[0]).read_text(encoding='utf-8').splitlines();outputs.append('\n'.join(lines[:count] if op=='head' else lines[-count:]))
            elif op=='git' and rest and rest[0] in ('diff','status','log'):
                if rest[0]=='log':outputs.append('Archive checkout of upstream commit 1567e36165b00d532f232cb3d33d1faf04aaf63d; no Git history is installed.')
                else:outputs.append(diff_source(self.root) or 'No source differences from checkpoint.')
            elif op in ('grep','rg'):
                words=[x for x in rest if not x.startswith('-')]
                if len(words)<2:raise ValueError('Use grep PATTERN FILE_OR_DIRECTORY')
                pattern,scope=words[0],self.path(words[1]);matches=[]
                paths=list(scope.rglob('*.py')) if scope.is_dir() else [scope]
                for p in paths:
                    for i,line in enumerate(p.read_text(encoding='utf-8',errors='replace').splitlines(),1):
                        if re.search(pattern,line):matches.append(f'{p}:{i}:{line}')
                outputs.append('\n'.join(matches));exit_code=0 if matches else 1
            elif op in ('mypy','python','python3'):
                args=[x.replace(VROOT,str(self.root)).replace('/testbed',str(self.root)).replace('/repo',str(self.root)) for x in rest]
                if op=='mypy':result=execute_python(self.root,'mypy',args)
                elif args[:2]==['-m','mypy']:result=execute_python(self.root,'mypy',args[2:])
                elif args and args[0].endswith('.py'):
                    p=self.path(args[0]);result=execute_python(self.root,'script',[str(p),*args[1:]])
                else:raise ValueError('Use mypy, python -m mypy, or python FILE.py. No arbitrary -c, shell, package install, or pytest entry point is enabled.')
                outputs.append(result['stdout']+result['stderr']);exit_code=result['exit_code']
            else:raise ValueError('Unsupported command. Use str_replace_editor to view/edit/create files; execution supports mypy or task Python scripts only.')
            if exit_code:break
        return {'exit_code':exit_code,'stdout':'\n'.join(outputs)}
    def __call__(self,name,args):
        try:
            if name=='str_replace_editor':
                mapped=deepcopy(args);mapped['path']=str(self.path(mapped['path']));editor_module.ROOT=self.root;editor_module.STATE=self.root/'.pilot-tmp/editor_undo.json'
                result=editor_module.editor(mapped)
            elif name=='execute_bash':result=self.shell(args['command'])
            else:raise ValueError('Unknown environment tool')
        except (ValueError,OSError,KeyError,TypeError) as e:result={'error':str(e)}
        self.records.append({'tool':name,'arguments':deepcopy(args),'result':deepcopy(result)});write(self.out/'live_observations.json',self.records)
        visible=self.visible(result)
        if len(json.dumps(visible))>26000:visible={'output':json.dumps(visible,ensure_ascii=False)[:24000],'clipped':True,'instruction':'Request a smaller source range.'}
        return visible


def official_case_direct(root,out,label):
    # Only the evaluator sees the task test_patch. No gold source patch is used.
    data=json.loads(((REPO_ROOT / 'context_optimization')/'datasets/swe_gym/selection/cases/11_python__mypy-10308/evaluator_only/reference_and_tests.json').read_text(encoding='utf-8'))
    added=[line[1:] for line in data['test_patch'].splitlines() if line.startswith('+') and not line.startswith('+++')]
    start=added.index('[case testTwoUncomfortablyIncompatibleProtocolsWithoutRunningInIssue9771]')+1
    middle=added.index('[out]',start);end=next(i for i in range(middle+1,len(added)) if added[i].startswith('[case '))
    code='\n'.join(added[start:middle]).strip('\n')+'\n';expected='\n'.join(added[middle+1:end]).strip()
    target=root/'official_target.py';target.write_text(code,encoding='utf-8');cfg=root/'.pilot-tmp/empty.ini';cfg.write_text('[mypy]\n',encoding='utf-8')
    result=execute_python(root,'mypy',['--config-file',str(cfg),'--no-incremental','--show-traceback',str(target)])
    combined=(result['stdout']+'\n'+result['stderr']).replace('\r\n','\n').replace('\r','\n')
    lines=[]
    for line in combined.splitlines():
        if 'official_target.py:' in line:lines.append('main:'+line.split('official_target.py:',1)[1])
    observed='\n'.join(lines).strip();result.update(expected_diagnostics=expected,observed_diagnostics=observed,expected_match=observed==expected and result['exit_code']==1,original_pytest_harness=False,case_source='official task test_patch',scope='direct mypy invocation on exact case source; fixture environment differs from official pytest harness')
    write(out/(label+'_direct_case.json'),result);return result


def api_egress_guard():
    # Preserve Work Mode's approved HTTPS proxy; never disable its network review.
    # Only the exact authorized API may be tunneled through that proxy.
    import urllib.request
    from urllib.parse import urlparse
    proxy=urllib.request.getproxies().get('https')
    endpoint=urlparse(proxy) if proxy else None
    host=endpoint.hostname if endpoint else 'llmapi.paratera.com'
    port=(endpoint.port or 80) if endpoint else 443
    ips={x[4][0] for x in socket.getaddrinfo(host,port,type=socket.SOCK_STREAM)}
    def audit(event,args):
        if event=='socket.getaddrinfo' and args[0]!=host:raise PermissionError('Unapproved DNS lookup')
        if event=='socket.connect':
            address=args[1]
            if not isinstance(address,tuple) or address[0] not in ips or address[1]!=port:raise PermissionError('Connection outside the approved API route is forbidden')
        if event=='urllib.Request' and not args[0].startswith('https://llmapi.paratera.com/v1/'):raise PermissionError('Unapproved HTTP endpoint')
        if event=='http.client.connect':
            tunnel=getattr(args[0],'_tunnel_host',None)
            if proxy and tunnel!='llmapi.paratera.com':raise PermissionError('Proxy tunnel must target the authorized API')
        if event=='http.client.send' and isinstance(args[1],bytes) and args[1].startswith(b'CONNECT '):
            if not args[1].startswith(b'CONNECT llmapi.paratera.com:443 '):raise PermissionError('Unapproved proxy target')
    sys.addaudithook(audit)


def main():
    p=argparse.ArgumentParser();p.add_argument('--key-stdin',action='store_true');p.add_argument('--baseline-only',action='store_true');args=p.parse_args()
    out=EXPERIMENTS_ROOT / 'swe_gym'/('mypy-windows-'+uuid.uuid4().hex[:8]);out.mkdir(parents=True)
    snapshot_code(out, 'swe_gym')
    baseline=CACHE/('baseline-'+uuid.uuid4().hex[:8]);copy_task(CACHE/'source',baseline)
    pre=execute_python(baseline,'mypy',[*REPRO_FLAGS,str(baseline/'reproduce_error.py')]);write(out/'baseline_repro.json',pre)
    if pre['exit_code']!=2 or 'AssertionError' not in pre['stdout']+pre['stderr']:raise RuntimeError('Original assertion not reproduced')
    expected=official_case_direct(baseline,out,'baseline')
    write(out/'environment.json',{'mode':'restricted Windows Python 3.9 compatibility pilot','base_commit':'1567e36165b00d532f232cb3d33d1faf04aaf63d','baseline_assertion_reproduced':True,'official_pytest_harness':False,'source_archive':True,'agent_environment_network_allowed':False,'not_os_container':True})
    print('Baseline original assertion verified; output: '+str(out),flush=True)
    if args.baseline_only:return
    key=sys.stdin.readline().strip() if args.key_stdin else os.getenv('PARATERA_API_KEY')
    if not key:raise RuntimeError('Missing API key')
    agent=CACHE/('agent-'+uuid.uuid4().hex[:8]);copy_task(CACHE/'source',agent)
    executor=Executor(agent,out)
    b=json.loads((DATASETS_ROOT / 'swe_gym/prepared/11_python__mypy-10308/bundle.json').read_text(encoding='utf-8'))
    summary=json.loads((EXPERIMENTS_ROOT / 'swe_gym/mypy-10308-preflight-02/summary_frozen_reviewed.json').read_text(encoding='utf-8'))
    config=json.loads((ROOT/'config.json').read_text(encoding='utf-8'));client=Client(key,config['model'],out)
    api_egress_guard()
    def complete(messages,tools):
        spent=sum(x['usage']['total_tokens'] for x in client.calls)
        if spent>=150000:raise RuntimeError('Soft total-token budget reached')
        messages=deepcopy(messages);tools=deepcopy(tools)
        messages[0]['content']+=' The execution adapter is a Windows compatibility pilot with Linux-style virtual repository paths. Use '+VROOT+' in tools. execute_bash is a restricted command facade: ls, cat, sed -n START,ENDp FILE, grep, git diff/status/log metadata, mypy, python -m mypy, and python FILE.py. No arbitrary shell, network, installs, python -c, or pytest. A final 2>&1 | tail -N output filter is supported by the adapter without launching a shell. Use str_replace_editor for changes and scripts. Original reproduction and actual mypy execution are available. History retrieval is optional.'
        for t in tools:
            if t['function']['name']=='execute_bash':t['function']['description']='Restricted task command facade. Supports ls/cat/sed/grep, read-only git metadata, mypy and Python task scripts. No arbitrary shell or network. Use editor for changes. Each Python process has a 90-second timeout.'
        choice=client.call({'model':config['model']['requested_model'],'temperature':0,'thinking':{'type':'disabled'},'max_tokens':2048,'messages':messages,'tools':tools,'tool_choice':'auto'},f'model_{len(client.calls)+1:03}')
        if choice.get('finish_reason')=='length':raise RuntimeError('Truncated model response')
        return choice['message']
    result=None
    try:
        result=run(b,'summary_nodes',complete,executor,summary=summary,environment_verified=True,max_turns=16,max_environment_calls=30,max_history_calls=6)
        write(out/'continuation_result.json',result)
    except Exception as error:
        write(out/'continuation_error.json',{'type':type(error).__name__,'message':str(error)})
        print('Continuation stopped: '+str(error),flush=True)
    finally:
        (out/'candidate.patch').write_text(diff_source(agent),encoding='utf-8')
        evaluation=CACHE/('evaluation-'+uuid.uuid4().hex[:8]);copy_task(agent,evaluation)
        # Re-run the immutable original reproduction, not an agent-modified script.
        shutil.copyfile(CACHE/'source/reproduce_error.py',evaluation/'reproduce_error.py')
        post=execute_python(evaluation,'mypy',[*REPRO_FLAGS,str(evaluation/'reproduce_error.py')]);write(out/'candidate_repro.json',post)
        target=official_case_direct(evaluation,out,'candidate')
        write(out/'result.json',{'status':result['status'] if result else 'continuation_error','method':'summary_nodes','model_calls':len(client.calls),'environment_calls':len(executor.records),'original_reproduction_passed':post['exit_code']==0,'direct_official_case_expected_match':target['expected_match'],'official_pytest_harness':False,'environment':'Windows compatibility pilot','directory':str(out)})
        print(json.dumps(json.loads((out/'result.json').read_text(encoding='utf-8')),ensure_ascii=False),flush=True)

if __name__=='__main__':main()
