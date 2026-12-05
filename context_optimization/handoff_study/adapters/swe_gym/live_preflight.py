"""Live model/communication preflight; never pretends to run repository commands."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
from context_optimization.handoff_study.common.experiments import snapshot_code
import argparse
from context_optimization.handoff_study.common.client import Client, NoRedirect, write
import hashlib
import json
import os
from pathlib import Path
import sys
import time
import urllib.request
import urllib.error
from copy import deepcopy


ROOT=Path(__file__).resolve().parent
REPO_ROOT=ROOT.parents[3]
sys.path.insert(0,str(REPO_ROOT))
from context_optimization.handoff_study.adapters.swe_gym.runtime import History, initial_messages, history_schema
from context_optimization.handoff_study.adapters.swe_gym.requests import build_requests



def summary_payload(request,base):
    return {**base,'messages':request['messages'],'max_tokens':request['max_output_tokens'],'response_format':{'type':'json_object'}}


def main():
    parser=argparse.ArgumentParser();parser.add_argument('--out',required=True);parser.add_argument('--key-stdin',action='store_true');parser.add_argument('--summary-file',type=Path);args=parser.parse_args()
    out=EXPERIMENTS_ROOT / 'swe_gym'/args.out;out.mkdir(parents=True,exist_ok=False)
    snapshot_code(out, 'swe_gym')
    key=os.getenv('PARATERA_API_KEY')
    if args.key_stdin:
        print('Awaiting API credential on stdin (not recorded).',flush=True);key=sys.stdin.readline().strip()
    if not key:raise RuntimeError('Missing API credential')
    config=json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    case=DATASETS_ROOT / 'swe_gym/prepared'/'11_python__mypy-10308'
    b=json.loads((case/'bundle.json').read_text(encoding='utf-8'))
    c=Client(key,config['model'],out)
    req=json.loads((case/'summary_request.json').read_text(encoding='utf-8'))
    base={'model':config['model']['requested_model'],'temperature':0,'thinking':{'type':'disabled'}}
    payload=summary_payload(req,base)
    if args.summary_file:
        summary=json.loads(args.summary_file.read_text(encoding='utf-8'))
    else:
        choice=c.call(payload,'summary_attempt1')
        if choice.get('finish_reason')=='length' and payload['max_tokens']<3072:
            print('Summary token cap truncated output; retrying with 3072 tokens.',flush=True)
            payload['max_tokens']=3072;choice=c.call(payload,'summary_attempt2')
        if choice.get('finish_reason')=='length':raise RuntimeError('Summary still truncated')
        summary=json.loads(choice['message']['content'])
    required={'goal_and_constraints','verified_findings','changes_and_attempts','current_blocker','uncertainties','next_questions'}
    if not required.issubset(summary):raise ValueError('Missing summary sections')
    refs=[];bad=[]
    nodes={n['id']:n for n in b['history_nodes']}
    def visit(obj):
        if isinstance(obj,dict):
            if 'message_indices' in obj:
                indices=obj['message_indices'];ids=obj.get('node_ids',[]);refs.extend(indices)
                if any(type(i) is not int or i<0 or i>=b['cut'] for i in indices):bad.append('message outside prefix')
                if any(n not in nodes for n in ids):bad.append('unknown node')
                for n in ids:
                    if n in nodes and not any(nodes[n]['start_message']<=i<nodes[n]['end_exclusive'] for i in indices):bad.append('node-message mismatch')
            for x in obj.values():visit(x)
        elif isinstance(obj,list):
            for x in obj:visit(x)
    visit(summary)
    write(out/'summary_validation.json',{'reference_count':len(refs),'errors':bad,'semantic_review':'pending','prefix_only_input':True})
    if bad or not refs:raise ValueError('Invalid summary citations')
    write(out/'summary_candidate.json',summary)
    requests=build_requests(b,summary,config['model'])
    results=[]
    for method,p in requests.items():
        choice=c.call(p,method+'_first_action')
        message=choice['message'];calls=message.get('tool_calls') or []
        # Natural first action only. No invented environment output is returned.
        results.append({'method':method,'first_tools':[x['function']['name'] for x in calls],'environment_executed':False,'finish_reason':choice.get('finish_reason')})
    # Forced query contract probes are recorded separately from natural behavior.
    for method,args2 in [('summary_verbose',{'verbose':True}),('summary_nodes',{'node_ids':[b['history_nodes'][-1]['id']]})]:
        messages=initial_messages(b,method,summary)
        messages.append({'role':'user','content':'Interface preflight only: invoke read_history once with these exact arguments: '+json.dumps(args2)+'. Do not attempt repository execution.'})
        p={**base,'messages':messages,'tools':history_schema(method),'tool_choice':{'type':'function','function':{'name':'read_history'}},'max_tokens':512}
        choice=c.call(p,method+'_forced_probe');calls=choice['message'].get('tool_calls') or []
        if len(calls)!=1:raise ValueError('Expected one history probe')
        actual=json.loads(calls[0]['function']['arguments'])
        if actual!=args2:raise ValueError('Probe arguments mismatch')
        response=History(b['history_nodes'],method).read(actual)
        write(out/(method+'_probe_observation.json'),response)
    write(out/'result.json',{'stage':'model_and_communication_preflight_only','instance_id':b['instance_id'],'cut':b['cut'],'summary_sha256':hashlib.sha256(json.dumps(summary,sort_keys=True).encode()).hexdigest(),'methods':results,'environment_replayed':False,'official_tests_run':False,'forced_probes_not_natural_behavior':True})
    print('Preflight complete. No repository execution or task success claimed.',flush=True)

if __name__=='__main__':main()

