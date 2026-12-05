"""Exact provider-token accounting; marginal batches include messages and tool output."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent/'runs/pydantic-8511-five-arm-v1'
METHODS=['no_history','full_history','summary_only','summary_verbose','summary_nodes']
def read(p):return json.loads(p.read_text(encoding='utf-8'))
report={}
for method in METHODS:
 folder=ROOT/method;records=[read(p) for p in sorted(folder.glob('call_[0-9][0-9][0-9].json'))]
 trace=read(folder/'continuation.json')['trace'];events={}
 for e in trace:
  if 'tool' in e:events.setdefault(e['turn'],[]).append(e)
 p=[r['response']['usage']['prompt_tokens'] for r in records];n=len(p)
 turns=[]
 for i,r in enumerate(records):
  reply=r['response']['choices'][0]['message'];calls=reply.get('tool_calls',[])
  batch=[]
  for c in calls:
   a=json.loads(c['function']['arguments']);desc=(a.get('command','')+' '+a.get('path','')).replace('\n',' ')
   if c['function']['name']=='execute_bash':desc=a['command'].replace('\n',' ')
   batch.append({'tool':c['function']['name'],'arguments':a,'description':desc})
  observations=events.get(i,[])
  delta=p[i+1]-p[i] if i+1<n else None
  turns.append({'call':i+1,'input_tokens':p[i],'output_tokens':r['response']['usage']['completion_tokens'],
   'batch':batch,'observations':[{k:e[k] for k in ('tool','arguments','observation')} for e in observations],
   'next_input_growth':delta,'later_request_count':n-i-1,
   'batch_cumulative_input_contribution':delta*(n-i-1) if delta is not None else 0,
   'assistant_text':reply.get('content')})
 first_edit=next(t['call'] for t in turns if any(b['tool']=='str_replace_editor' and b['arguments'].get('command') in ('str_replace','insert') and '/pydantic/' in b['arguments'].get('path','') for b in t['batch']))
 fixed=p[0]*n;growth=sum(p)-fixed;output=sum(t['output_tokens'] for t in turns)
 assert growth==sum(t['batch_cumulative_input_contribution'] for t in turns)
 prefix_ok=all(records[i+1]['request']['messages'][:len(records[i]['request']['messages'])]==records[i]['request']['messages'] for i in range(n-1))
 tools_stable=all(r['request']['tools']==records[0]['request']['tools'] for r in records)
 report[method]={'calls':n,'first_input':p[0],'fixed_initial_input_repeated':fixed,'new_history_repeated':growth,'output':output,'total':sum(p)+output,'cached_input':sum(r['response']['usage'].get('prompt_tokens_details',{}).get('cached_tokens',0) for r in records),
 'first_edit_call':first_edit,'through_first_edit_tokens':sum(t['input_tokens']+t['output_tokens'] for t in turns[:first_edit]),'after_first_edit_tokens':sum(t['input_tokens']+t['output_tokens'] for t in turns[first_edit:]),'unchanged_message_prefix':prefix_ok,'unchanged_tools':tools_stable,'turns':turns}
(ROOT/'token_trajectory_analysis.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
for method,r in report.items():
 print('\nMETHOD',method,json.dumps({k:v for k,v in r.items() if k!='turns'}))
 for t in r['turns']:
  print('CALL',t['call'],'IN',t['input_tokens'],'OUT',t['output_tokens'],'DELTA',t['next_input_growth'],'WEIGHTED',t['batch_cumulative_input_contribution'])
  for b in t['batch']:print(' ACTION',b['tool'],b['description'][:230])
  for o in t['observations']:
   value=o['observation'];s=json.dumps(value,ensure_ascii=True)
   print(' RESULT',s[-350:])
