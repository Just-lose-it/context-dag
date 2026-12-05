"""Frozen five-arm pilot. Credentials are read once with getpass, never persisted."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
from context_optimization.handoff_study.common.experiments import snapshot_code
import argparse
from copy import deepcopy
from getpass import getpass
import hashlib
import json
import os
from pathlib import Path
import random
import sys
import time
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent
REPO_ROOT=ROOT.parents[3]
sys.path.insert(0,str(REPO_ROOT))
from context_optimization.handoff_study.adapters.swe_gym.live_preflight import Client, write
from context_optimization.handoff_study.adapters.swe_gym.run_local_pilot import Docker
from context_optimization.handoff_study.adapters.swe_gym.runtime import run, METHODS, environment_tools, history_schema

CASE='10_pydantic__pydantic-8511'
OUT=EXPERIMENTS_ROOT / 'swe_gym/pydantic-8511-five-arm-v1'
PREP=DATASETS_ROOT / 'swe_gym/prepared'/CASE
VROOT='/workspace/pydantic__pydantic__2.6'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def credential():
 key=os.getenv('PARATERA_API_KEY') or getpass('Paratera API key (hidden): ')
 if not key:raise ValueError('Missing credential')
 return key

def summarize():
 OUT.mkdir(exist_ok=False);out=OUT/'summary';out.mkdir()
 snapshot_code(OUT, 'swe_gym')
 request=read(PREP/'summary_request.json');config=read(ROOT/'config.json')['model']
 client=Client(credential(),config,out)
 payload={'model':config['requested_model'],'temperature':0,'thinking':{'type':'disabled'},'max_tokens':3072,'response_format':{'type':'json_object'},'messages':request['messages']}
 answer=client.call(payload,'summary_001')
 if answer.get('finish_reason')=='length':raise RuntimeError('Summary truncated; do not freeze')
 summary=json.loads(answer['message']['content']);write(out/'candidate.json',summary)
 print('Summary candidate saved for evidence review.',flush=True)

def freeze():
 review=read(OUT/'summary/review.json')
 if review.get('approved') is not True:raise ValueError('Summary evidence review required')
 summary=OUT/'summary/frozen.json'
 if not summary.exists():raise ValueError('Missing frozen summary')
 if (OUT/'experiment.lock.json').exists():raise ValueError('Experiment already frozen')
 bundle=read(PREP/'bundle.json');order=list(METHODS);random.Random(8511).shuffle(order)
 ready=read(DATASETS_ROOT / 'swe_gym/environment_readiness'/CASE/'readiness.json')
 if not ready['ready']:raise ValueError('Environment not ready')
 model=read(ROOT/'config.json')['model']
 config={'case':CASE,'cut':bundle['cut'],'image_id':ready['image_id'],'base_commit':ready['commit'],
 'methods':list(METHODS),'order':order,'order_seed':8511,'repetitions':1,'model':model,
 'max_turns':24,'max_environment_calls':30,'max_history_calls':6,'max_output_tokens':2048,
 'command_timeout_seconds':90,'evaluation_timeout_seconds':180,'temperature':0,'thinking':{'type':'disabled'},
 'total_token_cap':None,'budget_policy':'Equal action/turn/output limits; record input cost without an input-token cap that preferentially stops full history. No extensions or retries after arm results.',
 'evaluation':'Official FAIL_TO_PASS + all PASS_TO_PASS in independent fresh image; apply product patch only under pydantic/; immutable original reproduction separately.',
 'success_criterion':'All 169 official tests pass AND immutable original reproduction yields x(y=3) a(b=1); report model stop status separately.',
 'summary_cost_policy':'Charge full one-time generation cost to each summary arm for per-handoff comparison; actual campaign charge counts shared generation once.',
 'scope':'single-task exploratory paired pilot; not a statistical ranking',
 'hashes':{'bundle':sha(PREP/'bundle.json'),'summary':sha(summary),'runtime':sha(ROOT/'runtime.py'),'driver':sha(Path(__file__)),'client':sha(ROOT/'live_preflight.py'),'docker':sha(ROOT/'run_local_pilot.py')}}
 write(OUT/'experiment.lock.json',config)
 print(json.dumps({'frozen':True,'order':order,'image_id':config['image_id']}),flush=True)

def score(d,patch,out,label,config):
 name=d.start();evaluator=read((REPO_ROOT / 'context_optimization')/'datasets/swe_gym/selection/cases'/CASE/'evaluator_only/reference_and_tests.json')
 if patch:
  p=d.exec(name,['git','apply','--whitespace=nowarn','-'],input=patch,check=False)
  if p.returncode:return {'status':'patch_apply_error','stderr':p.stderr}
 repro=d.exec(name,['timeout','30s','python','reproduce_error.py'],check=False)
 (out/(label+'_original_reproduction.txt')).write_text(repro.stdout+repro.stderr,encoding='utf-8')
 repro_ok=repro.returncode==0 and repro.stdout.strip()=='x(y=3) a(b=1)'
 p=d.exec(name,['git','apply','--whitespace=nowarn','-'],input=evaluator['test_patch'],check=False)
 if p.returncode:return {'status':'test_patch_apply_error','stderr':p.stderr}
 tests=list(dict.fromkeys(evaluator['FAIL_TO_PASS']+evaluator['PASS_TO_PASS']))
 p=d.exec(name,['timeout',str(config['evaluation_timeout_seconds'])+'s','python','-m','pytest','-q','-o','addopts=','--junitxml=/tmp/evaluation.xml',*tests],check=False,timeout=config['evaluation_timeout_seconds']+20)
 (out/(label+'_tests.txt')).write_text(p.stdout+p.stderr,encoding='utf-8')
 xml=d.exec(name,['cat','/tmp/evaluation.xml'],check=False)
 if xml.returncode:return {'status':'harness_error','returncode':p.returncode}
 (out/(label+'_junit.xml')).write_text(xml.stdout,encoding='utf-8')
 cases=ET.fromstring(xml.stdout).findall('.//testcase')
 failed=[c.attrib['name'] for c in cases if c.find('failure') is not None]
 errors=sum(c.find('error') is not None for c in cases);skipped=sum(c.find('skipped') is not None for c in cases)
 expected_failures={s.split('::')[-1] for s in evaluator['FAIL_TO_PASS']}
 valid=len(cases)==len(tests) and not errors and not skipped and p.returncode in (0,1)
 return {'status':'scored' if valid else 'harness_error','tests':len(cases),'failures':len(failed),'failed_names':failed,'errors':errors,'skipped':skipped,'returncode':p.returncode,
 'target_passed':valid and not(expected_failures & set(failed)),
 'regression_passed':valid and not(set(failed)-expected_failures),
 'all_official_passed':valid and not failed and p.returncode==0,'original_reproduction_passed':repro_ok,'original_reproduction_exit':repro.returncode}

def run_arms():
 config=read(OUT/'experiment.lock.json')
 paths={'bundle':PREP/'bundle.json','summary':OUT/'summary/frozen.json','runtime':ROOT/'runtime.py','driver':Path(__file__),'client':ROOT/'live_preflight.py','docker':ROOT/'run_local_pilot.py'}
 if any(sha(paths[k])!=v for k,v in config['hashes'].items()):raise RuntimeError('Frozen input or runner changed')
 if (OUT/'execution_started.json').exists():raise RuntimeError('Pilot already started; do not silently rerun arms')
 key=credential();bundle=read(PREP/'bundle.json');summary=read(paths['summary'])
 write(OUT/'execution_started.json',{'started_unix':time.time(),'lock_sha256':sha(OUT/'experiment.lock.json')})
 # Verify current baseline before any continuation calls.
 d=Docker(OUT);d.image_id=config['image_id']
 try:
  baseline=score(d,'',OUT,'baseline',config);write(OUT/'baseline_score.json',baseline)
  if baseline['status']!='scored' or baseline['failures']!=1 or baseline['target_passed'] or not baseline['regression_passed'] or baseline['original_reproduction_passed']:raise RuntimeError('Baseline no longer matches frozen assumptions')
 finally:d.cleanup()
 for method in config['order']:
  out=OUT/method;out.mkdir();d=Docker(out);d.image_id=config['image_id'];client=Client(key,config['model'],out);observations=[];start=time.monotonic();result=None
  print('START '+method,flush=True)
  try:
   agent=d.start()
   if d.exec(agent,['git','rev-parse','HEAD']).stdout.strip()!=config['base_commit']:raise RuntimeError('Commit mismatch')
   initial=d.exec(agent,['git','diff','--binary']).stdout
   (out/'initial_tracked.patch').write_text(initial,encoding='utf-8')
   def complete(messages,tools):
    tools=deepcopy(tools)
    for tool in tools:
     if tool['function']['name']=='execute_bash':tool['function']['description']='Run a noninteractive bash command in the isolated task container. Every call starts at /testbed. Timeout is 90 seconds. Network is disabled. No persistent shell or background-session API is provided.'
    choice=client.call({'model':config['model']['requested_model'],'temperature':config['temperature'],'thinking':config['thinking'],'max_tokens':config['max_output_tokens'],'messages':messages,'tools':tools,'tool_choice':'auto'},f'call_{len(client.calls)+1:03}')
    if choice.get('finish_reason')=='length':raise RuntimeError('Truncated response; no partial tools executed')
    return choice['message']
   def execute(name,a):
    if name=='execute_bash':
     p=d.exec(agent,['timeout','-k','5s','90s','bash','-lc',a['command']],check=False,timeout=110)
     value={'stdout':p.stdout[:24000],'stderr':p.stderr[:12000],'exit_code':p.returncode,'output_clipped':len(p.stdout)>24000 or len(p.stderr)>12000}
    elif name=='str_replace_editor':
     if a.get('command')=='view' and a.get('path')=='/workspace':value={'observation':VROOT}
     else:
      p=d.exec(agent,['python','/opt/editor.py'],input=json.dumps(a),check=False)
      value=json.loads(p.stdout) if p.returncode==0 else {'error':p.stderr}
    else:raise ValueError('Unknown environment tool')
    observations.append({'tool':name,'arguments':deepcopy(a),'result':value});write(out/'observations.json',observations)
    return value
   try:
    result=run(bundle,method,complete,execute,summary=summary,environment_verified=True,max_turns=config['max_turns'],max_environment_calls=config['max_environment_calls'],max_history_calls=config['max_history_calls'])
    write(out/'continuation.json',result)
   except Exception as e:
    result={'status':'execution_error','error_type':type(e).__name__,'error':str(e)};write(out/'continuation_error.json',result)
   finally:
    d.exec(agent,['git','add','-N','--','.'],check=False)
    (out/'all_changes.patch').write_text(d.exec(agent,['git','diff','--binary']).stdout,encoding='utf-8')
    patch=d.exec(agent,['git','diff','--binary','--','pydantic']).stdout
    (out/'candidate.patch').write_text(patch,encoding='utf-8')
   scored=score(d,patch,out,'candidate',config);write(out/'score.json',scored)
   # Identical live tools are available in all arms. A read is counted here,
   # but semantic redundancy is reviewed separately after all arms finish.
   totals={k:sum(c['usage'].get(k,0) for c in client.calls) for k in ('prompt_tokens','completion_tokens','total_tokens')}
   totals.update(model_calls=len(client.calls),environment_calls=len(observations),history_calls=sum(t.get('tool')=='read_history' for t in (result or {}).get('trace',[])),wall_seconds=round(time.monotonic()-start,2),stop_status=result['status'],score=scored)
   write(out/'metrics.json',totals);print('DONE '+method+' '+json.dumps(totals),flush=True)
  finally:d.cleanup()
 write(OUT/'execution_finished.json',{'finished_unix':time.time()})

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['summarize','freeze','run']);args=parser.parse_args()
 {'summarize':summarize,'freeze':freeze,'run':run_arms}[args.stage]()
