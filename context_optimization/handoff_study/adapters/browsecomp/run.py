"""One saved BrowseComp+ task, native milestone DAG and offline corpus tools."""
from context_optimization.handoff_study.common.experiments import snapshot_code, new_run_path
from getpass import getpass
import json
import re
import threading
import time
from context_optimization.handoff_study.common.io import read, write_new, digest
from context_optimization.handoff_study.common.paths import REPO_ROOT, DATASETS_ROOT, EXPERIMENTS_ROOT, CONFIG_PATH
from context_optimization.handoff_study.common.legacy_dag import extend_original
from context_optimization.general_dag.runtime import function_tool
from context_optimization.handoff_study.common.client import Client

from context_optimization.handoff_study.common.prompts import apply_dataset_prompts, browsecomp_task

RUN_NAME = 'browsecomp-74-native-dag-milestone-01'


def corpus_tools():
    return [function_tool('search_documents',
        'Search all supplied documents by case-insensitive literal terms; all matches all terms, any matches at least one. Returns document IDs, titles and snippets, not full documents.',
        {'terms': {'type': 'array', 'items': {'type': 'string'}, 'minItems': 1},
         'match': {'type': 'string', 'enum': ['all', 'any']},
         'limit': {'type': 'integer', 'minimum': 1, 'maximum': 20}}, ['terms']),
        function_tool('read_document', 'Read a document page by ID. Continue using next_offset if present.',
        {'id': {'type': 'string'}, 'offset': {'type': 'integer', 'minimum': 0},
         'max_chars': {'type': 'integer', 'minimum': 1, 'maximum': 16000}}, ['id'])]


class Corpus:
    def __init__(self, documents):
        self.documents = {f'doc_{i:04d}': text for i, text in enumerate(documents)}
        self.lower = {i: t.lower() for i, t in self.documents.items()}

    def execute(self, name, args):
        if name == 'read_document':
            i = args.get('id')
            if i not in self.documents:
                return {'error': 'Unknown document ID'}
            start, width = args.get('offset', 0), args.get('max_chars', 12000)
            if type(start) is not int or start < 0 or type(width) is not int or not 1 <= width <= 16000:
                return {'error': 'Invalid page bounds'}
            text = self.documents[i]
            return {'id': i, 'offset': start, 'text': text[start:start+width], 'total_chars': len(text),
                    'next_offset': start+width if start+width < len(text) else None}
        if name != 'search_documents':
            raise ValueError('Unknown corpus tool')
        terms = args.get('terms')
        mode, limit = args.get('match', 'all'), args.get('limit', 8)
        if (not isinstance(terms, list) or not terms or any(not isinstance(t, str) or not t.strip() for t in terms)
                or mode not in ('all', 'any') or type(limit) is not int or not 1 <= limit <= 20):
            return {'error': 'Invalid search arguments'}
        terms = list(dict.fromkeys(t.strip().lower() for t in terms))
        found = []
        for i, text in self.lower.items():
            positions = [text.find(term) for term in terms]
            matches = sum(p >= 0 for p in positions)
            if matches == len(terms) if mode == 'all' else matches > 0:
                found.append((matches, i, positions))
        found.sort(key=lambda row: (-row[0], row[1]))
        hits = []
        for matches, i, positions in found[:limit]:
            original = self.documents[i]
            snippets = list(dict.fromkeys(original[max(0,p-100):p+300] for p in positions if p >= 0))[:5]
            title = next((s for s in original.splitlines()[:15] if s.lower().startswith('title:')), original[:120])
            hits.append({'id': i, 'title': title, 'snippets': snippets,
                         'total_chars': len(original), 'matched_terms': matches})
        return {'total_matching_documents': len(found), 'returned': hits}


