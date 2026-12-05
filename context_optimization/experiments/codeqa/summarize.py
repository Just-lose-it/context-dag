"""Summarize completed paired runs without making model calls."""
import argparse
import json
from pathlib import Path


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('run', type=Path)
    args = p.parse_args()
    rows = json.loads((args.run / 'results.json').read_text(encoding='utf-8'))
    report = []
    for row in rows:
        directory = args.run / row['case'] / row['arm']
        calls = json.loads((directory / 'provider_usage.json').read_text(encoding='utf-8'))
        report.append({k: row.get(k) for k in (
            'case', 'arm', 'status', 'infrastructure_status', 'evaluation_eligible',
            'predicted', 'expected', 'correct', 'model_calls', 'environment_calls',
            'summary_calls', 'finalizer_calls', 'spawn_calls', 'nodes', 'usage', 'elapsed_seconds')})
        report[-1]['cached_prompt_tokens'] = sum(
            (c.get('usage') or {}).get('prompt_tokens_details', {}).get('cached_tokens', 0) for c in calls)
        report[-1]['successful_provider_responses'] = len(calls)
    payload = {'rows': report, 'note': 'Small diagnostic sample; not evidence of statistical superiority. '
               'Prompt tokens include repeated conversation inputs; cached tokens are reported separately. '
               'Authentication/provider failures are not scored as wrong answers.'}
    output = args.run / 'paired_report.json'
    output.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')
    print(json.dumps(payload, ensure_ascii=False, indent=2))


if __name__ == '__main__':
    main()
