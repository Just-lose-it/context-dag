from pathlib import Path
import json,csv,re,hashlib
from sandbox import read,write,command
ROOT=Path(__file__).resolve().parent;DATA=Path('D:/datasets/scope_handoff_20261210')
def dbt_score(case,candidate,out):
 private=read(Path(case['public_dir']).parent/'evaluator_only.json');grader=out/'grader';grader.mkdir(parents=True,exist_ok=True)
 write(grader/'metadata.json',private)
 import shutil
 shutil.copyfile(DATA/'sources/spider_dbt_eval_utils.py',grader/'eval_utils.py');shutil.copyfile(ROOT/'tools/dbt_grade.py',grader/'run.py')
 p=command(['run','--rm','--network','none','--read-only','--user','65534:65534','--cap-drop','ALL','--security-opt','no-new-privileges','--pids-limit','128','--memory','1g','--cpus','2','--tmpfs','/tmp:rw,size=67108864','--mount',f'type=bind,source={Path(private["gold"]).parent},target=/gold,readonly','--mount',f'type=bind,source={candidate},target=/candidate,readonly','--mount',f'type=bind,source={grader},target=/grader,readonly','--entrypoint','python','context-scope-dbt:20261210','/grader/run.py'],check=False,timeout=120)
 (out/'native_grader_console.txt').write_text(p.stdout+p.stderr,encoding='utf8')
 if p.returncode:return dict(success=False,metric='official_duckdb_match',scoring_error=p.stderr[-2000:])
 return json.loads(p.stdout)
def normalized(s):return re.sub(r'[^a-z0-9]','',str(s).lower())
def parse_table(text):
 lines=[s.strip() for s in (text or '').splitlines() if s.strip().startswith('|') and s.strip().endswith('|')]
 rows=[[x.strip() for x in s.strip('|').split('|')] for s in lines]
 if len(rows)<2:return [],[]
 header=rows[0];rows=[r for r in rows[1:] if not all(re.fullmatch(r'[:\-\s]+',x or '-') for x in r)]
 return header,[dict(zip(map(normalized,header),r)) for r in rows if len(r)==len(header)]
def score(case,answer,artifact,box,image,out):
 private=read(Path(case['public_dir']).parent/'evaluator_only.json')
 if case['dataset']=='Spider2-DBT':return dbt_score(case,Path(artifact['path']).parent,out/'evaluation')
 if case['dataset']=='AppWorld':
  write(out/'native_evaluation.json',artifact)
  return dict(metric='official_appworld_state_tests',success=bool(artifact.get('success')),num_tests=artifact.get('num_tests'),passed=len(artifact.get('passes',[])),failed=len(artifact.get('failures',[])),official_evaluation=artifact)
 with open(private['gold_csv'],encoding='utf-8-sig',newline='') as f:gold=[{normalized(k):v for k,v in r.items()} for r in csv.DictReader(f)]
 header,pred=parse_table(answer);keys=[normalized(x) for x in private['native_evaluation']['unique_columns']]
 index={tuple(normalized(r.get(k,'')) for k in keys):r for r in pred};matched=cells=correct=0;details=[]
 for g in gold:
  p=index.get(tuple(normalized(g.get(k,'')) for k in keys));matched+=p is not None
  for col,value in g.items():
   cells+=1;ok=p is not None and normalized(p.get(col,''))==normalized(value)
   if p and col=='networthinusdbillions':
    try:ok=abs(float(re.sub(r'[^0-9.]','',p.get(col,'')))-float(value))<=.05
    except ValueError:ok=False
   correct+=ok
   if not ok:details.append(dict(entity=[g.get(k) for k in keys],column=col,expected=value,predicted=p.get(col) if p else None))
 result=dict(metric='local_conservative_table_match',success=matched==len(gold) and len(index)==len(gold) and correct==cells,expected_rows=len(gold),predicted_rows=len(pred),matched_keys=matched,key_recall=matched/len(gold),correct_cells=correct,reference_cells=cells,cell_accuracy=correct/cells if cells else 0,official_scorer=False,native_llm_judge_not_run=True,limitations='Exact normalized entity/text matching is conservative; official evaluator uses LLM judgments for semantic columns. The official reference omits any task-requested columns absent from gold CSV; those cannot be validated here.',mismatches=details)
 return result
