"""Single Moto test of the current locally prepared v3 handoff. No summarizer."""
from pathlib import Path
from copy import deepcopy
import json
import sys
import time
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study import compare_priority as driver
from context_optimization.handoff_study import handoff_v3

class EarlyStop(Exception):pass

def continuation(bundle,method,complete,execute,summary,**kwargs):
    calls=0;reads=0;last_messages=[]
    def guarded(messages,tools):
        nonlocal calls,reads,last_messages
        last_messages=deepcopy(messages)
        if calls>=3 and reads==0:raise EarlyStop()
        reply=complete(messages,tools);calls+=1
        reads+=sum(c['function']['name']=='read_history' for c in reply.get('tool_calls',[]))
        return reply
    try:return handoff_v3.run(bundle,summary,guarded,execute,method=method,**kwargs)
    except EarlyStop:return {'status':'early_stop_no_history_read_in_first_3_calls','messages':last_messages,'trace':[],'history_calls':0,'model_calls':calls,'downstream_compression':False}

def main():
    driver.select('15');source=driver.OUT
    release=ROOT/'versions/v3_subgoal_handoff';lock=driver.read(release/'release.lock.json')
    if driver.sha(ROOT/'handoff_v3.py')!=lock['implementation']['sha256']:raise RuntimeError('Current v3 differs from prepared release')
    item=next(r for r in lock['records'] if r['case']==driver.CASE);summary=release/item['summary']
    if driver.sha(summary)!=item['summary_sha256']:raise RuntimeError('Prepared summary changed')
    out=ROOT/'runs/moto-subgoal-handoff-v3-test-01'
    out.mkdir(exist_ok=False);(out/'summary').mkdir()
    (out/'summary/frozen.json').write_bytes(summary.read_bytes())
    config=driver.read(source/'experiment.lock.json')
    config.update(methods=['summary_subgoals'],order=['summary_subgoals'],scope='One Moto current-v3 subgoal-handoff test, prepared summaries only; no downstream compression.',early_stop='Before model request4 if no read_history in first3 responses.')
    config['hashes']['summary']=driver.sha(out/'summary/frozen.json')
    driver.write(out/'experiment.lock.json',config)
    driver.write(out/'handoff_release.json',{'release_sha256':driver.sha(release/'release.lock.json'),'implementation_sha256':driver.sha(ROOT/'handoff_v3.py'),'adapter_sha256':driver.sha(Path(__file__)),'summary_api_calls':0,'downstream_compression':False,'prepared_unix':time.time()})
    (out/'system_prompt.txt').write_text(handoff_v3.SYSTEM+'\n',encoding='utf-8')
    driver.OUT=out;driver.run=continuation
    driver.run_arms()
    arm=out/'summary_subgoals';calls=[driver.read(f) for f in sorted(arm.glob('call_[0-9][0-9][0-9].json'))]
    queries=[json.loads(c['function']['arguments']) for r in calls for c in r['response']['choices'][0]['message'].get('tool_calls',[]) if c['function']['name']=='read_history']
    driver.write(out/'result.json',{'history_requests':queries,'model_calls':len(calls),'total_tokens':sum(r['response']['usage']['total_tokens'] for r in calls),'summary_api_calls':0,'metrics':driver.read(arm/'metrics.json')})

if __name__=='__main__':main()
