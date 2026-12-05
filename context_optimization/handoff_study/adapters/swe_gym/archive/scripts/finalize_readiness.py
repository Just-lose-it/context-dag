"""Check reusable image IDs and editor operations; consolidate existing test evidence."""
import json
from pathlib import Path
import sys
import uuid
sys.path.insert(0,str(Path(__file__).resolve().parent))
from prepare_priority_envs import ROOT, OUT, docker, write

run=ROOT/'runs/mypy-local-20261202T133913Z-fabdc9'
extended=json.loads((run/'extended_evaluation.json').read_text(encoding='utf-8'))
records=[]
for number in ('06','07','10','11','15','20'):
 if number=='11':
  image=json.loads((run/'image.json').read_text(encoding='utf-8'))[0]['Id']
  record={'case':'11_python__mypy-10308','ready':True,'image_id':image,'commit':'1567e36165b00d532f232cb3d33d1faf04aaf63d','official_target_baseline_failures':1,'official_target_candidate_passed':True,'extended_baseline':extended['baseline'],'extended_candidate':extended['candidate'],'original_reproduction_after_patch':extended['candidate_original_reproduction'],'note':'Environment ready; candidate still times out on original reproduction. One source-marked skip in supplemental protocol suite.'}
  dest=OUT/record['case'];dest.mkdir(parents=True,exist_ok=True)
  (dest/'requirements.freeze').write_text((run/'requirements.freeze').read_text(encoding='utf-8'),encoding='utf-8')
  editor='/opt/pilot-editor.py'
 else:
  dest=next(OUT.glob(number+'_*'));record=json.loads((dest/'readiness.json').read_text(encoding='utf-8'));image=record['image_id'];editor='/opt/editor.py'
 name='handoff-final-'+number+'-'+uuid.uuid4().hex[:8]
 try:
  info=json.loads(docker(['image','inspect',image]).stdout)[0]
  if info['Id']!=image:raise RuntimeError('Image ID mismatch')
  docker(['run','-d','--name',name,'--network','none','--cap-drop','ALL','--security-opt','no-new-privileges',image])
  docker(['exec',name,'python','-m','pip','check'])
  for operation in ({'command':'create','path':'/testbed/.readiness-editor-probe','file_text':'environment probe\n'},{'command':'undo_edit','path':'/testbed/.readiness-editor-probe'}):
   response=json.loads(docker(['exec','-i',name,'python',editor],input=json.dumps(operation)).stdout)
   if 'error' in response:raise RuntimeError(str(response))
  docker(['exec',name,'test','!','-e','/testbed/.readiness-editor-probe'])
  record['editor_create_undo_verified']=True
  record['pip_check_passed']=True
 except Exception as e:
  record.update(ready=False,final_error=str(e))
 finally:docker(['rm','-f',name],check=False)
 write(dest/'readiness.json',record)
 freeze=(dest/'requirements.freeze').read_text(encoding='utf-8')
 (dest/'constraints.lock.txt').write_text('\n'.join(l for l in freeze.splitlines() if '==' in l and not l.startswith('#'))+'\n',encoding='utf-8')
 records.append(record)
result={'scope':'06,07,10,11,15,20; portable Linux CPU environments; case 06 is a control','all_ready':all(r['ready'] for r in records),'reuse_rule':'Use the exact local image_id. Do not rebuild or update dependencies between paired arms. Revalidate after any image change.','future_errors_ruled_out':False,'records':records}
write(OUT/'priority_six.lock.json',result)
print(json.dumps(result),flush=True)
raise SystemExit(0 if result['all_ready'] else 1)
