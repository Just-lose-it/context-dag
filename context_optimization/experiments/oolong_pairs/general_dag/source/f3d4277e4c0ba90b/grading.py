from pathlib import Path
import ast,json,re
from sandbox import read
from evaluate import extract,norm,score as original_score
def score(case,answer,artifact,box,image,out):
 private=read(Path(case['public_dir']).parent/'evaluator_only.json')
 obj,strict=extract(answer);pred=obj.get('answer') if obj else answer
 if private['metric']=='choice':
  value=str(pred or '').strip();m=re.fullmatch(r'[A-D]',value,re.I)
  if not m:
   found=re.findall(r'(?:answer|option|choice)\s*[:=]?\s*[\"\x27]?([A-D])\b',value,re.I);m=re.fullmatch(r'[A-D]',found[-1],re.I) if found and len(set(x.upper() for x in found))==1 else None
  choice=m.group(0).upper() if m else None
  return dict(metric='choice',prediction=choice,expected=private['answer'],strict_json_valid=strict,success=choice==private['answer'])
 if private['metric']=='pair_set':
  gold={tuple(ast.literal_eval(x)) if isinstance(x,str) else tuple(x) for x in private['answer']}
  error=None
  try:
   values=json.loads(artifact or 'null');assert isinstance(values,list)
   pairs=[]
   for value in values:
    if isinstance(value,str):value=ast.literal_eval(value)
    assert isinstance(value,(list,tuple)) and len(value)==2 and all(type(i)==int for i in value)
    assert value[0]<value[1];pairs.append(tuple(value))
   got=set(pairs);duplicates=len(pairs)-len(got)
  except Exception as e:got=set();duplicates=0;error=type(e).__name__+': '+str(e)
  correct=len(got&gold);precision=correct/len(got) if got else 0;recall=correct/len(gold) if gold else 1
  return dict(metric='exact_pair_set_and_f1',success=got==gold and duplicates==0 and error is None,expected_pairs=len(gold),predicted_pairs=len(got),duplicates=duplicates,precision=precision,recall=recall,f1=2*precision*recall/(precision+recall) if precision+recall else 0,parse_error=error,official_scorer=False)
 return original_score(case,answer,artifact,box,image,out)
