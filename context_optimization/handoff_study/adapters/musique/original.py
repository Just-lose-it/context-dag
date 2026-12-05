"""Same diagnostic item, unchanged original nested policy; current provider transport only."""
from context_optimization.handoff_study.common.experiments import snapshot_code, new_run_path
from getpass import getpass
import json
from context_optimization.handoff_study.common import io as driver
from context_optimization.handoff_study.common.paths import REPO_ROOT, DATASETS_ROOT, EXPERIMENTS_ROOT, CONFIG_PATH
from context_optimization.handoff_study.common.client import Client
from benchmarks.musique.multilevel import plan_branches, dag_policy, BUDGET
from benchmarks.musique.run import convert, score

def main():
    bench = REPO_ROOT/'benchmarks/musique'
    selected = json.loads((bench/'selection_multilevel.json').read_text(encoding='utf-8'))['ids']['branch_4hop3'][0]
    item = next(json.loads(line) for line in (DATASETS_ROOT/'musique/data/musique_ans_v1.0_dev.jsonl').open(encoding='utf-8') if json.loads(line)['id']==selected)
    out = new_run_path('musique', 'musique-original-nested-01')
    out.mkdir(parents=True, exist_ok=False); (out/'provider').mkdir()
    snapshot_code(out, 'musique')
    config=driver.read(CONFIG_PATH)['model']
    client=Client(getpass('API credential (hidden): ').strip(),config,out/'provider')
    class Adapter:
        def __init__(self):self.usages=[]
        def __call__(self,messages):
            if sum(u.get('total_tokens',0) for u in self.usages)>=BUDGET:raise RuntimeError('total token budget exhausted')
            payload={'model':config['requested_model'],'temperature':0,'thinking':{'type':'disabled'},'max_tokens':1200,
                     'messages':messages,'response_format':{'type':'json_object'}}
            choice=client.call(payload,'call_%03d'%(len(self.usages)+1))
            self.usages.append(client.calls[-1].get('usage') or {})
            if sum(u.get('total_tokens',0) for u in self.usages)>BUDGET:raise RuntimeError('total token budget exceeded')
            return choice['message']['content']
    adapter=Adapter();telemetry={};result={'id':selected,'policy':'original_nested','budget':BUDGET,
        'model':config['requested_model'],'transport_only_adaptation':True}
    try:
        question=convert(item);branches=plan_branches(question,adapter);result['plan']=branches
        prediction,nodes,counts,events=dag_policy(question,adapter,branches,nested=True,telemetry=telemetry)
        result.update(prediction=prediction,nodes=nodes,counts=counts,events=events,score=score(prediction,item))
    except Exception as error:result['error']=type(error).__name__+': '+str(error)
    finally:
        if 'dag' in telemetry:result.update(events=list(telemetry['dag'].events),counts=telemetry['counts'],nodes=len(telemetry['dag'].nodes))
        result.update(calls=len(adapter.usages),tokens=sum(u.get('total_tokens',0) for u in adapter.usages))
        driver.write_new(out/'result.json',result);print(json.dumps(result,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
