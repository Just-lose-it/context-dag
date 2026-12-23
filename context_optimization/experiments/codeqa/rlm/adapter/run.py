"""One-case smoke using the unchanged paper-era RLM and published prompt."""
import argparse
import hashlib
import html
import json
import os
from pathlib import Path
import sys
import threading
import time
import traceback

HERE = Path(__file__).resolve().parent
PACKAGE = HERE.parent
DATA = PACKAGE.parents[2] / 'datasets/codeqa/final50'
sys.path.insert(0, str(PACKAGE / 'source'))
from choice_extraction import extract


def write(p, obj):
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def make_view(out):
    # NDJSON is delimited by LF, never by Unicode separators inside JSON strings.
    records = []
    for filename in ('api_calls.jsonl', 'execution.jsonl'):
        with (out / filename).open(encoding='utf-8') as stream:
            records.extend(json.loads(line) for line in stream if line.strip())
    parts = ["<!doctype html><meta charset='utf-8'><title>RLM actual trajectory</title><style>body{font:16px system-ui;max-width:1200px;margin:40px auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}details{margin:12px 0}</style>", '<h1>RLM actual trajectory</h1>']
    for event in sorted(records, key=lambda e: (e.get('started', 0), e['type'])):
        title = f"{event['type']} {event.get('call_id', '')} {event.get('role', '')}"
        parts.append(f'<details><summary>{html.escape(title)}</summary><pre>{html.escape(json.dumps(event, ensure_ascii=False, indent=2))}</pre></details>')
    (out / 'trajectory.html').write_text('\n'.join(parts), encoding='utf-8')

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument('--case', default='02_66fa788abb02136c067c6d75')
    parser.add_argument('--output', type=Path)
    parser.add_argument('--comparison-sampling', action='store_true')
    parser.add_argument('--preview', action='store_true')
    parser.add_argument('--replay-prefix', type=Path, help='Replay only an exact matching clean request prefix')
    parser.add_argument('--replay-before-call', type=int, help='Exclude this and all later source calls from replay')
    args = parser.parse_args()
    public = DATA / 'cases' / args.case / 'public'
    context = (public / 'context.txt').read_text(encoding='utf-8')
    manifest = json.loads((DATA / 'manifest.json').read_text(encoding='utf-8'))
    selected = next(row for row in manifest['records'] if row['case'] == args.case)
    if hashlib.sha256(context.encode('utf-8')).hexdigest() != selected['context_sha256']:
        raise ValueError('Frozen context hash differs')
    q = json.loads((public / 'question.json').read_text(encoding='utf-8'))
    frozen = PACKAGE / 'cases' / args.case
    query = (frozen / 'task.txt').read_text(encoding='utf-8')
    assert all(q[k] in query for k in q), 'Question or options differ from frozen task'
    prompt = (frozen / 'system.txt').read_text(encoding='utf-8')
    hashes = json.loads((PACKAGE / 'artifact_hashes.json').read_text(encoding='utf-8'))
    for name in ('task.txt', 'system.txt'):
        if hashlib.sha256((frozen / name).read_bytes()).hexdigest() != hashes[f'cases/{args.case}/{name}']:
            raise ValueError('Frozen prompt or task hash differs')
    out = args.output or PACKAGE / 'runs' / (args.case + '_' + time.strftime('%Y%m%d_%H%M%S'))
    out.mkdir(parents=True, exist_ok=False)
    (out / 'system_prompt.txt').write_text(prompt, encoding='utf-8')
    (out / 'query.txt').write_text(query, encoding='utf-8')
    config = dict(case=args.case, model='DeepSeek-V4.1-Flash', sub_model='DeepSeek-V4.1-Flash', base_url='https://llmapi.paratera.com/v1', thinking={'type':'disabled'}, max_depth=1, max_iterations=30, repl_output_limit=20000, code_commit=json.loads((PACKAGE / 'config.json').read_text(encoding='utf-8'))['official_commit'], system_prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest(), context_sha256=hashlib.sha256(context.encode()).hexdigest(), sampling='provider defaults, identical to previous RLM reproduction', retries=0, smoke_api_call_limit=64)
    if args.comparison_sampling:
        config.update(sampling='matched to existing common loop: temperature=0, max_tokens=3072', temperature=0, max_output_tokens=3072)
    write(out / 'config.json', config)
    if args.preview:
        print(json.dumps({'status':'preview_only', 'case':args.case, 'question_options_verified':True}), flush=True)
        return
    import openai
    from rlm import RLM
    from rlm.logger import RLMLogger
    from rlm.environments.local_repl import LocalREPL
    replay_entries = []
    if args.replay_prefix:
        source_events = [json.loads(s) for s in args.replay_prefix.read_text(encoding='utf-8').split('\n') if s]
        requests = {e['call_id']: e['request'] for e in source_events if e['type']=='api_start'}
        for e in source_events:
            if e['type']=='api_complete' and (args.replay_before_call is None or e['call_id'] < args.replay_before_call):
                replay_entries.append((requests[e['call_id']], e['response'], e['call_id']))
        config.update(replay_source=str(args.replay_prefix), replay_before_call=args.replay_before_call,
                      replay_policy='Exact ordered request equality only; stop reusing cache on first mismatch; cached calls count toward the same logical budget.')
        write(out / 'config.json', config)
    replay_index = 0
    replay_disabled = False
    counter = 0
    lock = threading.Lock()
    def log(file, value):
        with lock, (out / file).open('a', encoding='utf-8') as f:
            f.write(json.dumps(value, ensure_ascii=False, default=str) + '\n')
    def begin(kw):
        nonlocal counter
        with lock:
            if counter >= 64:
                raise RuntimeError('Smoke API call budget exhausted')
            counter += 1
            ident = counter
        kw['extra_body'] = {**kw.get('extra_body', {}), 'thinking': {'type':'disabled'}}
        if args.comparison_sampling:
            kw.update(temperature=config['temperature'], max_tokens=config['max_output_tokens'])
        meta = dict(call_id=ident, role='root' if any(m['role']=='system' for m in kw['messages']) else 'sub', started=time.time())
        log('api_calls.jsonl', dict(type='api_start', request=kw, **meta))
        return meta
    def replay_response(kw, meta):
        nonlocal replay_index, replay_disabled
        mismatch = None
        cached = None
        with lock:
            if not replay_disabled and replay_index < len(replay_entries):
                request, response, source_id = replay_entries[replay_index]
                if request == kw:
                    replay_index += 1
                    cached = response
                    meta.update(replayed=True, replay_source_call_id=source_id)
                else:
                    replay_disabled = True
                    mismatch = source_id
        if mismatch is not None:
            log('api_calls.jsonl', dict(type='replay_prefix_mismatch', call_id=meta['call_id'], source_call_id=mismatch,
                                       action='No mismatched response reused; remaining calls use provider'))
        return openai.types.chat.ChatCompletion.model_validate(cached) if cached is not None else None
    create = openai.resources.chat.completions.Completions.create
    acreate = openai.resources.chat.completions.AsyncCompletions.create
    def traced(client, *a, **kw):
        meta = begin(kw)
        client._client.max_retries = 0
        try:
            response = replay_response(kw, meta)
            if response is None:
                response = create(client, *a, **kw)
            log('api_calls.jsonl', dict(type='api_complete', response=response.model_dump(mode='json'), duration=time.time()-meta['started'], **meta))
            # Never print diagnostics here: LocalREPL redirects process stdout,
            # including the handler thread, into model-visible observations.
            # Preserve official RLM parsing: it executes only closed repl blocks.
            # A length-limited response is retained and handled by that parser.
            return response
        except Exception as e:
            log('api_calls.jsonl', dict(type='api_error', error=str(e), **meta))
            raise
    async def atraced(client, *a, **kw):
        meta = begin(kw)
        client._client.max_retries = 0
        try:
            response = replay_response(kw, meta)
            if response is None:
                response = await acreate(client, *a, **kw)
            log('api_calls.jsonl', dict(type='api_complete', response=response.model_dump(mode='json'), duration=time.time()-meta['started'], **meta))
            # Match the synchronous path and the pinned runtime's behavior.
            return response
        except Exception as e:
            log('api_calls.jsonl', dict(type='api_error', error=str(e), **meta))
            raise
    openai.resources.chat.completions.Completions.create = traced
    openai.resources.chat.completions.AsyncCompletions.create = atraced
    execute = LocalREPL.execute_code
    def traced_execute(env, code):
        start = time.time()
        log('execution.jsonl', dict(type='code_start', started=start, code=code))
        result = execute(env, code)
        log('execution.jsonl', dict(type='code_complete', started=start, duration=time.time()-start, code=code, stdout=result.stdout, stderr=result.stderr))
        return result
    LocalREPL.execute_code = traced_execute
    start = time.time()
    print(str(out), flush=True)
    try:
        model = RLM(backend='openai', backend_kwargs=dict(model_name=config['model'], api_key=os.environ['PARATERA_API_KEY'], base_url=config['base_url']), environment='local', max_depth=1, max_iterations=30, custom_system_prompt=prompt, logger=RLMLogger(log_dir=str(out), file_name='official'), verbose=False)
        result = model.completion(context, root_prompt=query)
        answer = str(result.response)
        (out / 'answer.txt').write_text(answer, encoding='utf-8')
        gold = json.loads((public.parent / 'evaluator_only.json').read_text(encoding='utf-8'))['answer']
        numeric = answer.strip().strip('\"\'')
        original_predicted = 'ABCD'[int(numeric)] if numeric in ('0','1','2','3') else None
        predicted, extraction_rule = extract(answer)
        summary = dict(status='completed', answer=answer, predicted=predicted, expected=gold, correct=predicted==gold, extraction_rule=extraction_rule, original_parser_predicted=original_predicted, original_parser_correct=original_predicted==gold, metric='unique explicit final choice; same archived extractor', usage=result.usage_summary.to_dict())
    except Exception as e:
        summary = dict(status='failed', error=f'{type(e).__name__}: {e}')
        (out / 'error.txt').write_text(traceback.format_exc(), encoding='utf-8')
    summary.update(duration=time.time()-start, api_calls=counter)
    write(out / 'summary.json', summary)
    if (out / 'api_calls.jsonl').exists() and (out / 'execution.jsonl').exists():
        make_view(out)
    print(json.dumps(summary, ensure_ascii=False), flush=True)

if __name__ == '__main__':
    main()
