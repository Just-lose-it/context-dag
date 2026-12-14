"""Independent graders only; never mounted in the agent container."""
from pathlib import Path
from collections import Counter
import csv,io,json,re,sys,math
from evaluate import extract
from sandbox import read
DATA=Path('D:/datasets/context_tasks_20261210');sys.path.insert(0,str(DATA/'official_grader'))
from longproc.longproc_data import eval_tom_tracking,eval_html_to_tsv
from longproc.html_to_tsv_evaluator import _normalize_answer

def states(text):
    result={}
    for line in text.splitlines():
        m=re.match(r'\s*-\s*Step\s+(\d+)\s*:.*?\{(.*)\}',line,re.I)
        if m:
            result[int(m[1])]={k.strip().lower():v.strip().lower() for item in m[2].split(';') if ':' in item for k,v in [item.split(':',1)]}
    return result

def table_rows(text):
    m=re.search(r'```tsv([\s\S]*?)```',text)
    if m:text=m[1]
    return [tuple(_normalize_answer(x) for x in row) for row in csv.reader(io.StringIO(text.strip()),delimiter='\t') if row]

def grade_value(case,answer,artifact,private):
    obj,strict=extract(answer);pred=obj.get('answer') if isinstance(obj,dict) and 'answer' in obj else answer
    base=dict(metric=private['metric'],prediction=pred,strict_json_valid=strict)
    if case['dataset']=='LongBench-v2':
        text=str(pred or '').strip();m=re.fullmatch(r'(?:option\s*)?([ABCD])[.)]?',text,re.I)
        choice=m[1].upper() if m else None
        return base|dict(success=choice==private['answer'],choice=choice,expected=private['answer'])
    if case['dataset']=='LongProc':
        text=artifact or '';ex=dict(reference_output=private['reference_output'],item=private['metadata'])
        func=eval_tom_tracking if case['subtype'].startswith('tom_') else eval_html_to_tsv
        metrics,details=func(text,ex);supplement={}
        if case['subtype'].startswith('tom_'):
            got=states(text);want=states(private['reference_output']);cells=sum(len(v) for v in want.values());correct=sum(got.get(step,{}).get(k)==v for step,row in want.items() for k,v in row.items())
            supplement=dict(state_steps_parsed=len(got),expected_steps=len(want),correct_state_cells=correct,expected_state_cells=cells,state_cell_accuracy=correct/cells if cells else 0,all_states_match=got==want)
            success=metrics['accuracy']==1
        else:
            got=table_rows(text);want=table_rows(private['reference_output']);a=Counter(got[1:]);b=Counter(want[1:]);common=sum((a&b).values())
            supplement=dict(predicted_rows=len(got)-1,expected_rows=len(want)-1,multiset_correct_rows=common,multiset_recall=common/sum(b.values()) if b else 0,header_matches=bool(got and want and got[0]==want[0]),duplicate_aware_exact=a==b and bool(got and want and got[0]==want[0]))
            success=bool(metrics['f1']==1)
        return base|dict(success=success,official_metrics=metrics,official_details=details,artifact_present=artifact is not None,diagnostic=supplement)
    gold=private['answer'];text=str(pred or '').strip()
    if case['subtype']=='counterfactual':
        try:value=float(text.replace('€','').replace(',','').strip());expected=float(gold);ok=math.isfinite(value) and abs(value-expected)<=0.00000051
        except (ValueError,TypeError):value=None;ok=False
        return base|dict(success=ok,expected=gold,numeric=value,absolute_tolerance=0.00000051,scoring_note='Signed numeric comparison at requested six decimals; does not discard a minus sign.')
    m=re.fullmatch(r'\s*([A-Za-z])\s*:\s*([+-]?\d+(?:\.\d+)?)\s*',text);g=re.fullmatch(r'([A-Za-z]):([+-]?\d+(?:\.\d+)?)',gold)
    ok=bool(m and m[1].upper()==g[1].upper() and abs(float(m[2])-float(g[2]))<=0.00500001)
    return base|dict(success=ok,expected=gold,scoring_note='Requires both ACI label and two-decimal cost. Local deterministic guard, not an online leaderboard submission.')

def score(case,answer,artifact,box,image,out):
    return grade_value(case,answer,artifact,read(Path(case['public_dir']).parent/'evaluator_only.json'))
