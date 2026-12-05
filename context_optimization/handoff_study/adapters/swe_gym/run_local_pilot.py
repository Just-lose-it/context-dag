"""Run one mypy handoff in disposable Docker containers from a normal local terminal.

Requires an accessible Docker Linux engine. No host directories are mounted in
agent containers. API credentials stay in the controller process. This portable
pilot image is not the original SWE-Gym image; validate its baseline before use.
"""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
from context_optimization.handoff_study.common.experiments import snapshot_code
import argparse
from copy import deepcopy
from datetime import datetime, timezone
from getpass import getpass
import hashlib
import json
from pathlib import Path
import subprocess
import sys
import uuid
import xml.etree.ElementTree as ET
import os

ROOT=Path(__file__).resolve().parent
REPO_ROOT=ROOT.parents[3]
sys.path.insert(0,str(REPO_ROOT))
from context_optimization.handoff_study.adapters.swe_gym.live_preflight import Client, write
from context_optimization.handoff_study.adapters.swe_gym.runtime import run

IMAGE='context-handoff-mypy-10308:pilot-v1'
REPRO=['mypy','--follow-imports=silent','--show-error-codes','--warn-unused-ignores','--warn-redundant-casts','--strict','--show-traceback','/workspace/python__mypy__0.820/reproduce_error.py']
TEST='mypy/test/testcheck.py::TypeCheckSuite::testTwoUncomfortablyIncompatibleProtocolsWithoutRunningInIssue9771'