def main():
    sample_path = DATASETS_ROOT / 'browsecomp/samples/browsecomp.json'
    sample = read(sample_path)
    corpus = Corpus(sample['context'])
    assert list(corpus.documents.values()) == sample['context']
    key = getpass('API credential (hidden): ').strip()
    out = new_run_path('browsecomp', RUN_NAME)
    out.mkdir(parents=True, exist_ok=False)
    snapshot_code(out, 'browsecomp')
    (out / 'provider').mkdir()
    config = read(CONFIG_PATH)['model']
    lock, failed = threading.Lock(), threading.Event()
    counts = {'environment_calls': 0}
    def execute(name, args):
        with lock:
            if counts['environment_calls'] >= 80:
                raise RuntimeError('80 corpus operation limit reached')
            counts['environment_calls'] += 1
            result = corpus.execute(name, args)
            write_new(out / ('observation_%03d.json' % counts['environment_calls']),
                      {'tool': name, 'arguments': args, 'observation': result})
            return result
    module, original_prompt, source = extend_original(corpus_tools(), execute)
    apply_dataset_prompts(module, 'browsecomp', legacy=True)
    task = browsecomp_task(sample['question'])
    write_new(out / 'config.json', {'sample_sha256': digest(sample_path), 'provenance': sample['provenance'],
              'limitations': sample['limitations'], 'worker_prompt': module.WORKER_PROMPT,
              'task': task, 'tools': corpus_tools(), 'model': config['requested_model'],
              'limits': {'per_node_turns': 32, 'global_requests': 64, 'environment_operations': 80,
                         'max_workers': 4, 'max_nodes': 12, 'max_output_tokens': 2048},
              'corpus_characters': sum(map(len, sample['context'])),
              'adaptation': 'Same 1000 documents as local RLM run. Added literal corpus search and bounded document reads; no gold IDs, answer or relevance labels exposed.'})
    client = Client(key, config, out / 'provider')
    def complete(messages, tools):
        with lock:
            if failed.is_set():
                raise RuntimeError('Earlier provider failure; no further requests')
            if len(client.calls) >= 64:
                failed.set()
                raise RuntimeError('Global request budget reached')
            payload = {'model': config['requested_model'], 'temperature': 0, 'thinking': {'type': 'disabled'},
                       'max_tokens': 2048, 'messages': messages}
            if tools:
                payload.update(tools=tools, tool_choice='auto')
            try:
                choice = client.call(payload, 'call_%03d' % (len(client.calls)+1))
                if choice.get('finish_reason') == 'length':
                    raise RuntimeError('Truncated output; no partial action executed')
                return choice['message']
            except Exception:
                failed.set()
                raise
    trace, answer, error = [], None, None
    started = time.monotonic()
    try:
        answer = module.run(task, complete, trace=trace, max_nodes=12, max_turns=32, max_workers=4)
    except Exception as exc:
        error = type(exc).__name__ + ': ' + str(exc)
    finally:
        write_new(out / 'trace.json', {'events': trace, 'answer': answer, 'error': error})
    normalized = re.sub(r'[^a-z ]', ' ', (answer or '').lower())
    # Same local name criterion as the previous RLM reproduction; no LLM judge.
    required = [w.lower() for w in sample['gold'].split() if w != 'Camille']
    report = {'answer': answer, 'error': error, 'correct': bool(answer and all(w in normalized.split() for w in required)),
              'evaluation': 'Required first and last name; optional middle name; no independent evidence judge.',
              'expected_evaluation_only': sample['gold'], 'model_calls': len(client.calls), **counts,
              'spawn_calls': sum(e['event']=='spawn' for e in trace),
              'yield_calls': sum(e['event']=='yield' for e in trace),
              'worker_nodes': [e['node'] for e in trace if e['event']=='handoff'],
              'usage': {k:sum((c.get('usage') or {}).get(k,0) for c in client.calls) for k in ('prompt_tokens','completion_tokens','total_tokens')},
              'elapsed_seconds': round(time.monotonic()-started,2)}
    write_new(out / 'result.json', report)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
