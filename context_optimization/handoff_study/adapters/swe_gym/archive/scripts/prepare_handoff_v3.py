"""Prepare six prefix-only subgoal summaries locally. Standard library only.

Facts are reused from preexisting prefix-grounded summaries. No evaluator,
continuation trajectory, external repair knowledge, key, or model call is used.
"""
import hashlib
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study.handoff_v3 import SYSTEM,validate,history_schema

GROUPS={
 '06':[
  ('Inspect the residual computation','completed','Relevant residual computation was inspected; no repair is established.',['H009']),
  ('Create and execute the shape reproduction','completed','The existing script reproduces an unexpected residual shape.',['H010','H011'])],
 '07':[
  ('Inspect the SSIM loss implementation','completed','The loss implementation was inspected; this is not a repair.',['H003']),
  ('Reproduce the missing gradient','completed','The recorded execution printed loss.requires_grad: False.',['H004','H005']),
  ('Inspect the metric implementation','partial','The returned metric source view was clipped; investigation remains incomplete.',['H006'])],
 '10':[
  ('Locate the dataclass compatibility code','completed','The compatibility wrapper was inspected; its shown conversion handles kw_only, not repr=False.',['H004']),
  ('Create and execute the repr reproduction','completed','The example still prints the field that should be omitted.',['H005','H006']),
  ('Inspect field metadata and internal dataclass setup','partial','Field metadata and internal setup were inspected, but some field source was clipped and the correct repair is unverified.',['H007','H008'])],
 '11':[
  ('Create and execute the type-checker reproduction','completed','Ordinary Python execution did not trigger the reported failure; the recorded mypy invocation crashed with AssertionError.',['H003','H004','H005']),
  ('Inspect the failing constraint path and related subtype checks','partial','Three source views were collected. Which member and which lookup result is None remains unverified at handoff.',['H006'])],
 '15':[
  ('Locate the index scan candidate selection path','completed','scan obtains candidate items through has_idx_items; this path has been located, not repaired.',['H008','H009','H010']),
  ('Inspect how index candidate items are returned','partial','Both branches yield original items after index-key membership checks; no source repair or successful verification is recorded.',['H011','H012'])],
 '20':[
  ('Inspect lower-level stdout and stderr support','completed','conan_run already accepts streams and writes captured stderr to the supplied stream.',['H008','H009','H010']),
  ('Trace the upper-level run API and apply its signature edit','partial','stderr=None was added to ConanFile.run, but the displayed conan_run call still does not forward stderr; the partial change is untested.',['H021','H022','H023','H024'])]
}

def read(p):return json.loads(p.read_text(encoding='utf-8'))
def sha(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def dump(p,x):p.write_text(json.dumps(x,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def build():
    dest=ROOT/'versions/v3_subgoal_handoff'
    if (dest/'release.lock.json').exists():raise RuntimeError('Frozen v3 exists; use a new version for changes')
    dest.mkdir(parents=True,exist_ok=True);(dest/'summaries').mkdir(exist_ok=True)
    records=[]
    for number,groups in GROUPS.items():
        prep=next((ROOT/'prepared').glob(number+'_*'));bundle=read(prep/'bundle.json');case=prep.name
        source=(ROOT/'runs/pydantic-8511-five-arm-v1/summary/frozen.json' if number=='10' else ROOT/'runs'/('priority-five-v1-'+case)/'summary/frozen.json')
        old=read(source);nodes=bundle['history_nodes'];known={n['id']:n for n in nodes}
        # Include all remaining archived nodes in a discovery subgoal; original
        # complete tool batches are never split or rewritten.
        used={nid for _,_,_,ids in groups for nid in ids}
        remaining=[n['id'] for n in nodes if n['id'] not in used]
        staged=[]
        if remaining:
            first=known[remaining[0]]
            staged.append({'id':'S00','goal':'Discover repository paths and inspect preliminary context','status':'completed','outcome':'Preliminary navigation is archived; task-specific findings are recorded in the following subgoals.','evidence_node_ids':remaining,'findings':[{'text':'Preliminary repository navigation or inspection occurred.','epistemic_status':'observed','message_indices':[first['end_exclusive']-1]}]})
        for i,(goal,status,outcome,ids) in enumerate(groups,1):
            facts=[]
            for fact in old['verified_findings']:
                if fact['node_ids'] and set(fact['node_ids']).issubset(ids):
                    facts.append({k:fact[k] for k in ('text','epistemic_status','message_indices')})
            if not facts:
                raise ValueError('No existing prefix facts for '+case+' '+goal)
            staged.append({'id':f'S{i:02}','goal':goal,'status':status,'outcome':outcome,'evidence_node_ids':ids,'findings':facts})
        summary={'schema_version':'handoff_subgoals_v3.0','case':case,'instance_id':bundle['instance_id'],'cut':bundle['cut'],'subgoals':staged,'current_subgoal_ids':[staged[-1]['id']],'handoff_state':{'product_repair_status':'partial_unverified' if number=='20' else 'not_applied','task_completion':'not_established','note':'Completed means the stated investigation milestone was observed, not that the software defect was fixed. No continuation result is included.'},'open_questions':old['next_questions'],'uncertainties':old['uncertainties'],'provenance':{'kind':'local_prefix_grounded_reorganization','source_summary_sha256':sha(source),'bundle_sha256':sha(prep/'bundle.json'),'api_calls':0,'grouping':'Retrospective grouping for handoff, not original worker-generated online subgoals.','review_basis':'Existing prefix-grounded facts, cited messages and atomic archived nodes only.'}}
        validate(bundle,summary)
        assert {n for s in staged for n in s['evidence_node_ids']}==set(known)
        path=dest/'summaries'/(case+'.json');dump(path,summary)
        records.append({'case':case,'cut':bundle['cut'],'summary':str(path.relative_to(dest)),'summary_sha256':sha(path),'source_summary':str(source.relative_to(ROOT)),'source_summary_sha256':sha(source),'bundle_sha256':sha(prep/'bundle.json'),'subgoals':len(staged)})
    (dest/'system_prompt.txt').write_text(SYSTEM+'\n',encoding='utf-8')
    dump(dest/'history_tool.json',history_schema())
    dump(dest/'release.lock.json',{'version':'v3.0','status':'prepared_offline_not_executed','prepared_date':'2026-12-03','new_summary_api_calls':0,'downstream_compression':False,'retrieval_residency':'Retrieved details remain in the downstream conversation; no automatic eviction.','budget_policy':'Proposed original 24 model/30 environment/6 historical limits; not yet executed. No extra planning request required.','sources':[{'title':'HiAgent ACL 2025, Sections 3.2-3.4 and Appendix C','url':'https://aclanthology.org/2025.acl-long.1575.pdf'}],'implementation':{'path':'../../handoff_v3.py','sha256':sha(ROOT/'handoff_v3.py')},'preparer':{'path':'../../prepare_handoff_v3.py','sha256':sha(Path(__file__))},'system_prompt_sha256':sha(dest/'system_prompt.txt'),'history_tool_sha256':sha(dest/'history_tool.json'),'records':records})
    print('Prepared and frozen six local summaries. No API access; no experiment launched.')

if __name__=='__main__':build()