class Docker:
    def __init__(self,out):self.out=out;self.owned=[];self.image_id=None
    def call(self,args,*,input=None,check=True,timeout=180):
        p=subprocess.run(['docker',*args],input=input.encode('utf-8') if isinstance(input,str) else input,capture_output=True,timeout=timeout)
        p.stdout=p.stdout.decode('utf-8',errors='replace').replace('\r\n','\n')
        p.stderr=p.stderr.decode('utf-8',errors='replace').replace('\r\n','\n')
        if check and p.returncode:raise RuntimeError('Docker command failed: '+p.stderr[-3000:])
        return p
    def start(self):
        if self.image_id is None:self.image_id=json.loads(self.call(['image','inspect',IMAGE]).stdout)[0]['Id']
        name='context-handoff-'+uuid.uuid4().hex[:12]
        self.call(['run','-d','--name',name,'--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','256','--memory','3g','--cpus','2',self.image_id])
        self.owned.append(name);return name
    def exec(self,name,args,**kw):return self.call(['exec','-i',name,*args],**kw)
    def cleanup(self):
        for name in self.owned:self.call(['rm','-f',name],check=False,timeout=30)
    def evaluate(self,patch,test_patch,label):
        name=self.start()
        if patch:
            result=self.exec(name,['git','apply','--whitespace=nowarn','-'],input=patch,check=False)
            if result.returncode:return {'status':'candidate_patch_apply_error','stderr':result.stderr}
        result=self.exec(name,['git','apply','--whitespace=nowarn','-'],input=test_patch,check=False)
        if result.returncode:return {'status':'test_patch_apply_error','stderr':result.stderr}
        p=self.exec(name,['timeout','180s','python','-m','pytest','-q',TEST,'--junitxml=/tmp/pilot-tests.xml'],check=False,timeout=210)
        (self.out/(label+'_tests.txt')).write_text(p.stdout+p.stderr,encoding='utf-8')
        xml=self.exec(name,['cat','/tmp/pilot-tests.xml'],check=False)
        if xml.returncode:return {'status':'no_test_report','returncode':p.returncode}
        (self.out/(label+'_junit.xml')).write_text(xml.stdout,encoding='utf-8')
        cases=ET.fromstring(xml.stdout).findall('.//testcase')
        errors=sum(x.find('error') is not None for x in cases)
        failures=sum(x.find('failure') is not None for x in cases)
        skipped=sum(x.find('skipped') is not None for x in cases)
        valid=len(cases)==1 and errors==0 and skipped==0
        return {'status':'scored' if valid else 'harness_error','tests':len(cases),'failures':failures,'errors':errors,'skipped':skipped,'returncode':p.returncode,'target_test_passed':valid and failures==0 and p.returncode==0,'regression_suite_run':False}

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--build',action='store_true',help='Build the portable test environment first')
    parser.add_argument('--baseline-only',action='store_true',help='Verify the container and official failing test without calling the model')
    parser.add_argument('--resume',type=Path,help='Resume a saved Docker run from its last complete tool batch and candidate patch')
    parser.add_argument('--method',choices=['no_history','full_history','summary_verbose','summary_only','summary_nodes'],default='summary_nodes')
    parser.add_argument('--max-turns',type=int,default=16)
    parser.add_argument('--total-token-cap',type=int,default=100000,help='Soft cap checked between model calls; a final request can exceed it')
    args=parser.parse_args()
    out=EXPERIMENTS_ROOT / 'swe_gym'/('mypy-local-'+datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')+'-'+uuid.uuid4().hex[:6]);out.mkdir(parents=True)
    snapshot_code(out, 'swe_gym')
    d=Docker(out)
    try:
        server=d.call(['version','--format','{{.Server.Version}}'])
        write(out/'docker.json',{'server':server.stdout.strip()})
        if args.build:
            print('Building an isolated pilot image; public package downloads may take several minutes.',flush=True)
            with (out/'docker-build.log').open('w',encoding='utf-8') as f:
                p=subprocess.run(['docker','build','--progress=plain','-t',IMAGE,str(ROOT/'container')],stdout=f,stderr=subprocess.STDOUT,timeout=1800)
            if p.returncode:raise RuntimeError('Image build failed; inspect docker-build.log')
        write(out/'image.json',json.loads(d.call(['image','inspect',IMAGE]).stdout))
        checkpoint=d.start()
        commit=d.exec(checkpoint,['git','rev-parse','HEAD']).stdout.strip()
        if commit!='1567e36165b00d532f232cb3d33d1faf04aaf63d':raise RuntimeError('Wrong source commit')
        original=(ROOT/'container/reproduce_error.py').read_text(encoding='utf-8').encode('utf-8')
        actual=d.exec(checkpoint,['cat','/testbed/reproduce_error.py']).stdout.encode()
        if hashlib.sha256(original).hexdigest()!=hashlib.sha256(actual).hexdigest():raise RuntimeError('Reproduction script differs from the prefix')
        repro=d.exec(checkpoint,['timeout','90s',*REPRO],check=False,timeout=120)
        (out/'baseline_reproduction.txt').write_text(repro.stdout+repro.stderr,encoding='utf-8')
        if repro.returncode!=2 or 'AssertionError' not in repro.stdout+repro.stderr:raise RuntimeError('Expected original mypy assertion was not reproduced; do not run model')
        (out/'requirements.freeze').write_text(d.exec(checkpoint,['cat','/opt/pilot-requirements.freeze']).stdout,encoding='utf-8')
        evaluator_path=(REPO_ROOT / 'context_optimization')/'datasets/swe_gym/selection/cases/11_python__mypy-10308/evaluator_only/reference_and_tests.json'
        # Gold source patch is intentionally never used or supplied to the agent.
        evaluator=json.loads(evaluator_path.read_text(encoding='utf-8'))
        test_patch=evaluator['test_patch']
        baseline=d.evaluate('',test_patch,'baseline')
        write(out/'baseline_evaluation.json',baseline)
        if baseline['status']!='scored' or baseline['failures']!=1:raise RuntimeError('Official target test did not fail cleanly on baseline; do not run model')
        write(out/'checkpoint_verified.json',{'commit':commit,'script_sha256':hashlib.sha256(original).hexdigest(),'baseline_reproduced':True,'official_target_test_failed':True,'environment':'portable pilot image, not original SWE-Gym image','method':args.method})
        if args.baseline_only:
            print(json.dumps({'output':str(out),'baseline':baseline,'model_called':False},ensure_ascii=False),flush=True)
            return
        # A new independent container starts from the same immutable image.
        agent=d.start()
        resume_messages=None
        if args.resume:
            previous=args.resume.resolve()
            old_image=json.loads((previous/'image.json').read_text(encoding='utf-8'))[0]['Id']
            new_image=json.loads((out/'image.json').read_text(encoding='utf-8'))[0]['Id']
            if old_image!=new_image:raise ValueError('Resume requires the identical immutable image')
            patch=(previous/'candidate.patch').read_text(encoding='utf-8')
            if patch:d.exec(agent,['git','apply','--whitespace=nowarn','-'],input=patch)
            records=sorted(previous.glob('continuation_[0-9][0-9][0-9].json'))
            last=json.loads(records[-1].read_text(encoding='utf-8'))
            reply=last['response']['choices'][0]['message']
            resume_messages=last['request']['messages']+[reply]
            observations=json.loads((previous/'live_observations.json').read_text(encoding='utf-8'))
            calls=reply.get('tool_calls',[])
            if any(c['function']['name']=='read_history' for c in calls):raise ValueError('Resume of a history batch requires explicit history reconstruction')
            batch=observations[-len(calls):] if calls else []
            for call,observation in zip(calls,batch):
                if call['function']['name']!=observation['tool'] or json.loads(call['function']['arguments'])!=observation['arguments']:raise ValueError('Incomplete saved tool batch')
                resume_messages.append({'role':'tool','tool_call_id':call['id'],'content':json.dumps(observation['result'],ensure_ascii=False)})
            write(out/'resume.json',{'previous_run':str(previous),'prior_model_calls':len(records),'restoration':'same image and saved candidate patch; last complete tool batch','new_total_token_cap':args.total_token_cap,'new_max_turns':args.max_turns,'budget_extension':True,'paired_comparison_eligible':False})
        bundle=json.loads((DATASETS_ROOT / 'swe_gym/prepared/11_python__mypy-10308/bundle.json').read_text(encoding='utf-8'))
        summary=json.loads((EXPERIMENTS_ROOT / 'swe_gym/mypy-10308-preflight-02/summary_frozen_reviewed.json').read_text(encoding='utf-8'))
        config=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
        key=os.getenv('PARATERA_API_KEY') or getpass('Paratera API key (hidden): ')
        if not key:raise RuntimeError('No API key supplied')
        client=Client(key,config['model'],out)
        def complete(messages,tools):
            spent=sum(x['usage'].get('total_tokens',0) for x in client.calls)
            if spent>=args.total_token_cap:raise RuntimeError('Total-token budget reached')
            tools=deepcopy(tools)
            for tool in tools:
                if tool['function']['name']=='execute_bash':tool['function']['description']='Run a noninteractive bash command in the isolated task container. Every call starts at /testbed. Timeout is 90 seconds. Network is disabled. No persistent shell or background-session API is provided.'
            payload={'model':config['model']['requested_model'],'temperature':0,'thinking':{'type':'disabled'},'max_tokens':2048,'messages':messages,'tools':tools,'tool_choice':'auto'}
            choice=client.call(payload,f'continuation_{len(client.calls)+1:03}')
            if choice.get('finish_reason')=='length':raise RuntimeError('Model response truncated; do not execute partial tool arguments')
            return choice['message']
        observations=[]
        def execute(name,a):
            if name=='execute_bash':
                p=d.exec(agent,['timeout','-k','5s','90s','bash','-lc',a['command']],check=False,timeout=110)
                result={'stdout':p.stdout[:24000],'stderr':p.stderr[:12000],'exit_code':p.returncode,'output_clipped':len(p.stdout)>24000 or len(p.stderr)>12000}
            elif name=='str_replace_editor':
                p=d.exec(agent,['python','/opt/pilot-editor.py'],input=json.dumps(a),check=False)
                result=json.loads(p.stdout) if p.returncode==0 else {'error':p.stderr}
            else:raise ValueError('Unknown environment tool')
            observations.append({'tool':name,'arguments':a,'result':result});write(out/'live_observations.json',observations)
            return result
        try:
            result=run(bundle,args.method,complete,execute,summary=summary,environment_verified=True,max_turns=args.max_turns,max_environment_calls=30,max_history_calls=6,resume_messages=resume_messages)
            write(out/'continuation_result.json',result)
        except Exception as error:
            write(out/'continuation_error.json',{'type':type(error).__name__,'message':str(error)})
        finally:
            d.exec(agent,['git','add','-N','--','.',':!reproduce_error.py'],check=False)
            patch=d.exec(agent,['git','diff','1567e36165b00d532f232cb3d33d1faf04aaf63d','--binary'],check=False).stdout
            (out/'candidate.patch').write_text(patch,encoding='utf-8')
        score=d.evaluate(patch,test_patch,'candidate');write(out/'candidate_evaluation.json',score)
        print(json.dumps({'output':str(out),'score':score},ensure_ascii=False),flush=True)
    except Exception as error:
        write(out/'run_error.json',{'type':type(error).__name__,'message':str(error),'note':'This failure is not a scored agent failure.'})
        raise
    finally:
        try:d.cleanup()
        except Exception as error:write(out/'cleanup_error.json',{'message':str(error),'owned_container_names':d.owned})

if __name__=='__main__':main()
