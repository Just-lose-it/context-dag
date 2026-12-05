"""Inspect public SWE-Gym records; keep the candidate pool only in TEMP."""
import collections
import json
import os
from pathlib import Path
import re
import requests
import sys
from concurrent.futures import ThreadPoolExecutor

sys.stdout.reconfigure(encoding='utf-8')

API = 'https://datasets-server.huggingface.co'
DATASET = 'SWE-Gym/OpenHands-Sampled-Trajectories'
TEMP = Path(__file__).resolve().parent / '_selection_tmp' / 'candidates.json'
TEMP.parent.mkdir(exist_ok=True)

def get(path, **params):
    r = requests.get(API + path, params=params, timeout=90)
    r.raise_for_status()
    return r.json()

def describe(item):
    row = item['row']
    messages = row['messages']
    problem = next((m['content'] for m in messages if m['role']=='user'), '')
    match = re.search(r'<pr_description>\s*(.*?)\s*</pr_description>', problem, re.S)
    issue = match.group(1) if match else problem
    calls = [(i,c) for i,m in enumerate(messages) for c in (m.get('tool_calls') or [])]
    edits=[]
    for i,c in calls:
        try:
            args=json.loads(c['function']['arguments'])
        except (ValueError, TypeError):
            continue
        if c['function']['name']=='str_replace_editor' and args.get('command') in ['str_replace','insert','create']:
            edits.append({'message':i,'command':args.get('command'),'path':args.get('path')})
    return {'row_idx':item['row_idx'],'id':row['instance_id'],'run':row['run_id'],
            'resolved':row['resolved'],'messages':len(messages),'calls':len(calls),
            'chars':sum(len(m.get('content') or '') for m in messages),
            'title':issue.splitlines()[0] if issue else '', 'issue_excerpt':issue[:950],
            'edits':edits,'truncated':item.get('truncated_cells',[])}

if __name__ == '__main__':
    items=json.loads(TEMP.read_text(encoding='utf-8')) if TEMP.exists() else []
    def fetch(offset):
        result=get('/filter',dataset=DATASET,config='default',split='train.raw',where='"resolved"=true',offset=offset,length=100)
        print('FETCHED',offset,len(result['rows']),flush=True)
        return result['rows']
    with ThreadPoolExecutor(max_workers=4) as pool:
        for batch in pool.map(fetch,[300,400] if items else [0,300,400]):
            items.extend(batch)
    items=list({x['row_idx']:x for x in items}.values())
    TEMP.write_text(json.dumps(items,ensure_ascii=False),encoding='utf-8')
    print('CANDIDATES',len(items),flush=True)
    (TEMP.parent/'index.json').write_text(json.dumps([describe(x) for x in items],ensure_ascii=False,indent=2),encoding='utf-8')
    print('REPOS',dict(collections.Counter(x['row']['instance_id'].rsplit('-',1)[0] for x in items)),flush=True)
    for item in items:
        d=describe(item)
        print(json.dumps({k:d[k] for k in ['row_idx','id','messages','calls','title','truncated']},ensure_ascii=False),flush=True)
