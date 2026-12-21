"""Authorized diagnostic pilot: selected frozen CodeQA cases, once each."""
import argparse
import asyncio
from datetime import datetime, timezone
from getpass import getpass
import json
from pathlib import Path
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap import PACKAGE, PROJECT, baseline
import run
from prompts import CONTRACT, OUTPUT_GUIDANCE


def check_promoted_baseline():
    from context_optimization.ordinary_loop.runtime import PROMPT_PATH, FINAL_FORMAT_CORRECTION
    from context_optimization.ordinary_loop.tools import repl_tool
    from context_optimization.experiments.codeqa.ordinary_loop.codeqa_adapter import task_text
    experiment = PROJECT / 'context_optimization/experiments/codeqa/ordinary_loop'
    config = json.loads((experiment / 'config.json').read_text(encoding='utf-8'))
    for field in ('model', 'base_url', 'thinking', 'temperature', 'max_tokens',
                  'max_model_calls', 'max_environment_calls', 'image'):
        if config[field] != run.configuration()[field]:
            raise ValueError('Promoted baseline parameter differs: ' + field)
    if not all(block in PROMPT_PATH.read_text(encoding='utf-8') for block in CONTRACT['shared_blocks']):
        raise ValueError('Promoted shared prompt wording differs')
    if PROMPT_PATH.read_text(encoding='utf-8').count(OUTPUT_GUIDANCE) != 1:
        raise ValueError('Shared bounded-output guidance missing or duplicated')
    if repl_tool() != CONTRACT['repl_tool'] or FINAL_FORMAT_CORRECTION != CONTRACT['final_format_correction']:
        raise ValueError('Promoted REPL/final format contract differs')
    if any(task_text(case) != task for case, task in CONTRACT['tasks'].items()):
        raise ValueError('Promoted task text differs')
    results = json.loads((experiment / 'results.json').read_text(encoding='utf-8'))
    return {'method_path': experiment.relative_to(PROJECT).as_posix(), 'questions': results['questions'],
            'correct': results['correct'], 'accuracy': results['accuracy'],
            'prompt_sha256': run.sha(PROMPT_PATH), 'all_50_task_texts_identical': True,
            'reference_results_precede_bounded_output_guidance': True,
            'shared_wording_identical': True, 'common_config_identical': True}


async def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--numbers', type=int, nargs='+', default=[1, 2, 3])
    args = parser.parse_args()
    if len(set(args.numbers)) != len(args.numbers) or any(n < 1 or n > len(CONTRACT['tasks']) for n in args.numbers):
        parser.error('Supply distinct case numbers within the frozen dataset')
    checks = run.verify_sources()
    promoted = check_promoted_baseline()
    selected = [list(CONTRACT['tasks'])[number - 1] for number in args.numbers]
    key = getpass('API key (not saved): ').strip()
    if not key:
        raise ValueError('API key is required')
    root = PACKAGE / 'runs' / (f'pilot{len(selected)}_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    reference = baseline()
    root.mkdir(parents=True, exist_ok=False)
    reference.write(root / 'protocol.json', {'cases': selected, 'attempts_per_case': 1,
        'config': run.configuration(), 'baseline': promoted, 'source_checks': checks,
        'selected_case_numbers': args.numbers,
        'user_authorized': 'run selected CodeQA cases once each; identical shared bounded-output guidance; isolated parallel DAG REPL; original LLMCompiler planner and scheduler; native recovery and replanning; DeepSeek-V4.1-Flash; thinking disabled',
        'diagnostic_case_timeout_seconds': None,
        'termination': 'Native Finish or existing shared call budgets; no whole-case wall-clock watchdog',
        'parallel_cases': 1})
    print('RUN_DIR ' + str(root), flush=True)
    rows = []
    started = time.perf_counter()
    for case in selected:
        print('START ' + case, flush=True)
        result = await run.execute_case(case, key, root / case)
        rows.append(result)
        summary = {'method': 'llmcompiler_repl', 'planned': len(selected), 'completed': len(rows),
            'correct': sum(row['correct'] for row in rows), 'results': rows,
            'usage': {field: sum(row.get('usage', {}).get(field, 0) for row in rows)
                      for field in ('prompt_tokens', 'completion_tokens', 'total_tokens')},
            'elapsed_seconds': time.perf_counter() - started}
        reference.write(root / 'summary.json', summary)
        print(json.dumps(result, ensure_ascii=True), flush=True)
        if result.get('error_type') == 'HTTPError':
            print('Stopping on provider HTTP failure; no blind retries.', flush=True)
            break
    print('DONE ' + str(root), flush=True)


if __name__ == '__main__':
    asyncio.run(main())
