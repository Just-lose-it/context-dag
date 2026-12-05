"""Resume interrupted arms using cached responses, preserving all original limits.

No old API request is resent. The unchanged runtime traverses saved calls and
observations first, so its original counters include work before interruption.
"""
import argparse
from copy import deepcopy
import json
from pathlib import Path
import re
import sys
import time
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study import compare_priority as original
from context_optimization.handoff_study.live_preflight import Client, write
from context_optimization.handoff_study.run_local_pilot import Docker
from context_optimization.handoff_study.runtime import run
from context_optimization.handoff_study.priority_evaluation import score
read=original.read

class CachedClient(Client):
    def __init__(self,key,config,out):
        super().__init__(key,config,out)
        self.saved=[read(p) for p in sorted(out.glob('call_[0-9][0-9][0-9].json'))]
        self.replayed=0
    def call(self,payload,label):
        if self.replayed>=len(self.saved):
            # Intent journal distinguishes a request interrupted before response.
            write(self.out/(label+'_intent.json'),{'started_unix':time.time(),'label':label})
            return super().call(payload,label)
        record=self.saved[self.replayed]
        if payload!=record['request']:raise RuntimeError('Cached request mismatch: '+label)
        response=record['response'];choice=response['choices'][0]
        self.calls.append({'label':label,'model':response.get('model'),'usage':response['usage'],'finish_reason':choice.get('finish_reason'),'elapsed_seconds':record['elapsed_seconds']})
        self.replayed+=1
        return deepcopy(choice)

def restore(d,agent,number,out,saved):
    if not saved:return 'fresh immutable image'
    if number=='11':
        if (out/'interrupted_candidate.patch').read_text(encoding='utf-8')!='':raise ValueError('Unexpected mypy product edits')
        return 'Original image; no source edits or persistent diagnostic files. Ignored mypy caches rebuilt. Pending tool replayed once in its original logical slot.'
    if number=='15':return 'Original paused agent container, workspace and temporary files preserved'
    if number!='20':raise ValueError('No audited restore recipe')
    # Replay only the original editor mutation, restoring its undo history.
    # Restore heredoc files as data; do not rerun previous tests or API calls.
    for event in saved:
        name=event['tool'];args=event['arguments']
        if name=='str_replace_editor' and args.get('command')!='view':
            p=d.exec(agent,['python','/opt/editor.py'],input=json.dumps(args))
            if 'error' in json.loads(p.stdout):raise RuntimeError(p.stdout)
        elif name=='execute_bash':
            match=re.search(r"cat > (/tmp/[^ ]+) << 'EOF'\n(.*?)\nEOF",args['command'],re.S)
            if match:
                d.exec(agent,['python','-c','import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.stdin.read())',match[1]],input=match[2]+'\n')
    expected=next(out.glob('paused_*.patch')).read_text(encoding='utf-8')
    if d.exec(agent,['git','diff','--binary']).stdout!=expected:raise RuntimeError('Conan restored patch differs from saved checkpoint')
    return 'Original image plus exact saved editor mutation and /tmp/repro.py, /tmp/repro2.py from logged heredocs; transient test caches rebuilt.'

