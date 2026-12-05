"""Build and verify the six priority portable environments, without model calls.

Test patches are applied only to disposable evaluator containers. Images contain
only base source, dependencies and the pre-handoff edits, never gold patches.
"""
import argparse
import json
from pathlib import Path
import shutil
import subprocess
import uuid
import xml.etree.ElementTree as ET

ROOT=Path(__file__).resolve().parent
CASES=ROOT.parent/'swe-gym-selected-20/cases'
OUT=ROOT/'environment_readiness'
RECIPES={
 '06': ('3.9', "python -m pip install 'setuptools==59.8.0' 'numpy==1.22.4' 'scipy==1.8.1' 'pandas==1.5.3' 'pytest==6.2.5' 'pytest-xdist<3' 'fsspec<2024' toolz cloudpickle partd pyyaml packaging && python -m pip install -e .", 'import dask.array, scipy, numpy'),
 '07': ('3.10', "python -m pip install typing_extensions && python -m pip install --no-deps 'torch==1.13.1+cpu' --index-url https://download.pytorch.org/whl/cpu && python -m pip install 'numpy==1.24.4' 'scipy==1.10.1' 'pytest==7.4.4' parameterized nibabel && python -m pip install --no-build-isolation -e .", 'import monai, torch; from monai.losses import SSIMLoss'),
 '10': ('3.10', "python -m pip install -e . && python -m pip install 'pytest==7.4.4' pytest-mock dirty-equals hypothesis 'httpx<0.28' email-validator typing-inspect pytest-examples", 'import pydantic, pydantic_core; from pydantic import dataclasses'),
 '15': ('3.10', "python -m pip install -e '.[dynamodb]' && python -m pip install 'pytest==7.4.4' 'sure<3' 'responses<0.24' 'werkzeug<3' 'flask<3' 'boto3<1.29' 'botocore<1.32'", 'import moto, boto3; from moto import mock_dynamodb'),
 '20': ('3.10', "python -m pip install -r conans/requirements.txt -r conans/requirements_server.txt -r conans/requirements_dev.txt && python -m pip install -e .", 'import conans; from conan import ConanFile'),
}

