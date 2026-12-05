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

CASE=None
OUT=None
PREP=None
VROOT=None
from context_optimization.handoff_study.adapters.swe_gym.priority_evaluation import score
def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def credential():
 key=os.getenv('PARATERA_API_KEY') or getpass('Paratera API key (hidden): ')
 if not key:raise ValueError('Missing credential')
 return key

def run_arms():
 config=read(OUT/'experiment.lock.json')
 paths={'bundle':PREP/'bundle.json','summary':OUT/'summary/frozen.json','runtime':ROOT/'runtime.py','driver':Path(__file__),'client':ROOT/'live_preflight.py','docker':ROOT/'run_local_pilot.py','evaluation':ROOT/'priority_evaluation.py'}
 if any(sha(paths[k])!=v for k,v in config['hashes'].items()):raise RuntimeError('Frozen input or runner changed')
 if (OUT/'execution_started.json').exists():raise RuntimeError('Pilot already started; do not silently rerun arms')
 key=credential();bundle=read(PREP/'bundle.json');summary=read(paths['summary'])
 write(OUT/'execution_started.json',{'started_unix':time.time(),'lock_sha256':sha(OUT/'experiment.lock.json')})
 # Verify current baseline before any continuation calls.
 d=Docker(OUT);d.image_id=config['image_id']
 try:
  baseline=score(d,'',OUT,'baseline',config);write(OUT/'baseline_score.json',baseline)
  if baseline['status']!='scored' or baseline['failures']!=config['expected_failures'] or baseline['target_passed'] or not baseline['regression_passed'] or baseline['original_reproduction_passed'] is True:raise RuntimeError('Baseline no longer matches frozen assumptions')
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
      p=d.exec(agent,['python',config['editor']],input=json.dumps(a),check=False)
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
    patch=d.exec(agent,['git','diff','--binary','--',*config['product_paths']]).stdout
    (out/'candidate.patch').write_text(patch,encoding='utf-8')
   scored=score(d,patch,out,'candidate',config);write(out/'score.json',scored)
   # Identical live tools are available in all arms. A read is counted here,
   # but semantic redundancy is reviewed separately after all arms finish.
   totals={k:sum(c['usage'].get(k,0) for c in client.calls) for k in ('prompt_tokens','completion_tokens','total_tokens')}
   totals.update(model_calls=len(client.calls),environment_calls=len(observations),history_calls=sum(t.get('tool')=='read_history' for t in (result or {}).get('trace',[])),wall_seconds=round(time.monotonic()-start,2),stop_status=result['status'],score=scored)
   write(out/'metrics.json',totals);print('DONE '+method+' '+json.dumps(totals),flush=True)
  finally:d.cleanup()
 write(OUT/'execution_finished.json',{'finished_unix':time.time()})

NUMBERS = ('06','07','11','15','20')

def select(number):
 global CASE, OUT, PREP, VROOT
 PREP=next((DATASETS_ROOT / 'swe_gym/prepared').glob(number+'_*'));CASE=PREP.name
 OUT=EXPERIMENTS_ROOT / 'swe_gym'/('priority-five-v1-'+CASE)
 VROOT=('/workspace/python__mypy__0.820' if number=='11' else read(DATASETS_ROOT / 'swe_gym/environment_readiness'/CASE/'manifest.json')['virtual_root'])

