"""Saved RLM OOLONG example through native DAG with milestone worker prompt."""
from context_optimization.handoff_study.common.experiments import snapshot_code, new_run_path
from getpass import getpass
from pathlib import Path
import json
import threading
import time
from context_optimization.handoff_study.common.io import read, write_new, digest
from context_optimization.handoff_study.common.paths import REPO_ROOT, DATASETS_ROOT, EXPERIMENTS_ROOT, CONFIG_PATH
from context_optimization.handoff_study.common.legacy_dag import extend_original
from context_optimization.handoff_study.common.client import Client
from context_optimization.handoff_study.common.prompts import apply_dataset_prompts, oolong_task


def main():
    sample_path = DATASETS_ROOT / 'oolong/samples/oolong.json'
    sample = read(sample_path)
    lines = sample['context'].splitlines(keepends=True)
    width = (len(lines) + 7) // 8
    evidence = {f'block_{i // width + 1:02d}': ''.join(lines[i:i+width]) for i in range(0, len(lines), width)}
    assert ''.join(evidence.values()) == sample['context']
    task = oolong_task(sample['question'], sample['context'], evidence, include_block_ids=False)
    module, original, source = extend_original([], None)
    # This task exposes evidence reads, not a coding sandbox.
    apply_dataset_prompts(module, 'oolong', legacy=True)
    key = getpass('API credential (hidden): ').strip()
    out = new_run_path('oolong', 'oolong-query-212-native-dag-milestone-01')
    out.mkdir(parents=True, exist_ok=False)
    snapshot_code(out, 'oolong')
    (out / 'provider').mkdir()
    config = read(CONFIG_PATH)['model']
    write_new(out / 'config.json', {'sample': str(sample_path), 'sample_sha256': digest(sample_path),
              'provenance': sample['provenance'], 'worker_prompt': module.WORKER_PROMPT,
              'finalizer_prompt': module.FINALIZER_PROMPT, 'model': config['requested_model'],
              'limits': {'per_node_turns': 32, 'global_requests': 64, 'max_nodes': 12, 'max_workers': 4, 'max_output_tokens': 8192},
              'context_characters': len(sample['context']), 'evidence_blocks': len(evidence),
              'adaptation': 'Original saved OOLONG input and prior eight-block representation; current milestone prompt, coding tool note omitted because tools are absent.'})
    client = Client(key, config, out / 'provider')
    lock = threading.Lock()
    trace = []
    def complete(messages, tools):
        with lock:
            index = len(client.calls) + 1
            if index > 64:
                raise RuntimeError('Global 64-request limit reached')
            payload = {'model': config['requested_model'], 'temperature': 0,
                       'thinking': {'type': 'disabled'}, 'max_tokens': 8192, 'messages': messages}
            if tools:
                payload.update(tools=tools, tool_choice='auto')
            choice = client.call(payload, 'call_%03d' % index)
            if choice.get('finish_reason') == 'length':
                raise RuntimeError('Truncated response; no partial tool call executed')
            return choice['message']
    started = time.monotonic()
    answer, error = None, None
    try:
        answer = module.run(task, complete, evidence=evidence, trace=trace,
                            max_nodes=12, max_turns=32, max_workers=4)
    except Exception as exc:
        error = type(exc).__name__ + ': ' + str(exc)
    finally:
        write_new(out / 'trace.json', {'task': task, 'evidence': evidence, 'events': trace, 'answer': answer, 'error': error})
    expected = sample['gold'][0]
    normalized = ' '.join((answer or '').lower().split())
    scored = normalized.startswith('answer:') and normalized.rstrip('.').endswith('description and abstract concept is ' + expected + ' numeric value')
    report = {'answer': answer, 'error': error, 'expected_evaluation_only': expected,
              'correct': scored, 'model_calls': len(client.calls),
              'spawn_calls': sum(e['event'] == 'spawn' for e in trace),
              'yield_calls': sum(e['event'] == 'yield' for e in trace),
              'worker_nodes': [e['node'] for e in trace if e['event'] == 'handoff'],
              'dag_reads': sum(e['event'] == 'observation' and e['tool'] == 'read_dag' for e in trace),
              'evidence_reads': sum(e['event'] == 'observation' and e['tool'] == 'read_evidence' for e in trace),
              'usage': {k: sum((c.get('usage') or {}).get(k, 0) for c in client.calls) for k in ('prompt_tokens','completion_tokens','total_tokens')},
              'elapsed_seconds': round(time.monotonic()-started, 2)}
    write_new(out / 'result.json', report)
    print(json.dumps(report, ensure_ascii=False), flush=True)


if __name__ == '__main__':
    main()
