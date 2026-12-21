"""Audit a completed voting pilot using recorded requests only; no model calls."""
import argparse
import hashlib
import json
from pathlib import Path
from .runner import aggregate, summarize


def audit(root):
    root = Path(root)
    protocol = json.loads((root / 'protocol.json').read_text(encoding='utf-8'))
    summary = json.loads((root / 'summary.json').read_text(encoding='utf-8'))
    problems = []
    checked_requests = 0
    checked_files = 0
    cases = summary['cases']
    if len(cases) != len(protocol['selection']):
        problems.append('Incomplete case count')
    for name, digest in protocol['source_hashes'].items():
        if hashlib.sha256((root / name).read_bytes()).hexdigest() != digest:
            problems.append('Root source snapshot differs: ' + name)
    if (root / 'orchestrator_source.json').exists():
        extra = json.loads((root / 'orchestrator_source.json').read_text(encoding='utf-8'))
        if hashlib.sha256((root / extra['file']).read_bytes()).hexdigest() != extra['sha256']:
            problems.append('Supplemental orchestrator source differs')
    for case in cases:
        processes = set()
        if len(case['samples']) != 3:
            problems.append('Expected three samples: ' + case['case'])
        for sample in case['samples']:
            processes.add(sample['worker_pid'])
            folder = root / case['case'] / ('sample_%02d' % sample['sample_index'])
            saved = json.loads((folder / 'result.json').read_text(encoding='utf-8'))
            if saved != {k: v for k, v in sample.items() if k not in ('sample_index', 'worker_pid')}:
                problems.append('Sample summary differs: ' + str(folder))
            hashes = json.loads((folder / 'hashes.json').read_text(encoding='utf-8'))
            for name, digest in hashes.items():
                checked_files += 1
                if hashlib.sha256((folder / name).read_bytes()).hexdigest() != digest:
                    problems.append('Sample hash differs: ' + str(folder / name))
            task = json.loads((folder / 'task.json').read_text(encoding='utf-8'))['task']
            selected = next(row for row in protocol['selection'] if row['case'] == case['case'])
            if hashlib.sha256(task.encode()).hexdigest() != selected['task_sha256']:
                problems.append('Task differs: ' + str(folder))
            environment = json.loads((folder / 'environment.json').read_text(encoding='utf-8'))
            if environment['gold_mounted'] or environment['network'] != 'none' or environment['llm_helpers_enabled']:
                problems.append('Environment isolation differs: ' + str(folder))
            if environment['context_sha256'] != selected['context_sha256']:
                problems.append('Context differs: ' + str(folder))
            calls = [json.loads(path.read_text(encoding='utf-8')) for path in sorted((folder / 'provider').glob('*.json'))]
            usage = {key: 0 for key in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
            for call in calls:
                checked_requests += 1
                request = call['request']
                if (request.get('temperature') != 1.0 or request.get('top_p') != 0.9
                    or request.get('thinking') != {'type': 'disabled'}
                    or request.get('model') != protocol['config']['model']):
                    problems.append('Request parameters differ: ' + str(folder))
                if 'response' not in call:
                    problems.append('Provider error recorded: ' + str(folder))
                    continue
                if call['response'].get('model') != protocol['config']['model']:
                    problems.append('Response model differs: ' + str(folder))
                for key in usage:
                    usage[key] += call['response'].get('usage', {}).get(key, 0) or 0
            if usage != sample['usage'] or len(calls) != sample['model_calls']:
                problems.append('Usage or request count differs: ' + str(folder))
        if len(processes) != 3:
            problems.append('Expected three independent worker processes: ' + case['case'])
        voted = aggregate(case['samples'])
        if any(case[key] != value for key, value in voted.items()):
            problems.append('Vote does not replay: ' + case['case'])
        if case['correct'] != (case['predicted'] is not None and case['predicted'] == case['expected']):
            problems.append('Vote score differs: ' + case['case'])
    replay = summarize(cases, len(protocol['selection']))
    for key, value in replay.items():
        if summary[key] != value:
            problems.append('Aggregate differs: ' + key)
    return {'passed': not problems, 'problems': problems, 'questions': len(cases),
            'rollouts': sum(len(case['samples']) for case in cases),
            'checked_requests': checked_requests, 'checked_hashed_files': checked_files,
            'correct': summary['correct'], 'usage': summary['usage']}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('root', type=Path)
    args = parser.parse_args()
    result = audit(args.root)
    (args.root / 'audit.json').write_text(json.dumps(result, ensure_ascii=False, indent=2), encoding='utf-8')
    print(json.dumps(result, ensure_ascii=True))
    if not result['passed']:
        raise SystemExit(1)


if __name__ == '__main__':
    main()