def run_case(number,selected_method=None):
    original.select(number);case=original.CASE;folder=original.OUT;prep=original.PREP
    config=read(folder/'experiment.lock.json')
    paths={'bundle':prep/'bundle.json','summary':folder/'summary/frozen.json','runtime':ROOT/'runtime.py','driver':ROOT/'compare_priority.py','client':ROOT/'live_preflight.py','docker':ROOT/'run_local_pilot.py','evaluation':ROOT/'priority_evaluation.py'}
    if any(original.sha(paths[k])!=v for k,v in config['hashes'].items()):raise RuntimeError('Frozen artifact mismatch')
    bundle=read(paths['bundle']);summary=read(paths['summary'])
    key=original.credential()
    for method in config['order']:
        if selected_method is not None and method!=selected_method:continue
        out=folder/method
        if (out/'metrics.json').exists():
            print('SKIP scored '+method,flush=True);continue
        # Atomic claim: no two controllers can resume the same arm.
        out.mkdir(exist_ok=True)
        with (out/'resume_claim.json').open('x',encoding='utf-8') as f:
            json.dump({'started_unix':time.time(),'adapter_sha256':original.sha(Path(__file__))},f)
        saved=read(out/'observations.json') if (out/'observations.json').exists() else []
        client=CachedClient(key,config['model'],out);observations=[];d=Docker(out);d.image_id=config['image_id'];start=time.monotonic()
        print('START '+case+' '+method+' cached_calls='+str(len(client.saved)),flush=True)
        try:
            if False:
                agent='context-handoff-6686e838ef6d'
                info=json.loads(d.call(['inspect',agent]).stdout)[0]
                if info['Image']!=config['image_id']:raise RuntimeError('Preserved container image mismatch')
                if info['State']['Paused']:d.call(['unpause',agent])
                d.owned.append(agent)
            else:agent=d.start()
            if d.exec(agent,['git','rev-parse','HEAD']).stdout.strip()!=config['base_commit']:raise RuntimeError('Commit mismatch')
            restoration=restore(d,agent,number,out,saved)
            write(out/'resume_audit.json',{'cached_model_calls':len(client.saved),'cached_environment_observations':len(saved),'restoration':restoration,'budget_policy':'Replay consumes original counters; same 24 model turns, 30 environment calls, 6 history reads; no new summary call.','potential_unrecorded_inflight_usage':bool(client.saved and number in ('15','20'))})
            if not (out/'initial_tracked.patch').exists():(out/'initial_tracked.patch').write_text(d.exec(agent,['git','diff','--binary']).stdout,encoding='utf-8')
            def complete(messages,tools):
                tools=deepcopy(tools)
                for tool in tools:
                    if tool['function']['name']=='execute_bash':tool['function']['description']='Run a noninteractive bash command in the isolated task container. Every call starts at /testbed. Timeout is 90 seconds. Network is disabled. No persistent shell or background-session API is provided.'
                tools=probe.tools_v2(tools)
                choice=client.call({'model':config['model']['requested_model'],'temperature':config['temperature'],'thinking':config['thinking'],'max_tokens':config['max_output_tokens'],'messages':messages,'tools':tools,'tool_choice':'auto'},f'call_{len(client.calls)+1:03}')
                if choice.get('finish_reason')=='length':raise RuntimeError('Truncated response; no partial tools executed')
                return choice['message']
            def execute(name,a):
                index=len(observations)
                if index<len(saved):
                    event=saved[index]
                    if name!=event['tool'] or a!=event['arguments']:raise RuntimeError('Cached observation mismatch')
                    observations.append(deepcopy(event));return deepcopy(event['result'])
                if name=='execute_bash':
                    p=d.exec(agent,['timeout','-k','5s','90s','bash','-lc',a['command']],check=False,timeout=110)
                    value={'stdout':p.stdout[:24000],'stderr':p.stderr[:12000],'exit_code':p.returncode,'output_clipped':len(p.stdout)>24000 or len(p.stderr)>12000}
                elif name=='str_replace_editor':
                    if a.get('command')=='view' and a.get('path')=='/workspace':value={'observation':original.VROOT}
                    else:
                        p=d.exec(agent,['python',config['editor']],input=json.dumps(a),check=False)
                        value=json.loads(p.stdout) if p.returncode==0 else {'error':p.stderr}
                else:raise ValueError('Unknown tool')
                observations.append({'tool':name,'arguments':deepcopy(a),'result':value});write(out/'observations.json',observations)
                return value
            result=run(bundle,method,complete,execute,summary=summary,environment_verified=True,max_turns=config['max_turns'],max_environment_calls=config['max_environment_calls'],max_history_calls=config['max_history_calls'])
            write(out/'continuation.json',result)
            d.exec(agent,['git','add','-N','--','.'],check=False)
            (out/'all_changes.patch').write_text(d.exec(agent,['git','diff','--binary']).stdout,encoding='utf-8')
            patch=d.exec(agent,['git','diff','--binary','--',*config['product_paths']]).stdout
            (out/'candidate.patch').write_text(patch,encoding='utf-8')
            scored=score(d,patch,out,'candidate',config);write(out/'score.json',scored)
            totals={k:sum(c['usage'].get(k,0) for c in client.calls) for k in ('prompt_tokens','completion_tokens','total_tokens')}
            totals.update(model_calls=len(client.calls),environment_calls=len(observations),history_calls=sum(t.get('tool')=='read_history' for t in result['trace']),wall_seconds_this_session=round(time.monotonic()-start,2),stop_status=result['status'],score=scored,cached_calls_replayed=client.replayed)
            write(out/'metrics.json',totals);print('DONE '+method+' '+json.dumps(totals),flush=True)
        except Exception as error:
            write(out/'resume_error.json',{'type':type(error).__name__,'error':str(error),'no_automatic_retry':True})
            raise
        finally:d.cleanup()
    if all((folder/m/'metrics.json').exists() for m in config['order']):
        write(folder/'execution_finished.json',{'finished_unix':time.time(),'resumed':True})


