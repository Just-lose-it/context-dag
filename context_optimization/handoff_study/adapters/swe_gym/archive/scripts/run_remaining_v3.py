"""Five single-arm v3 tests. Local summaries only; no retrieval-based early stop."""
import argparse
import json
from pathlib import Path
import sys
import time
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study import compare_priority as driver
from context_optimization.handoff_study import handoff_v3
from context_optimization.handoff_study import compare_pydantic
from context_optimization.handoff_study.priority_evaluation import score as priority_score

NUMBERS=('06','07','10','11','20')

def output(number):
    case=next((ROOT/'prepared').glob(number+'_*')).name
    return ROOT/'runs'/('subgoal-handoff-v3-'+case+'-test-01')

def prepare(number):
    driver.select(number)
    release=ROOT/'versions/v3_subgoal_handoff';lock=driver.read(release/'release.lock.json')
    if driver.sha(ROOT/'handoff_v3.py')!=lock['implementation']['sha256']:raise RuntimeError('Prepared v3 implementation changed')
    item=next(x for x in lock['records'] if x['case']==driver.CASE);summary=release/item['summary']
    if driver.sha(summary)!=item['summary_sha256'] or driver.sha(driver.PREP/'bundle.json')!=item['bundle_sha256']:raise RuntimeError('Summary/prefix mismatch')
    out=output(number)
    if out.exists():raise RuntimeError('Run already prepared; refusing silent overwrite')
    out.mkdir();(out/'summary').mkdir();(out/'summary/frozen.json').write_bytes(summary.read_bytes())
    source=ROOT/'runs/pydantic-8511-five-arm-v1' if number=='10' else driver.OUT
    config=driver.read(source/'experiment.lock.json')
    config.update(methods=['summary_subgoals'],order=['summary_subgoals'],scope='One prepared v3 subgoal-handoff continuation, no downstream compression or no-read early stop.',expected_failures=1 if number=='10' else config['expected_failures'],product_paths=['pydantic'] if number=='10' else config['product_paths'],editor='/opt/editor.py' if number=='10' else config['editor'],summary_cost_policy='Prepared locally before execution. No new summary API calls.',early_stop=None)
    # Freeze the actual adapter/evaluator selected for this experiment, rather
    # than claiming the original Pydantic driver is the running controller.
    config['hashes']={'bundle':driver.sha(driver.PREP/'bundle.json'),'summary':driver.sha(out/'summary/frozen.json'),'runtime':driver.sha(ROOT/'runtime.py'),'driver':driver.sha(ROOT/'compare_priority.py'),'client':driver.sha(ROOT/'live_preflight.py'),'docker':driver.sha(ROOT/'run_local_pilot.py'),'evaluation':driver.sha(ROOT/'priority_evaluation.py')}
    driver.write(out/'experiment.lock.json',config)
    driver.write(out/'handoff_release.json',{'release_sha256':driver.sha(release/'release.lock.json'),'implementation_sha256':driver.sha(ROOT/'handoff_v3.py'),'adapter_sha256':driver.sha(Path(__file__)),'score_module':'compare_pydantic.py' if number=='10' else 'priority_evaluation.py','score_sha256':driver.sha(ROOT/('compare_pydantic.py' if number=='10' else 'priority_evaluation.py')),'summary_api_calls':0,'downstream_compression':False,'prepared_unix':time.time(),'early_stop_on_no_read':False})
    (out/'system_prompt.txt').write_text(handoff_v3.SYSTEM+'\n',encoding='utf-8')
    print('PREPARED '+driver.CASE,flush=True)

def continuation(bundle,method,complete,execute,summary,**kwargs):
    return handoff_v3.run(bundle,summary,complete,execute,method=method,**kwargs)

def run_one(number):
    driver.select(number);out=output(number);manifest=driver.read(out/'handoff_release.json')
    if driver.sha(ROOT/'handoff_v3.py')!=manifest['implementation_sha256'] or driver.sha(Path(__file__))!=manifest['adapter_sha256']:raise RuntimeError('Frozen adapter changed')
    score_module=ROOT/manifest['score_module']
    if driver.sha(score_module)!=manifest['score_sha256']:raise RuntimeError('Frozen scorer changed')
    driver.OUT=out;driver.run=continuation
    driver.score=compare_pydantic.score if number=='10' else priority_score
    driver.run_arms()
    p=out/'summary_subgoals';calls=[driver.read(f) for f in sorted(p.glob('call_[0-9][0-9][0-9].json'))]
    queries=[json.loads(c['function']['arguments']) for r in calls for c in r['response']['choices'][0]['message'].get('tool_calls',[]) if c['function']['name']=='read_history']
    metrics=driver.read(p/'metrics.json');scored=metrics['score']
    # Original Pydantic scorer predates task_completed; retain its two criteria.
    completed=scored.get('task_completed',scored.get('all_official_passed',False) and scored.get('original_reproduction_passed') is True)
    driver.write(out/'result.json',{'case':driver.CASE,'history_requests':queries,'model_calls':len(calls),'total_tokens':sum(r['response']['usage']['total_tokens'] for r in calls),'reasoning_tokens':sum(r['response']['usage'].get('completion_tokens_details',{}).get('reasoning_tokens',0) for r in calls),'summary_api_calls':0,'task_completed':completed,'metrics':metrics})

if __name__=='__main__':
    p=argparse.ArgumentParser();p.add_argument('stage',choices=['prepare','run']);p.add_argument('numbers',nargs='*',choices=NUMBERS);args=p.parse_args()
    numbers=args.numbers or NUMBERS
    if args.stage=='prepare':
        for number in numbers:prepare(number)
    else:
        key=driver.credential();driver.credential=lambda:key
        for number in numbers:run_one(number)
