"""One preselected MuSiQue diagnostic through the generic subgoal protocol."""
import argparse
from getpass import getpass
import json
from pathlib import Path
import time
from context_optimization.handoff_study.general_dag_experiment import driver
from context_optimization.general_dag import runtime as subgoal_runtime
from context_optimization.handoff_study.general_dag_experiment.supervised_run import ControllerStop
from context_optimization.general_dag.runtime import function_tool
from context_optimization.handoff_study.live_preflight import Client
from benchmarks.musique.run import convert, score


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--output', type=Path, required=True)
    args = parser.parse_args()
    root = driver.HERE.parents[2]
    bench = root / 'benchmarks/musique'
    selected = json.loads((bench/'selection_multilevel.json').read_text(encoding='utf-8'))['ids']['branch_4hop3'][0]
    item = next(json.loads(line) for line in (driver.ROOT/'datasets/musique/data/musique_ans_v1.0_dev.jsonl').open(encoding='utf-8') if json.loads(line)['id'] == selected)
    assert item.get('answerable', True) and len(item['paragraphs']) == 20 and selected.startswith('4hop3__')
    public = convert(item)
    docs = {title.split()[0]: {'id': title.split()[0], 'title': title, 'text': text[0]} for title, text in public['context']}
    tools = [function_tool('read_document', 'Read a supplied paragraph by ID.', {'id': {'type': 'string'}}, ['id']),
             function_tool('search_documents', 'Search supplied paragraph titles and text by literal phrase.', {'query': {'type': 'string'}}, ['query'])]
    out = args.output
    out.mkdir(parents=True, exist_ok=False)
    review = out.with_name(out.name+'.review'); review.mkdir(exist_ok=False)
    task = ('Answer the question using only the 20 supplied paragraphs. Return a JSON object '
            'with answer and sp, where sp is a list of ["P<idx> <title>", 0] pairs identifying all supporting paragraphs.\n'
            'Question: '+public['question']+'\nParagraph index:\n'+json.dumps([{'id': d['id'], 'title': d['title']} for d in docs.values()]))
    def execute(name, arguments):
        if name == 'read_document': return docs.get(arguments['id'], {'error': 'Unknown paragraph ID'})
        query = arguments['query'].casefold()
        return [d for d in docs.values() if query in (d['title']+' '+d['text']).casefold()]
    module = subgoal_runtime.build(tools, execute)
    module.WORKER_PROMPT = module.WORKER_PROMPT.removesuffix('\n'+subgoal_runtime.TOOL_NOTE)
    module.WORKER_PROMPT += '\nUse read_document and search_documents to inspect the supplied paragraphs.'
    module.FINALIZER_PROMPT += ' Return only the answer and sp JSON object required by original_task.'
    driver.write_new(out/'config.json', {'id': selected, 'group': 'branch_4hop3', 'question': public['question'],
                    'worker_prompt': module.WORKER_PROMPT, 'task': task, 'tools': tools,
                    'selection': 'First previously fixed development diagnostic; not a held-out evaluation.',
                    'data_sha256': driver.digest(driver.ROOT/'datasets/musique/data/musique_ans_v1.0_dev.jsonl'),
                    'gold_exposed': False, 'limits': {'requests':64,'turns_per_node':32,'nodes':12}})
    key = getpass('API credential (hidden): ').strip()
    config = driver.read(driver.ROOT/'config.json')['model']
    (out/'provider').mkdir(exist_ok=False)
    client = Client(key, config, out/'provider')
    index = 0
    def complete(messages, schemas):
        nonlocal index
        if index >= 64: raise RuntimeError('Global request budget exhausted')
        index += 1
        payload = {'model': config['requested_model'], 'temperature':0,'thinking':{'type':'disabled'},
                   'max_tokens':2048, 'messages':messages}
        if schemas: payload.update(tools=schemas,tool_choice='auto')
        driver.write_new(out/f'request_{index:03d}.json',payload)
        choice = client.call(payload, f'call_{index:03d}')
        reply = choice['message']
        driver.write_new(review/f'pending_{index:03d}.json', {'context':messages[1], 'reply':reply, 'no_tools':not schemas})
        decision = review/f'decision_{index:03d}.txt'
        deadline = time.monotonic()+600
        while not decision.exists():
            if time.monotonic()>deadline or (review/'STOP.txt').exists(): raise ControllerStop('Review stopped')
            time.sleep(.2)
        if decision.read_text(encoding='utf-8').strip() != 'allow': raise ControllerStop('Scope/protocol drift')
        if choice.get('finish_reason') == 'length': raise RuntimeError('Truncated response')
        return reply
    trace=[]; answer=None; error=None
    try: answer=module.run(task,complete,trace=trace,max_turns=32,max_nodes=12,max_workers=1)
    except (Exception,ControllerStop) as exc: error=type(exc).__name__+': '+str(exc)
    finally:
        driver.write_new(out/'trace.json',{'events':trace,'answer':answer,'error':error})
        prediction = None
        if answer:
            try: prediction=json.loads(answer.strip().removeprefix('```json').removesuffix('```').strip())
            except ValueError: pass
        report={'id':selected,'question':public['question'],'answer':answer,'error':error,
                'score':score(prediction,item) if isinstance(prediction,dict) else None,
                'scoring':'Existing repository paragraph-support EM, answer EM and joint EM; not official F1.',
                'model_calls':len(client.calls),'spawn_calls':sum(e['event']=='spawn' for e in trace),
                'summary_calls':sum(e['event']=='summary_request' for e in trace),
                'nodes':[e['node'] for e in trace if e['event']=='handoff'],
                'usage':{k:sum((c.get('usage') or {}).get(k,0) for c in client.calls) for k in ('prompt_tokens','completion_tokens','total_tokens')}}
        driver.write_new(out/'result.json',report)
        print(json.dumps(report,ensure_ascii=False),flush=True)


if __name__ == '__main__': main()