from context_optimization.handoff_study import probe_moto_nodes_repeat as probe
from context_optimization.handoff_study import runtime

def restore_probe(d,agent,number,out,saved):
    for event in saved:
        args=event['arguments']
        if event['tool']=='str_replace_editor' and args.get('command')!='view':
            response=json.loads(d.exec(agent,['python','/opt/editor.py'],input=json.dumps(args)).stdout)
            if 'error' in response:raise RuntimeError(str(response))
        elif event['tool']=='execute_bash':
            match=re.search(r"cat > (/tmp/[^ ]+) << 'EOF'\n(.*?)\nEOF",args['command'],re.S)
            if match:d.exec(agent,['python','-c','import pathlib,sys; pathlib.Path(sys.argv[1]).write_text(sys.stdin.read())',match[1]],input=match[2]+'\n')
    expected=(out/'candidate.patch').read_text(encoding='utf-8')
    if d.exec(agent,['git','diff','--binary','--',*read(out.parent/'experiment.lock.json')['product_paths']]).stdout!=expected:raise RuntimeError('Restored product patch mismatch')
    return 'Same image, exact saved editor operations and /tmp/repro.py restored from logged heredoc. Prior responses/observations replayed without API calls; transient caches rebuilt.'

if __name__=='__main__':
    import shutil
    folder=ROOT/'runs/moto-history-nodes-prompt-v2-probe-v2'
    out=folder/'summary_nodes'
    archive=out/'transport_interruption'
    if archive.exists():raise RuntimeError('Already attempted resume; inspect before any retry')
    archive.mkdir()
    for name in ('metrics.json','score.json','usage.json','continuation_error.json','candidate.patch','all_changes.patch','candidate_tests.txt','candidate_junit.xml'):
        source=out/name
        if source.exists():shutil.copyfile(source,archive/name)
    (out/'metrics.json').unlink()
    (folder/'execution_finished.json').rename(archive/'execution_finished.json')
    restore=restore_probe
    original_select=original.select
    def select_probe(number):
        original_select(number)
        original.OUT=folder
    original.select=select_probe
    runtime.SYSTEM=probe.PROMPT
    run_case('15','summary_nodes')
    calls=[read(p) for p in sorted(out.glob('call_[0-9][0-9][0-9].json'))]
    queries=[json.loads(c['function']['arguments']) for r in calls for c in r['response']['choices'][0]['message'].get('tool_calls',[]) if c['function']['name']=='read_history']
    write(folder/'probe_result.json',{'history_requests':queries,'nodes_requested':[n for q in queries for n in q.get('node_ids',[])],'model_calls':len(calls),'total_tokens':sum(r['response']['usage']['total_tokens'] for r in calls),'summary_api_tokens':0,'metrics':read(out/'metrics.json'),'transport_resumed':True})