def prepare():
 for number in NUMBERS:
  select(number)
  if (OUT/'experiment.lock.json').exists():
   print('Already frozen '+CASE,flush=True);continue
  OUT.mkdir(exist_ok=False);(OUT/'summary').mkdir()
  snapshot_code(OUT, 'swe_gym')
  summary_source=(EXPERIMENTS_ROOT / 'swe_gym/mypy-10308-preflight-02/summary_frozen_reviewed.json' if number=='11' else PREP/'summary_draft.json')
  summary=read(summary_source)
  # Preserve prefix-only facts. The old draft's environment caveat refers to the
  # historical checkpoint, not the separately validated current Docker image.
  write(OUT/'summary/frozen.json',summary)
  bundle=read(PREP/'bundle.json');ready=read(DATASETS_ROOT / 'swe_gym/environment_readiness'/CASE/'readiness.json')
  if not ready['ready']:raise RuntimeError('Environment not ready')
  known={n['id'] for n in bundle['history_nodes']}
  if number!='11':
   for fact in summary['verified_findings']:
    if any(n not in known for n in fact['node_ids']):raise ValueError('Invalid summary evidence')
    if any(i>=bundle['cut'] for i in fact['message_indices']):raise ValueError('Post-cut evidence')
  write(OUT/'summary/review.json',{'approved':True,'source':str(summary_source),'source_sha256':sha(summary_source),'basis':'Existing prefix-grounded draft facts checked against archived source nodes; mypy reuses previously reviewed frozen summary. No new API generation.','new_api_tokens':0,'cross_case_caveat':'Summary provenance differs from the original Pydantic model-generated summary; compare methods within each case.'})
  order=list(METHODS);random.Random(int(number)).shuffle(order)
  products={'06':['dask',':(exclude)dask/**/tests/**'],'07':['monai'],'11':['mypy',':(exclude)mypy/test/**'],'15':['moto'],'20':['conan','conans',':(exclude)conans/test/**']}[number]
  config={'case':CASE,'cut':bundle['cut'],'image_id':ready['image_id'],'base_commit':ready['commit'],'methods':list(METHODS),'order':order,'order_seed':int(number),'repetitions':1,'model':read(ROOT/'config.json')['model'],'max_turns':24,'max_environment_calls':30,'max_history_calls':6,'max_output_tokens':2048,'command_timeout_seconds':90,'evaluation_timeout_seconds':180,'temperature':0,'thinking':{'type':'disabled'},'total_token_cap':None,'expected_failures':ready.get('expected_failures',ready.get('official_target_baseline_failures')),'product_paths':products,'editor':'/opt/pilot-editor.py' if number=='11' else '/opt/editor.py','evaluation':'Official FAIL_TO_PASS and PASS_TO_PASS, with frozen test-ID expansion; independent fresh container and product-only patch. Original prefix reproduction checked where present; absent for moto/conan.','success_criterion':'All official tests pass, plus immutable original reproduction where present; stop status reported separately.','summary_cost_policy':'Reuse existing reviewed summary or prefix-grounded local draft. No new summary API calls. Continuation usage separate from historical preparation costs.','scope':'Single repetition per case; historical mypy pilot is not counted as an arm.','budget_policy':'Same continuation limits as Pydantic. No result-dependent retries or extensions.','hashes':{'bundle':sha(PREP/'bundle.json'),'summary':sha(OUT/'summary/frozen.json'),'runtime':sha(ROOT/'runtime.py'),'driver':sha(Path(__file__)),'client':sha(ROOT/'live_preflight.py'),'docker':sha(ROOT/'run_local_pilot.py'),'evaluation':sha(ROOT/'priority_evaluation.py')}}
  write(OUT/'experiment.lock.json',config)
  print('FROZEN '+CASE,flush=True)

def baseline_all():
 for number in NUMBERS:
  select(number);config=read(OUT/'experiment.lock.json');d=Docker(OUT);d.image_id=config['image_id']
  try:
   result=score(d,'',OUT,'preflight_baseline',config)
   write(OUT/'preflight_baseline_score.json',result)
   if result['status']!='scored' or result['failures']!=config['expected_failures'] or result['target_passed'] or not result['regression_passed'] or result['original_reproduction_passed'] is True:raise RuntimeError('Baseline mismatch '+CASE)
   print('BASELINE '+CASE+' '+json.dumps(result),flush=True)
  finally:d.cleanup()

def campaign():
 global credential
 # Ask once. Never export the credential to child processes or save it in files.
 key=credential();credential=lambda:key
 for number in NUMBERS:
  select(number)
  if (OUT/'execution_finished.json').exists():
   print('SKIP completed '+CASE,flush=True);continue
  if (OUT/'execution_started.json').exists():raise RuntimeError('Partial prior run requires offline audit; refusing to repeat paid calls')
  run_arms()

if __name__=='__main__':
 parser=argparse.ArgumentParser();parser.add_argument('stage',choices=['prepare','baseline','run']);args=parser.parse_args()
 {'prepare':prepare,'baseline':baseline_all,'run':campaign}[args.stage]()

