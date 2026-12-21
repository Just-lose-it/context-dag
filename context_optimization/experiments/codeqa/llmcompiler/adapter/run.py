"""CodeQA adapter around the untouched official LLMCompiler implementation."""
import argparse
import asyncio
from copy import deepcopy
from datetime import datetime, timezone
import hashlib
import json
import os
import re
from pathlib import Path
import shutil
import subprocess
import sys
import time

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap import HERE, PACKAGE, PROJECT, UPSTREAM, baseline
from model import EndpointChat, RecordedTransport
from prompts import (CONTRACT, COMMON, PLANNER_EXAMPLES, REPLANNER_EXAMPLES,
                     JOINNER_PROMPT, JOINNER_FINAL_PROMPT, organize_planner_prompt,
                     OUTPUT_GUIDANCE_PATH)
from repl_tool import ReplResource
from src.llm_compiler.constants import END_OF_PLAN
from src.llm_compiler.llm_compiler import LLMCompiler
from src.utils.logger_utils import enable_logging


def sha(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def verify_sources():
    provenance = json.loads((UPSTREAM.parent / 'provenance.json').read_text(encoding='utf-8'))
    for name, expected in provenance['files'].items():
        if sha(UPSTREAM / name) != expected:
            raise ValueError('Upstream file modified: ' + name)
    if sha(UPSTREAM.parent / 'paper/2312.04511.pdf') != provenance['paper']['sha256']:
        raise ValueError('Downloaded paper differs')
    for row in CONTRACT['sources']:
        if sha(HERE / 'shared_contract' / row['snapshot']) != row['sha256']:
            raise ValueError('Frozen shared source changed: ' + row['project_path'])
    reference = baseline()
    if reference.repl_tool() != CONTRACT['repl_tool']:
        raise ValueError('Shared REPL schema differs')
    for case, task in CONTRACT['tasks'].items():
        if reference.task_text(case) != task:
            raise ValueError('Shared original_task differs: ' + case)
    prompt = (reference.HERE / 'single_prompt.txt').read_text(encoding='utf-8')
    if not all(block in prompt for block in CONTRACT['shared_blocks']):
        raise ValueError('Shared prompt text differs')
    return {'upstream_commit': provenance['commit'], 'upstream_files_verified': len(provenance['files']),
            'shared_blocks_verified': len(CONTRACT['shared_blocks']), 'tasks_verified': len(CONTRACT['tasks'])}


def configuration():
    source = CONTRACT['config']
    fields = ('model', 'base_url', 'thinking', 'temperature', 'max_tokens',
              'max_model_calls', 'max_environment_calls', 'timeout_seconds',
              'output_limit_characters', 'retries', 'image')
    config = {key: deepcopy(source[key]) for key in fields}
    if 'top_p' in source:
        config['top_p'] = source['top_p']
    config['method'] = 'llmcompiler_repl'
    config['response_transport'] = 'native LLMCompiler text plan and Thought/Action Finish/Replan; no content/actions JSON'
    config['planner_stream'] = False
    # One planner and one joinner call per round: derive a guard from the shared budget.
    config['max_replans'] = config['max_model_calls'] // 2
    config['max_replans_source'] = 'user-enabled replanning; existing global model budget divided by two calls per round'
    config['prompt_revision'] = 'isolated_parallel_repl_explicit_reading_rounds_joinner_limits'
    config['common_repl_output_guidance_sha256'] = sha(OUTPUT_GUIDANCE_PATH)
    config['repl_scope'] = 'fresh DAG REPL process per tool call; full context in each; native $id observation dependencies; no shared Python state'
    config['response_recovery'] = 'validate native plan/joinner; correct malformed/truncated outputs within shared model budget; no automatic HTTP retries'
    config['formal_experiment_enabled'] = False
    return config


def build(transport, resource, config):
    llm = EndpointChat(transport)
    compiler = LLMCompiler(tools=[resource.tool()], planner_llm=llm,
        planner_example_prompt=PLANNER_EXAMPLES, planner_example_prompt_replan=REPLANNER_EXAMPLES,
        planner_stop=[END_OF_PLAN], planner_stream=config['planner_stream'], agent_llm=llm,
        joinner_prompt=JOINNER_PROMPT, joinner_prompt_final=JOINNER_FINAL_PROMPT,
        max_replans=config['max_replans'], benchmark=False)
    compiler.planner.system_prompt = organize_planner_prompt(compiler.planner.system_prompt, PLANNER_EXAMPLES)
    compiler.planner.system_prompt_replan = organize_planner_prompt(compiler.planner.system_prompt_replan, REPLANNER_EXAMPLES)
    return compiler


def check_native_completion(raw):
    actions = re.findall(r'(?m)^Action:\s*(Finish|Replan)\(', raw)
    if not actions:
        raise ValueError('Native joinner did not return Finish or Replan')
    if actions[-1] == 'Replan':
        raise baseline().BudgetExceeded('Planning budget exhausted while joinner still requested Replan')


async def execute_case(case, key, out):
    reference = baseline()
    from context_optimization.experiments.codeqa.question_dag.codeqa_adapter import DATA
    config = configuration()
    config['formal_experiment_enabled'] = True
    out.mkdir(parents=True, exist_ok=False)
    frozen = out / 'adapter_source'
    shutil.copytree(HERE, frozen, ignore=shutil.ignore_patterns('__pycache__', 'test_runs'))
    shutil.copyfile(OUTPUT_GUIDANCE_PATH, frozen / 'repl_output_guidance.txt')
    reference.write(out / 'config.json', config)
    reference.write(out / 'source_verification.json', verify_sources())
    task = CONTRACT['tasks'][case]
    public = DATA / 'cases' / case / 'public/context.txt'
    context = public.read_text(encoding='utf-8')
    metadata = (f'Your context is a str with {len(context)} total characters, and is broken up '
                f'into chunks of char lengths: {[len(context)]}.')
    # Native planner wraps Question around this literal shared task and metadata.
    query = metadata + '\n\n' + task
    reference.write(out / 'task.json', {'case': case, 'original_task': task, 'context_metadata': metadata})
    reference.env.DATA = DATA
    sandbox = reference.env.Sandbox(case, config['image'], log_dir=out / 'repl')
    resource = ReplResource(sandbox, config, out)
    transport = RecordedTransport(config, key, out, tool_resource=resource)
    result = {'case': case, 'method': config['method'], 'answer': None, 'status': 'starting'}
    started = time.perf_counter()
    try:
        reference.write(out / 'environment.json', await asyncio.to_thread(sandbox.start))
        enable_logging(False)
        compiler = build(transport, resource, config)
        answer = await compiler.arun(query)
        check_native_completion(transport.records[-1]['response']['choices'][0]['message']['content'])
        # Validate only the extracted Finish argument; never parse Thought as a vote.
        if reference.extract_numeric_choice(answer) is None:
            messages = deepcopy(transport.records[-1]['request']['messages'])
            messages.append({'role': 'assistant', 'content': transport.records[-1]['response']['choices'][0]['message']['content']})
            while reference.extract_numeric_choice(answer) is None:
                messages.append({'role': 'user', 'content': CONTRACT['final_format_correction']})
                answer = await asyncio.to_thread(transport.call, messages)
                messages.append({'role': 'assistant', 'content': answer})
        result.update(status='concluded', answer=answer)
    except Exception as exc:
        result.update(status='failed', error_type=type(exc).__name__, error=str(exc))
    finally:
        try:
            await asyncio.to_thread(sandbox.close)
        except Exception as exc:
            result['cleanup_error'] = type(exc).__name__
    predicted, rule = reference.extract(result['answer'])
    expected = json.loads((DATA / 'cases' / case / 'evaluator_only.json').read_text(encoding='utf-8'))['answer']
    result.update(predicted=predicted, extraction_rule=rule, expected=expected,
                  correct=predicted is not None and predicted == expected,
                  model_calls=transport.count, environment_calls=resource.count,
                  recovery_attempts=len(transport.recoveries),
                  peak_active_repl_tasks=resource.peak_active,
                  elapsed_seconds=time.perf_counter() - started,
                  usage={k: sum(row['response'].get('usage', {}).get(k, 0) or 0 for row in transport.records)
                         for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')})
    reference.write(out / 'result.json', result)
    reference.write(out / 'hashes.json', {p.relative_to(out).as_posix(): sha(p) for p in out.rglob('*') if p.is_file()})
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument('--preflight', action='store_true')
    mode.add_argument('--case', choices=list(CONTRACT['tasks']))
    args = parser.parse_args()
    checks = verify_sources()
    if args.preflight:
        preview = HERE / 'prompt_preview'
        preview.mkdir(exist_ok=True)
        from src.llm_compiler.planner import generate_llm_compiler_prompt
        class Dummy:
            pass
        resource = ReplResource(Dummy(), configuration(), preview)
        for is_replan in (False, True):
            name = 'replanner.txt' if is_replan else 'planner.txt'
            examples = REPLANNER_EXAMPLES if is_replan else PLANNER_EXAMPLES
            native_prompt = generate_llm_compiler_prompt([resource.tool()], examples, is_replan)
            (preview / name).write_text(organize_planner_prompt(native_prompt, examples), encoding='utf-8')
        (preview / 'joinner.txt').write_text(JOINNER_PROMPT, encoding='utf-8')
        print(json.dumps({'passed': True, **checks, 'config': configuration()}, ensure_ascii=False))
        return
    key = os.environ.get('PARATERA_API_KEY', '').strip()
    if not key:
        raise ValueError('PARATERA_API_KEY is required; no model calls were made')
    out = PACKAGE / 'runs' / datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ') / args.case
    result = asyncio.run(execute_case(args.case, key, out))
    print(json.dumps(result, ensure_ascii=False))


if __name__ == '__main__':
    main()
