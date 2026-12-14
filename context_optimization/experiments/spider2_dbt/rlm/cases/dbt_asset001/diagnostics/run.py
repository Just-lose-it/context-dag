from pathlib import Path
from typing import List,Union
import ast,json,duckdb,pandas as pd,math,re
raw=Path('/grader/eval_utils.py').read_text();tree=ast.parse(raw)
for node in tree.body:
 if isinstance(node,ast.FunctionDef) and node.name=='compare_pandas_table':exec(compile(ast.Module(body=[node],type_ignores=[]),'native_eval_utils.py','exec'))
meta=json.loads(Path('/grader/metadata.json').read_text());param=meta['evaluation']['parameters'];a=duckdb.connect('/candidate/'+meta['filename'],read_only=True);b=duckdb.connect('/gold/'+meta['filename'],read_only=True);rows=[]
for tab,cols,unordered in zip(param['condition_tabs'],param['condition_cols'],param['ignore_orders']):
 g=b.execute('SELECT * FROM "'+tab+'"').fetchdf()
 try:p=a.execute('SELECT * FROM "'+tab+'"').fetchdf()
 except Exception as e:rows.append(dict(relation=tab,error=str(e)));continue
 fail=[]
 for idx in cols:
  ok=bool(compare_pandas_table(p,g,[idx],unordered))
  if not ok:
   column=g.columns[idx];diag=dict(reference_column=column,index=idx,exists_in_candidate=column in p.columns)
   if column in p.columns:
    diag.update(reference_examples=[str(x) for x in g[column].head(4)],candidate_examples=[str(x) for x in p[column].head(4)])
   fail.append(diag)
 rows.append(dict(relation=tab,candidate_rows=len(p),reference_rows=len(g),candidate_columns=list(p.columns),reference_columns=list(g.columns),official_table_match=bool(compare_pandas_table(p,g,cols,unordered)),failed_required_columns=fail))
print(json.dumps(dict(post_run_only=True,no_model_rerun=True,comparisons=rows),indent=2,default=str))
