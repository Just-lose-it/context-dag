"""Post-run scoring; evaluator inputs never enter agent environments."""
import ast
from collections import Counter
import json
import re
import string
from pathlib import Path
from sandbox import read, evaluate_code
from tools.plan_validator import validate

def extract(text):
    text=text or ''
    try:return json.loads(text),True
    except ValueError:pass
    objects=[];decoder=json.JSONDecoder()
    for match in re.finditer(r'\{',text):
        try:
            obj,_=decoder.raw_decode(text[match.start():])
            if isinstance(obj,dict) and 'answer' in obj:objects.append(obj)
        except ValueError:pass
    distinct={json.dumps(x,sort_keys=True):x for x in objects}
    return (next(iter(distinct.values())) if len(distinct)==1 else None),False

def norm(value):
    return ' '.join(re.sub(r'\b(a|an|the)\b',' ',str(value).lower().translate(str.maketrans('','',string.punctuation))).split())

def exact_number(text):
    import sympy as s
    text=str(text).strip().strip('$').replace('\\dfrac','\\frac').replace('\\tfrac','\\frac').replace('\\left','').replace('\\right','')
    for _ in range(8):
        changed=re.sub(r'\\frac\{([^{}]+)\}\{([^{}]+)\}',r'((\1)/(\2))',text)
        changed=re.sub(r'\\sqrt\{([^{}]+)\}',r'sqrt(\1)',changed)
        if changed==text:break
        text=changed
    text=text.replace('^','**').replace('\\cdot','*').replace('{','(').replace('}',')')
    def visit(n):
        if isinstance(n,ast.Constant) and type(n.value) in (int,float):return s.Rational(str(n.value))
        if isinstance(n,ast.UnaryOp) and isinstance(n.op,(ast.UAdd,ast.USub)):return visit(n.operand)*(1 if isinstance(n.op,ast.UAdd) else -1)
        if isinstance(n,ast.BinOp):
            a,b=visit(n.left),visit(n.right)
            if isinstance(n.op,ast.Add):return a+b
            if isinstance(n.op,ast.Sub):return a-b
            if isinstance(n.op,ast.Mult):return a*b
            if isinstance(n.op,ast.Div):return a/b
            if isinstance(n.op,ast.Pow) and b.is_Integer and abs(b)<1000:return a**b
        if isinstance(n,ast.Call) and isinstance(n.func,ast.Name) and n.func.id=='sqrt' and len(n.args)==1 and not n.keywords:return s.sqrt(visit(n.args[0]))
        raise ValueError('Unsupported mathematical answer')
    return visit(ast.parse(text,mode='eval').body)

def score(case,answer,artifact,box,image,out):
    private=read(Path(case['public_dir']).parent/'evaluator_only.json')
    obj,strict=extract(answer);pred=obj.get('answer') if obj else answer
    base=dict(strict_json_valid=strict,parsed=obj,prediction=pred,metric=private['metric'])
    if case['kind']=='code':return base|evaluate_code(artifact or '',private['tests'],image,out/'evaluation')
    if case['kind']=='plan':
        try: result=validate(private['problem'],json.loads(artifact or 'null'))
        except Exception as e:result=dict(valid=False,error=str(e))
        return base|dict(success=result['valid'],validation=result,official_VAL=False)
    if case['kind']=='swe':
        result=box.score(artifact)
        return base|dict(success=result.get('task_completed',False),official_tests=result)
    if case['dataset']=='MATH500':
        try:success=bool(exact_number(pred)==exact_number(private['answer']));unsupported=False
        except Exception:success=False;unsupported=True
        return base|dict(success=success,unsupported_answer_format=unsupported)
    candidates=[private['answer'],*private.get('aliases',[])]
    if case['dataset']=='OOLONG':
        if isinstance(private['answer'],str) and private['answer'].startswith('['):
            candidates=ast.literal_eval(private['answer'])
        candidates=[str(x).strip("'\"") for c in candidates for x in (c if isinstance(c,list) else [c])]
        def clean(x):return norm(re.sub(r'^(answer|label)\s*:\s*','',str(x),flags=re.I))
        success=any(clean(pred)==clean(x) for x in candidates)
    else:success=any(norm(pred)==norm(x) for x in candidates)
    f1=0.0
    for x in candidates:
        a,b=norm(pred).split(),norm(x).split();overlap=sum((Counter(a)&Counter(b)).values())
        f1=max(f1,2*overlap/(len(a)+len(b)) if a or b else 1.0)
    return base|dict(success=success,answer_f1=f1)
