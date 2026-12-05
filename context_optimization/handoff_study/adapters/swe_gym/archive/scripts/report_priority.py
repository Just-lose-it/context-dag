"""Local-only aggregate of paid experiment results, including unfinished arms."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent

def read(p):return json.loads(p.read_text(encoding='utf-8'))

def build():
 cases=[]
 for folder in sorted((ROOT/'runs').glob('priority-five-v1-*')):
  if not folder.is_dir():continue
  lock=read(folder/'experiment.lock.json');case=lock['case']
  paths={'bundle':ROOT/'prepared'/case/'bundle.json','summary':folder/'summary/frozen.json','runtime':ROOT/'runtime.py','driver':ROOT/'compare_priority.py','client':ROOT/'live_preflight.py','docker':ROOT/'run_local_pilot.py','evaluation':ROOT/'priority_evaluation.py'}
  integrity={k:hashlib.sha256(paths[k].read_bytes()).hexdigest()==v for k,v in lock['hashes'].items()}
  arms=[]
  for method in lock['order']:
   dest=folder/method
   calls=[read(p) for p in sorted(dest.glob('call_[0-9][0-9][0-9].json'))]
   usage=[c['response']['usage'] for c in calls]
   item={'method':method,'model_calls':len(calls),'prompt_tokens':sum(u['prompt_tokens'] for u in usage),'completion_tokens':sum(u['completion_tokens'] for u in usage),'total_tokens':sum(u['total_tokens'] for u in usage),'cached_input_tokens':sum(u.get('prompt_tokens_details',{}).get('cached_tokens',0) for u in usage),'status':'not_started' if not dest.exists() else 'in_progress','score':None}
   if (dest/'metrics.json').exists():
    m=read(dest/'metrics.json');item.update(status=m['stop_status'],score=m['score'],history_calls=m['history_calls'],environment_calls=m['environment_calls'])
   if calls:
    first=usage[0]['prompt_tokens'];item.update(first_input_tokens=first,initial_input_repeated=first*len(calls),new_context_repeated=item['prompt_tokens']-first*len(calls))
   arms.append(item)
  cases.append({'case':case,'finished':(folder/'execution_finished.json').exists(),'frozen_integrity':integrity,'summary_provenance':read(folder/'summary/review.json'),'arms':arms})
 report={'scope':'Remaining five priority cases, one repetition per method. Prior Pydantic experiment remains separate due to summary provenance.','paid_usage_scope':'Continuation calls only; no new summary generation or local analysis API calls.','cases':cases,'continuation_total_tokens':sum(a['total_tokens'] for c in cases for a in c['arms']),'completed_arms':sum(a['score'] is not None for c in cases for a in c['arms']),'successful_arms':sum(bool(a['score'] and a['score'].get('task_completed')) for c in cases for a in c['arms'])}
 (ROOT/'runs/priority-five-v1-comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
 return report

if __name__=='__main__':
 report=build()
 for c in report['cases']:
  for a in c['arms']:
   s=a['score'] or {}
   print(c['case'][:2],a['method'],a['status'],'calls',a['model_calls'],'tokens',a['total_tokens'],'complete',s.get('task_completed'),'history',a.get('history_calls'))
 print('TOTAL',report['continuation_total_tokens'],'SCORED',report['completed_arms'],'SUCCESS',report['successful_arms'])
