"""Local-only catalog and exact prompt snapshots. Does not launch experiments."""
import hashlib
import json
from pathlib import Path
ROOT=Path(__file__).resolve().parent
VERSIONS=ROOT/'versions'

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,value):p.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def family(name):
    if name.startswith('subgoal-handoff-v3-'):return 'v3_subgoal_handoff'
    if name.startswith('moto-original-v1-'):return 'v1_five_arm_repetition'
    if name.startswith('moto-subgoal-handoff-v3-'):return 'v3_subgoal_handoff'
    if name=='pydantic-8511-five-arm-v1' or name.startswith('priority-five-v1-'):return 'v1_five_arm'
    if name.startswith('mypy-history-') or name.startswith('moto-history-'):return 'v2_retrieval_guidance'
    if name=='mypy-timeout-diagnosis-v1':return 'evaluator_only_diagnosis'
    return 'legacy_preflight_or_pilot'

def build():
    snapshots=VERSIONS/'request_snapshots';snapshots.mkdir(parents=True,exist_ok=True)
    records=[]
    for folder in sorted((ROOT/'runs').iterdir()):
        if not folder.is_dir() or folder.name=='resume_adapter_versions':continue
        record={'id':folder.name,'family':family(folder.name),'path':str(folder.relative_to(ROOT)),'arms':[],'files':{}}
        for name in ('experiment.lock.json','probe_manifest.json','probe_result.json','repeat_comparison.json','repeat_existing_log_analysis.json','execution_finished.json','pause_state.json'):
            path=folder/name
            if path.exists():record['files'][name]={'path':str(path.relative_to(ROOT)),'sha256':sha(path)}
        for arm in sorted(folder.iterdir()):
            if not arm.is_dir():continue
            calls=sorted(arm.glob('call_[0-9][0-9][0-9].json'))
            if not calls:continue
            requests=[read(p) for p in calls];usage=[r['response']['usage'] for r in requests]
            item={'method':arm.name,'recorded_responses':len(calls),'recorded_tokens':sum(u['total_tokens'] for u in usage),'initial_request_path':str(calls[0].relative_to(ROOT)),'initial_request_file_sha256':sha(calls[0])}
            request=requests[0]['request'];snapshot={'system_messages':[m for m in request['messages'] if m['role']=='system'],'tools':request.get('tools',[]),'model':request.get('model'),'temperature':request.get('temperature'),'thinking':request.get('thinking'),'max_tokens':request.get('max_tokens')}
            data=(json.dumps(snapshot,ensure_ascii=False,indent=2)+'\n').encode('utf-8');h=hashlib.sha256(data).hexdigest();path=snapshots/(h+'.json');path.write_bytes(data);item['prompt_and_tools_snapshot']=str(path.relative_to(ROOT))
            stop=arm/'user_stop_state.json';metrics=arm/'metrics.json'
            if stop.exists():
                item.update(status='stopped_by_user_no_final_evaluation',stop_state_path=str(stop.relative_to(ROOT)))
                if (arm/'transport_interruption/metrics.json').exists():item['historical_partial_score']='Pre-resume patch scored at response 12; not a final evaluation of the stopped continuation.'
            elif metrics.exists():
                result=read(metrics);item.update(status=result['stop_status'],metrics_path=str(metrics.relative_to(ROOT)),history_calls=result['history_calls'],score=result['score'])
            else:item['status']='unscored_saved_calls'
            record['arms'].append(item)
        records.append(record)
    index={'as_of':'2026-12-03','no_api_calls':True,'current_prepared_version':'v3_subgoal_handoff','v3_execution_status':'not_run','recorded_tokens_are_not_full_billing':True,'runs':records}
    dump(VERSIONS/'run_catalog.json',index)
    # Preserve the original executable contracts as independently inspectable
    # snapshots. Existing run files are never moved or overwritten.
    original=VERSIONS/'v1_five_arm';original.mkdir(exist_ok=True)
    for name in ('runtime.py','summary_prompt.txt'):
        (original/name).write_bytes((ROOT/name).read_bytes())
    v2=VERSIONS/'v2_retrieval_guidance';v2.mkdir(exist_ok=True)
    source=ROOT/'runs/moto-history-nodes-prompt-v2-probe-v1'
    (v2/'system_prompt.txt').write_bytes((source/'system_prompt_v2.txt').read_bytes())
    request=read(source/'summary_nodes/call_001.json')['request']
    dump(v2/'node_history_tool.json',next(t for t in request['tools'] if t['function']['name']=='read_history'))
    source=ROOT/'runs/mypy-history-prompt-v2-probe-v1'
    request=read(source/'summary_verbose/call_001.json')['request']
    dump(v2/'full_history_tool.json',next(t for t in request['tools'] if t['function']['name']=='read_history'))
    print('Cataloged',len(records),'historical run directories. Prompt/tool snapshots saved; source logs unchanged.')

if __name__=='__main__':build()
