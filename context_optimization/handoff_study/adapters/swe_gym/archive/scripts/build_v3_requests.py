"""Export exact v3 input payloads without credentials, network, or API access."""
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study.handoff_v3 import SYSTEM,validate,history_schema
from context_optimization.handoff_study.runtime import environment_tools

def build():
    release=ROOT/'versions/v3_subgoal_handoff'
    lock=json.loads((release/'release.lock.json').read_text(encoding='utf-8'))
    if hashlib.sha256((ROOT/'handoff_v3.py').read_bytes()).hexdigest()!=lock['implementation']['sha256']:raise RuntimeError('Frozen v3 implementation changed')
    model=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))['model']['requested_model']
    out=release/'requests';out.mkdir(exist_ok=True)
    for record in lock['records']:
        path=release/record['summary'];data=path.read_bytes()
        if hashlib.sha256(data).hexdigest()!=record['summary_sha256']:raise RuntimeError('Frozen summary changed')
        summary=json.loads(data);bundle_path=ROOT/'prepared'/record['case']/'bundle.json'
        if hashlib.sha256(bundle_path.read_bytes()).hexdigest()!=record['bundle_sha256']:raise RuntimeError('Frozen prefix changed')
        bundle=json.loads(bundle_path.read_text(encoding='utf-8'));validate(bundle,summary)
        for method in ('summary_only','summary_subgoals'):
            tools=environment_tools(bundle['environment_tools'])
            for tool in tools:
                if tool['function']['name']=='execute_bash':tool['function']['description']='Run a noninteractive bash command in the isolated task container. Every call starts at /testbed. Timeout is 90 seconds. Network is disabled. No persistent shell or background-session API is provided.'
            if method=='summary_subgoals':tools.append(history_schema())
            payload={'model':model,'temperature':0,'thinking':{'type':'disabled'},'max_tokens':2048,'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':json.dumps({'original_task':bundle['original_task'],'checkpoint':'Common frozen repository handoff checkpoint.','handoff':summary},ensure_ascii=False)}],'tools':tools,'tool_choice':'auto'}
            (out/(record['case']+'__'+method+'.json')).write_text(json.dumps(payload,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    print('Exported 12 offline request payloads; none sent.')

if __name__=='__main__':build()
