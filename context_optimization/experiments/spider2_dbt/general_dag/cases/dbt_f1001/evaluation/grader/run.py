from pathlib import Path,PureWindowsPath
from typing import List,Union
import ast,json,duckdb,pandas as pd,math,re,sys
raw=Path('/grader/eval_utils.py').read_text();tree=ast.parse(raw)
allowed={'compare_pandas_table','duckdb_match'}
for node in tree.body:
 if isinstance(node,ast.FunctionDef) and node.name in allowed:exec(compile(ast.Module(body=[node],type_ignores=[]),'native_eval_utils.py','exec'))
meta=json.loads(Path('/grader/metadata.json').read_text());p=meta['evaluation']['parameters'].copy();filename=PureWindowsPath(meta['gold']).name;p['gold']='/gold/'+filename
score=duckdb_match('/candidate/'+filename,**p)
print(json.dumps(dict(success=bool(score),metric='official_duckdb_match',score=score,project_artifact_checked=True)))
