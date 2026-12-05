"""Resume the saved API pilot without exposing the evaluator to the agent."""
from copy import deepcopy
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import urllib.request
import uuid

ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study.run_windows_pilot import CACHE,Executor,copy_task,environment,execute_python,diff_source,official_case_direct,REPRO_FLAGS
from context_optimization.handoff_study.runtime import History
from context_optimization.handoff_study.live_preflight import write

PREVIOUS=ROOT/'runs/mypy-windows-62be31c1'

def main():
    key=sys.stdin.readline().strip()
    if not key:raise ValueError('Missing API credential on stdin')
    out=ROOT/'runs'/('mypy-resumed-'+uuid.uuid4().hex[:8]);out.mkdir()
    agent=CACHE/('agent-'+uuid.uuid4().hex[:8]);copy_task(CACHE/'source',agent)
    # All four saved observations are read-only; no source edits are lost.
    previous_observations=json.loads((PREVIOUS/'live_observations.json').read_text(encoding='utf-8'))
    assert all(x['tool']=='execute_bash' for x in previous_observations)
    assert len(previous_observations)==4
    saved=json.loads((PREVIOUS/'model_003.json').read_text(encoding='utf-8'))
    messages=deepcopy(saved['request']['messages']);tools=deepcopy(saved['request']['tools'])
    messages[0]['content']=messages[0]['content'].replace('No arbitrary shell, network, installs, python -c, pipes, or pytest.','No arbitrary shell, network, installs, python -c, or pytest. A final 2>&1 | tail -N output filter is handled by the adapter without launching a shell.')
    b=json.loads((ROOT/'prepared/11_python__mypy-10308/bundle.json').read_text(encoding='utf-8'))
    history=History(b['history_nodes'],'summary_nodes');executor=Executor(agent,out)
    reply=saved['response']['choices'][0]['message']
    calls=reply.get('tool_calls') or []
    messages.append({'role':'assistant','content':reply.get('content'),'tool_calls':calls})
    for call in calls:
        if call['function']['name']!='execute_bash':raise ValueError('Unexpected pending action')
        result=executor(call['function']['name'],json.loads(call['function']['arguments']))
        messages.append({'role':'tool','tool_call_id':call['id'],'content':json.dumps(result,ensure_ascii=False)})
    write(out/'resume.json',{'previous_run':str(PREVIOUS),'restoration':'fresh identical source and reproduction; saved actions contained no edits; pending mypy execution rerun live','agent_directory':str(agent),'method':'summary_nodes','environment':'restricted Windows Python 3.9 compatibility pilot','harness_change':'tail output filter fixed','summary_changed':False,'telemetry_authorized':False})
    write(out/'messages_checkpoint.json',messages)
    if '--latest-checkpoint' in sys.argv:
        checkpoint=ROOT/'runs/mypy-resumed-d6a353ff'
        metadata=json.loads((checkpoint/'resume.json').read_text(encoding='utf-8'))
        previous_agent=Path(metadata['agent_directory'])
        if diff_source(previous_agent):
            raise ValueError('Checkpoint source changed; explicit state restoration required')
        messages=json.loads((checkpoint/'messages_checkpoint.json').read_text(encoding='utf-8'))
        write(out/'messages_checkpoint.json',messages)
        write(out/'resume.json',{'previous_run':str(checkpoint),'agent_directory':str(agent),'restoration':'saved complete message checkpoint; verified previous source unchanged; identical fresh source','method':'summary_nodes','environment':'restricted Windows Python 3.9 compatibility pilot','telemetry_authorized':True})
    usage=[];history_reads=[];status='turn_budget_exhausted'
    print('Resumed checkpoint: '+str(out),flush=True)
    try:
        for turn in range(1,14):
            if sum(x.get('total_tokens',0) for x in usage)>=150000:status='soft_token_budget_exhausted';break
            payload={'model':'DeepSeek-V4.1-Flash','temperature':0,'thinking':{'type':'disabled'},'max_tokens':2048,'messages':deepcopy(messages),'tools':tools,'tool_choice':'auto'}
            worker_input=json.dumps({'api_key':key,'payload':payload,'https_proxy':urllib.request.getproxies().get('https')},ensure_ascii=False).encode('utf-8')
            env=environment(agent)
            start=time.monotonic()
            proc=subprocess.run([str(CACHE/'python39/python.exe'),str(ROOT/'api_worker.py')],input=worker_input,capture_output=True,env=env,timeout=80)
            try:worker=json.loads(proc.stdout.decode('utf-8'))
            except Exception:raise RuntimeError('API worker failed: '+proc.stderr.decode('utf-8',errors='replace')[-1500:])
            write(out/f'model_{turn:03}.json',{'request':payload,'worker_result':worker,'elapsed_seconds':time.monotonic()-start})
            if proc.returncode or 'response' not in worker:raise RuntimeError(worker.get('error','API worker failed'))
            response=worker['response'];choice=response['choices'][0];usage.append(response.get('usage',{}));write(out/'usage.json',usage)
            print(json.dumps({'turn':turn,'finish_reason':choice.get('finish_reason'),'usage':usage[-1]},ensure_ascii=False),flush=True)
            if choice.get('finish_reason')=='length':status='truncated_model_response';break
            reply=choice['message'];calls=reply.get('tool_calls') or []
            if not calls:
                if not reply.get('content'):raise ValueError('Empty model response')
                messages.append({'role':'assistant','content':reply['content']});status='model_concluded';break
            messages.append({'role':'assistant','content':reply.get('content'),'tool_calls':calls})
            for call in calls:
                name=call['function']['name'];args=json.loads(call['function']['arguments'])
                if name=='finish':
                    if len(calls)!=1:raise ValueError('finish must be alone')
                    status='model_finished';break
                if name=='read_history':
                    if len(history_reads)>=6:raise RuntimeError('History budget exhausted')
                    try:result=history.read(args)
                    except ValueError as e:result={'error':str(e)}
                    history_reads.append({'arguments':args,'result':result});write(out/'history_reads.json',history_reads)
                elif name in ('execute_bash','str_replace_editor'):
                    if len(executor.records)>=30:raise RuntimeError('Environment call budget exhausted')
                    result=executor(name,args)
                else:raise ValueError('Unavailable tool')
                messages.append({'role':'tool','tool_call_id':call['id'],'content':json.dumps(result,ensure_ascii=False)})
            write(out/'messages_checkpoint.json',messages)
            if status=='model_finished':break
    except Exception as e:
        status='runtime_error';write(out/'error.json',{'type':type(e).__name__,'message':str(e)});print('Stopped: '+str(e),flush=True)
    finally:
        write(out/'final_messages.json',messages)
        patch=diff_source(agent);(out/'candidate.patch').write_text(patch,encoding='utf-8')
        evaluation=CACHE/('evaluation-'+uuid.uuid4().hex[:8]);copy_task(agent,evaluation)
        shutil.copyfile(CACHE/'source/reproduce_error.py',evaluation/'reproduce_error.py')
        post=execute_python(evaluation,'mypy',[*REPRO_FLAGS,str(evaluation/'reproduce_error.py')]);write(out/'candidate_repro.json',post)
        target=official_case_direct(evaluation,out,'candidate')
        report={'status':status,'method':'summary_nodes','new_model_calls':len(usage),'prior_model_calls':4 if '--latest-checkpoint' in sys.argv else 3,'environment_calls_since_resume':len(executor.records),'history_reads':len(history_reads),'source_changed':bool(patch),'original_reproduction_passed':post['exit_code']==0,'direct_official_case_expected_match':target['expected_match'],'official_pytest_harness':False,'evaluation_directory':str(evaluation),'telemetry_authorized':'--latest-checkpoint' in sys.argv}
        write(out/'result.json',report);print(json.dumps(report,ensure_ascii=False),flush=True)

if __name__=='__main__':main()