def write(p,v):p.write_text(json.dumps(v,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
def docker(args,*,input=None,check=True,timeout=300):
 p=subprocess.run(['docker',*args],input=input.encode('utf-8') if isinstance(input,str) else input,capture_output=True,timeout=timeout)
 p.stdout=p.stdout.decode('utf-8',errors='replace');p.stderr=p.stderr.decode('utf-8',errors='replace')
 if check and p.returncode:raise RuntimeError(p.stderr[-4000:]+p.stdout[-4000:])
 return p
def case_path(number):return next(CASES.glob(number+'_*'))
def tag(number):return 'context-handoff-'+case_path(number).name.lower().replace('_','-')+':ready-v1'

def prepare(number):
 case=case_path(number); dest=OUT/case.name;dest.mkdir(parents=True,exist_ok=True)
 env=json.loads((case/'task_environment.json').read_text(encoding='utf-8'))
 plan=json.loads((ROOT/'prepared'/case.name/'replay_plan.json').read_text(encoding='utf-8'))
 edits=[c['arguments'] for a in plan['actions'] for c in a['calls'] if c['name']=='str_replace_editor' and c['arguments'].get('command')!='view']
 paths=[c['arguments']['path'] for a in plan['actions'] for c in a['calls'] if 'path' in c['arguments'] and c['arguments']['path'].startswith('/workspace/')]
 virtual='/'.join(paths[0].split('/')[:3])
 write(dest/'prefix_edits.json',edits)
 shutil.copyfile(ROOT/'container/editor.py',dest/'editor.py')
 (dest/'replay.py').write_text("import json,sys\nsys.path.insert(0,'/opt')\nfrom editor import editor\nfor a in json.load(open('/opt/prefix_edits.json')):\n print(editor(a))\n",encoding='utf-8')
 version,install,smoke=RECIPES[number]
 lines=[f'FROM python:{version}-slim',
 'RUN apt-get update && apt-get install -y --no-install-recommends git gcc g++ make && rm -rf /var/lib/apt/lists/*',
 'WORKDIR /testbed',
 f"RUN git init && git remote add origin https://github.com/{env['repo']}.git && git fetch --depth 1 origin {env['base_commit']} && git checkout --detach FETCH_HEAD",
 'RUN python -m pip install "pip<25" "setuptools<70" wheel',
 'RUN '+install,
 f'RUN mkdir -p /workspace && ln -s /testbed {virtual} && ln -s /testbed /repo',
 'COPY editor.py /opt/editor.py','COPY prefix_edits.json /opt/prefix_edits.json','COPY replay.py /opt/replay.py',
 'RUN python /opt/replay.py && python -m pip check && python -m pip freeze > /opt/requirements.freeze',
 'RUN useradd --uid 1000 --create-home pilot && chown -R pilot:pilot /testbed /tmp/pilot-editor-undo.json',
 'USER pilot','ENV PYTHONPATH=/testbed PYTHONDONTWRITEBYTECODE=1 OPENBLAS_NUM_THREADS=1 OMP_NUM_THREADS=1 AWS_ACCESS_KEY_ID=testing AWS_SECRET_ACCESS_KEY=testing AWS_DEFAULT_REGION=us-east-1 AWS_EC2_METADATA_DISABLED=true',
 'WORKDIR /testbed','CMD ["sleep", "infinity"]']
 # Some prefixes have no writes, so no undo state yet.
 lines[-5]="RUN useradd --uid 1000 --create-home pilot && if [ ! -f /tmp/pilot-editor-undo.json ]; then echo '{}' > /tmp/pilot-editor-undo.json; fi && chown -R pilot:pilot /testbed /tmp/pilot-editor-undo.json"
 (dest/'Dockerfile').write_text('\n'.join(lines)+'\n',encoding='utf-8')
 write(dest/'manifest.json',{'case':case.name,'commit':env['base_commit'],'virtual_root':virtual,'image':tag(number),'smoke':smoke,'environment':'portable compatibility image','prefix_edits':len(edits)})
 return dest

def build(number):
 dest=prepare(number)
 with (dest/'build.log').open('w',encoding='utf-8') as f:
  p=subprocess.run(['docker','build','--progress=plain','-t',tag(number),str(dest)],stdout=f,stderr=subprocess.STDOUT,timeout=2400)
 if p.returncode:raise RuntimeError('Build failed: '+str(dest/'build.log'))
 print('Built '+number,flush=True)

def validate(number):
 case=case_path(number);dest=OUT/case.name;manifest=json.loads((dest/'manifest.json').read_text(encoding='utf-8'))
 evaluator=json.loads((case/'evaluator_only/reference_and_tests.json').read_text(encoding='utf-8'))
 name='handoff-ready-'+number+'-'+uuid.uuid4().hex[:8]
 report={'case':case.name,'ready':False,'network':'none','gold_patch_used':False}
 try:
  docker(['run','-d','--name',name,'--network','none','--cap-drop','ALL','--security-opt','no-new-privileges','--memory','4g','--cpus','2',tag(number)])
  def execute(args,**kw):return docker(['exec','-i',name,*args],**kw)
  image=json.loads(docker(['image','inspect',tag(number)]).stdout)[0]
  report['image_id']=image['Id'];report['commit']=execute(['git','rev-parse','HEAD']).stdout.strip()
  assert report['commit']==manifest['commit']
  execute(['python','-c',manifest['smoke']])
  execute(['python','-m','pip','check'])
  (dest/'requirements.freeze').write_text(execute(['cat','/opt/requirements.freeze']).stdout,encoding='utf-8')
  (dest/'checkpoint.patch').write_text(execute(['git','diff']).stdout,encoding='utf-8')
  # Reproduction is a separate observation, not a replacement for official tests.
  if number in ('06','07','10'):
   filename='test_lstsq_issue.py' if number=='06' else 'reproduce_error.py'
   p=execute(['python',filename],check=False)
   (dest/'reproduction.txt').write_text(p.stdout+p.stderr,encoding='utf-8')
   expected={'06':'Unexpected residuals shape','07':'loss.requires_grad: False','10':'a(b=1, c=2)'}[number]
   if expected not in p.stdout+p.stderr:raise RuntimeError('Prefix reproduction differs from expected observation')
  execute(['git','apply','--whitespace=nowarn','-'],input=evaluator['test_patch'])
  tests=list(dict.fromkeys(evaluator['FAIL_TO_PASS']+evaluator['PASS_TO_PASS']))
  incomplete=[t for t in tests if '[' in t and not t.endswith(']')]
  if incomplete:
   files=sorted({t.split('::')[0] for t in incomplete})
   collected=execute(['python','-m','pytest','--collect-only','-q','-o','addopts=',*files])
   ids=[line.strip() for line in collected.stdout.splitlines() if '::' in line and line.startswith(tuple(files))]
   expansion={t:[i for i in ids if i.startswith(t)] for t in incomplete}
   if any(not v for v in expansion.values()):raise RuntimeError('Cannot resolve incomplete dataset test IDs')
   write(dest/'test_id_expansions.json',expansion)
   tests=list(dict.fromkeys(i for t in tests for i in expansion.get(t,[t])))
  p=execute(['timeout','600s','python','-m','pytest','-q','-o','addopts=','--junitxml=/tmp/readiness.xml',*tests],check=False,timeout=630)
  (dest/'baseline_tests.txt').write_text(p.stdout+p.stderr,encoding='utf-8')
  xml=execute(['cat','/tmp/readiness.xml'],check=False)
  if xml.returncode:raise RuntimeError('No JUnit report; inspect baseline_tests.txt')
  (dest/'baseline_junit.xml').write_text(xml.stdout,encoding='utf-8')
  nodes=ET.fromstring(xml.stdout).findall('.//testcase')
  counts={k:sum(n.find(k) is not None for n in nodes) for k in ('failure','error','skipped')}
  report.update(tests=len(nodes),expected_tests=len(tests),expected_failures=len(evaluator['FAIL_TO_PASS']),returncode=p.returncode,**counts)
  failed_names={n.attrib['name'] for n in nodes if n.find('failure') is not None}
  expected_names={t.split('::')[-1] for t in evaluator['FAIL_TO_PASS']}
  report['failed_names']=sorted(failed_names)
  report['ready']=len(nodes)==len(tests) and counts['error']==0 and counts['skipped']==0 and failed_names==expected_names and p.returncode==1
 except Exception as e:report['error_detail']=str(e)
 finally:
  docker(['rm','-f',name],check=False)
  write(dest/'readiness.json',report)
 print(json.dumps(report),flush=True)
 return report['ready']

if __name__=='__main__':
 p=argparse.ArgumentParser();p.add_argument('number',choices=list(RECIPES));p.add_argument('--validate-only',action='store_true');a=p.parse_args()
 if not a.validate_only:build(a.number)
 raise SystemExit(0 if validate(a.number) else 1)
