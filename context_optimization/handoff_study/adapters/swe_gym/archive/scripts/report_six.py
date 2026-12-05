"""Local-only six-case result ledger; no model access."""
import json
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parent
sys.path.insert(0,str(ROOT.parent.parent))
from context_optimization.handoff_study.report_priority import build

def report():
    batch=build();prior=json.loads((ROOT/'runs/pydantic-8511-five-arm-v1/comparison.json').read_text(encoding='utf-8'))
    rows=[]
    for case in batch['cases']:
        for arm in case['arms']:
            score=arm['score'] or {}
            rows.append({'case':case['case'],'method':arm['method'],'scored':bool(arm['score']),'task_completed':score.get('task_completed'),'official_tests_passed':score.get('all_official_passed'),'official_tests':score.get('tests'),'original_reproduction':score.get('original_reproduction_passed'),'original_reproduction_applicable':score.get('original_reproduction_applicable'),'continuation_tokens':arm['total_tokens'],'input_tokens':arm['prompt_tokens'],'output_tokens':arm['completion_tokens'],'cached_input_tokens':arm['cached_input_tokens'],'model_calls':arm['model_calls'],'environment_calls':arm.get('environment_calls'),'history_calls':arm.get('history_calls'),'stop_status':arm['status']})
    for arm in prior['rows']:
        score=arm['score']
        rows.append({'case':prior['case'],'method':arm['method'],'scored':True,'task_completed':arm['strict_success'],'official_tests_passed':score['all_official_passed'],'official_tests':score['tests'],'original_reproduction':score['original_reproduction_passed'],'original_reproduction_applicable':True,'continuation_tokens':arm['total_tokens'],'input_tokens':arm['prompt_tokens'],'output_tokens':arm['completion_tokens'],'cached_input_tokens':arm['cached_input_tokens'],'model_calls':arm['model_calls'],'environment_calls':arm['environment_calls'],'history_calls':arm['history_calls'],'stop_status':arm['stop_status']})
    rows.sort(key=lambda row:(row['case'],row['method']))
    data={'scope':'Six cases x five methods, one run each. Descriptive results, not a statistical ranking.','rows':rows,'scored_arms':sum(x['scored'] for x in rows),'successful_arms':sum(x['task_completed'] is True for x in rows),'continuation_tokens_recorded':sum(x['continuation_tokens'] for x in rows),'new_remaining_five_campaign_tokens':batch['continuation_total_tokens'],'summary_preparation':{'new_api_tokens_for_remaining_five':0,'pydantic_prior_one_time_tokens':prior['summary_generation_tokens'],'excluded_from_continuation_totals':True,'mypy_summary':'Reused prior reviewed summary; historical generation cost outside this resumed campaign.'},'caveats':['Summary provenance differs between cases: Pydantic and mypy reuse model-generated reviewed summaries; other four use prefix-grounded local drafts. Compare paired methods within each case.','No independent pre-handoff reproduction exists for Moto or Conan; those cells are not applicable, not a passed reproduction.','Mypy has only one official target and no official PASS_TO_PASS cases. Original reproduction is required for task completion.','Interrupted Moto/Conan provider requests may have been submitted without saved usage; token totals are recorded usage, not a complete billing statement.','Interrupted arms reuse saved responses and observations under original budgets. Mypy/Conan restarted containers and rebuilt transient caches; Moto reused its original container.','Parallel scheduling differs from the original sequential case order; each arm has an isolated workspace and unchanged per-arm limits.']}
    (ROOT/'runs/priority-six-results.json').write_text(json.dumps(data,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
    return data

if __name__=='__main__':
    result=report()
    print('scored',result['scored_arms'],'successful',result['successful_arms'],'recorded continuation tokens',result['continuation_tokens_recorded'])
