"""Local-only v3 six-case ledger, including in-progress runs."""
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
def read(p):return json.loads(p.read_text(encoding='utf-8'))

def build():
    folders=[ROOT/'runs/moto-subgoal-handoff-v3-test-01']+sorted((ROOT/'runs').glob('subgoal-handoff-v3-*-test-01'))
    rows=[]
    for folder in folders:
        config=read(folder/'experiment.lock.json');p=folder/'summary_subgoals'
        records=[read(f) for f in sorted(p.glob('call_[0-9][0-9][0-9].json'))]
        observations=read(p/'observations.json') if (p/'observations.json').exists() else []
        index=0;first_pass=None;totals=[];queries=[]
        for i,x in enumerate(records,1):
            totals.append(x['response']['usage']['total_tokens'])
            for c in x['response']['choices'][0]['message'].get('tool_calls',[]):
                name=c['function']['name'];args=json.loads(c['function']['arguments'])
                if name=='read_history':queries.append(args);continue
                if name=='finish' or index>=len(observations):continue
                event=observations[index];index+=1
                if name!=event['tool'] or args!=event['arguments']:raise RuntimeError('Observation alignment mismatch')
                value=event['result'];command=args.get('command','')
                if first_pass is None and name=='execute_bash' and any(t in command for t in ('repro.py','reproduce_error.py','test_lstsq_issue.py')) and value.get('exit_code')==0:
                    stdout=value.get('stdout','')
                    if any(t in stdout.upper() for t in ('PASSED','SHAPE IS CORRECT','LOSS.REQUIRES_GRAD: TRUE')) or stdout.strip()=='x(y=3) a(b=1)':first_pass=i
        row={'case':config['case'],'run':str(folder.relative_to(ROOT)),'model_calls':len(records),'total_recorded_tokens':sum(totals),'history_requests':queries,'history_calls':len(queries),'status':'not_started' if not records else 'in_progress','score':None,'task_completed':None,'self_repro_first_pass_turn':first_pass,'self_repro_first_pass_cost':sum(totals[:first_pass]) if first_pass else None,'later_cost':sum(totals[first_pass:]) if first_pass else None}
        if (p/'metrics.json').exists():
            metrics=read(p/'metrics.json');score=metrics['score'];row.update(status=metrics['stop_status'],environment_calls=metrics['environment_calls'],score=score,task_completed=score.get('task_completed',score.get('all_official_passed',False) and score.get('original_reproduction_passed') is True))
            test_log=p/'candidate_tests.txt'
            if test_log.exists() and "NameError: name 'Set' is not defined" in test_log.read_text(encoding='utf-8'):
                row['failure_classification']='candidate_code_import_error'
                row['failure_detail']='Model added Set type annotations without importing Set. Independent reproduction and test collection both fail; raw scorer reports harness_error, not an environment dependency diagnosis.'
        rows.append(row)
    result={'version':'v3 current','rows':rows,'scored':sum(r['score'] is not None for r in rows),'valid_test_scores':sum(r['score'] is not None and r['score']['status']=='scored' for r in rows),'successful':sum(r['task_completed'] is True for r in rows),'recorded_tokens':sum(r['total_recorded_tokens'] for r in rows),'new_summary_api_calls':0,'limitations':['Single run per case; different summaries and interfaces from v1/v2.','Self-written reproduction markers differ across runs; stage split is descriptive, not uniform independent scoring.','Moto resumed after its initial three-call early stop at user request; other five have no no-read early-stop rule.','Thinking disabled and downstream logs not compressed.']}
    (ROOT/'runs/v3-six-case-results.json').write_text(json.dumps(result,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return result

if __name__=='__main__':
    result=build()
    for r in result['rows']:print(r['case'][:2],r['status'],'calls',r['model_calls'],'tokens',r['total_recorded_tokens'],'reads',r['history_requests'],'completed',r['task_completed'])
    print('SCORED',result['scored'],'SUCCESS',result['successful'],'TOKENS',result['recorded_tokens'])
