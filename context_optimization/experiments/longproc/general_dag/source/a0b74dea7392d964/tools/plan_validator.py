"""Small STRIPS interpreter for the selected original PlanBench domains.

This checks action feasibility and goal satisfaction, not optimality or official VAL scores.
"""
import itertools
import json
from pathlib import Path
import re
import sys


def sexpr(text):
    tokens=re.findall(r'\(|\)|[^\s()]+',re.sub(r';[^\n]*','',text).lower())
    stack=[];root=None
    for token in tokens:
        if token=='(':
            node=[]
            if stack:stack[-1].append(node)
            stack.append(node)
        elif token==')':
            if not stack:raise ValueError('Unbalanced PDDL')
            root=stack.pop()
        else:
            if not stack:raise ValueError('Unexpected PDDL token')
            stack[-1].append(token)
    if stack:raise ValueError('Unbalanced PDDL')
    return root


def literals(node):
    if not node:return [],[]
    if node[0]=='and':
        positive=[];negative=[]
        for child in node[1:]:
            p,n=literals(child);positive+=p;negative+=n
        return positive,negative
    if node[0]=='not':return [],[node[1]]
    if any(isinstance(x,list) for x in node):raise ValueError('Only STRIPS literals supported')
    return [node],[]


def compile_problem(domain_text,problem_text):
    domain=sexpr(domain_text);problem=sexpr(problem_text);actions={}
    for item in domain[1:]:
        if isinstance(item,list) and item and item[0]==':action':
            fields=dict(zip(item[2::2],item[3::2]));params=fields[':parameters']
            if any(not p.startswith('?') for p in params):raise ValueError('Selected domains must use untyped parameters')
            pre,pre_not=literals(fields[':precondition']);add,delete=literals(fields[':effect'])
            actions[item[1]]=dict(parameters=params,pre=pre,pre_not=pre_not,add=add,delete=delete)
    sections={x[0]:x[1:] for x in problem[1:] if isinstance(x,list) and x and x[0].startswith(':')}
    goals,goals_not=literals(sections[':goal'][0])
    return dict(objects=sections[':objects'],initial=sections[':init'],goal=goals,goal_not=goals_not,actions=actions)


def atom(item,sub):return tuple(sub.get(x,x) for x in item)


def step(problem,state,entry):
    if isinstance(entry,str):parts=entry.lower().replace('(',' ').replace(')',' ').split()
    elif isinstance(entry,dict):parts=[entry['name'].lower(),*[str(a).lower() for a in entry['args']]]
    else:parts=[str(x).lower() for x in entry]
    if not parts or parts[0] not in problem['actions']:raise ValueError('Unknown action')
    spec=problem['actions'][parts[0]]
    if len(parts)-1!=len(spec['parameters']):raise ValueError('Wrong action arity')
    if any(x not in problem['objects'] for x in parts[1:]):raise ValueError('Unknown object')
    sub=dict(zip(spec['parameters'],parts[1:]));required={atom(x,sub) for x in spec['pre']};forbidden={atom(x,sub) for x in spec['pre_not']}
    if not required.issubset(state):raise ValueError('Missing preconditions: '+str(sorted(required-state)))
    if forbidden&state:raise ValueError('Negative precondition violated')
    return (state-{atom(x,sub) for x in spec['delete']})|{atom(x,sub) for x in spec['add']}


def validate(problem,plan):
    if isinstance(plan,dict):plan=plan.get('plan',plan.get('actions'))
    if not isinstance(plan,list):return {'valid':False,'error':'Plan must be an array'}
    state={tuple(x) for x in problem['initial']}
    for i,entry in enumerate(plan):
        try:state=step(problem,state,entry)
        except (ValueError,KeyError,TypeError) as exc:return dict(valid=False,first_invalid_step=i,error=str(exc),completed_steps=i)
    missing={tuple(x) for x in problem['goal']}-state;forbidden={tuple(x) for x in problem['goal_not']}&state
    return dict(valid=not missing and not forbidden,steps=len(plan),missing_goals=sorted(missing),forbidden_goals=sorted(forbidden))


def reference_blocks(problem):
    # Breadth first only for the selected four-block diagnostic; never mounted as a solver.
    from collections import deque
    start=frozenset(tuple(x) for x in problem['initial']);queue=deque([(start,[]) ]);seen={start}
    grounded=[]
    for name,spec in problem['actions'].items():
        for args in itertools.product(problem['objects'],repeat=len(spec['parameters'])):grounded.append([name,*args])
    while queue:
        state,plan=queue.popleft()
        if {tuple(x) for x in problem['goal']}.issubset(state):return plan
        for action in grounded:
            try:new=frozenset(step(problem,state,action))
            except ValueError:continue
            if new not in seen:seen.add(new);queue.append((new,plan+[action]))
    raise ValueError('No reference plan')


def reference_logistics(problem):
    state={tuple(x) for x in problem['initial']};plan=[]
    def position(obj):return next(x[2] for x in state if x[:2]==('at',obj))
    def city(loc):return next(x[2] for x in state if x[:2]==('in-city',loc))
    def airport(c):return next(x[1] for x in state if x[0]=='airport' and city(x[1])==c)
    def truck(c):return next(x[1] for x in state if x[0]=='truck' and city(position(x[1]))==c)
    def use(*action):
        nonlocal state
        state=step(problem,state,list(action));plan.append(list(action))
    def carry(pkg,dest):
        source=position(pkg)
        if source==dest:return
        t=truck(city(source));where=position(t)
        if where!=source:use('drive-truck',t,where,source,city(source))
        use('load-truck',pkg,t,source);use('drive-truck',t,source,dest,city(source));use('unload-truck',pkg,t,dest)
    plane=next(x[1] for x in state if x[0]=='airplane')
    for _,pkg,dest in problem['goal']:
        source=position(pkg)
        if source==dest:continue
        if city(source)==city(dest):carry(pkg,dest);continue
        origin_airport=airport(city(source));target_airport=airport(city(dest))
        carry(pkg,origin_airport)
        if position(plane)!=origin_airport:use('fly-airplane',plane,position(plane),origin_airport)
        use('load-airplane',pkg,plane,origin_airport);use('fly-airplane',plane,origin_airport,target_airport);use('unload-airplane',pkg,plane,target_airport)
        carry(pkg,dest)
    assert validate(problem,plan)['valid']
    return plan


if __name__=='__main__':
    directory=Path(__file__).resolve().parent
    problem=json.loads((directory/'problem.json').read_text())
    print(json.dumps(validate(problem,json.loads(Path(sys.argv[1]).read_text())),indent=2))
