"""One user-authorized retry of case 07 sample 5; preserve the original timeout."""
from copy import deepcopy
from getpass import getpass
import hashlib
import json
from pathlib import Path
import shutil
import time

from . import runner
from .extend import summary


def read(path):
    return json.loads(path.read_text(encoding='utf-8'))


def main():
    root = runner.HERE / 'runs/voting5_20261221T124452184444Z'
    previous = read(root / 'protocol.json')
    saved = read(root / 'summary.json')
    if saved['completed'] != 7 or (root / 'REPLACEMENT.json').exists():
        raise ValueError('Expected the stopped seven-case batch; retry must not repeat')
    rows = deepcopy(saved['cases'])
    row = rows[-1]
    old = row['samples'][4]
    if not row['case'].startswith('07_') or old['sample_index'] != 5 or old.get('error_type') != 'TimeoutError':
        raise ValueError('Only the recorded case 07 sample 5 timeout may be replaced')
    for name, digest in previous['dependencies'].items():
        if Path(name).name not in ('extend.py',):
            runner.check_sources({name: digest})
    context_path = runner.DATA / 'cases' / row['case'] / 'public/context.txt'
    selected = previous['selection'][6]
    assert hashlib.sha256(context_path.read_bytes()).hexdigest() == selected['context_sha256']
    task = runner.task_text(row['case'])
    assert hashlib.sha256(task.encode()).hexdigest() == selected['task_sha256']
    config = previous['per_rollout_config']
    target = root / row['case'] / 'r5'
    if target.exists():
        raise ValueError('Retry directory already exists; no automatic repeated attempts')
    key = getpass('API key (not saved): ').strip()
    if not key:
        raise ValueError('Missing credential')
    shutil.copy2(__file__, root / 'replace_failed.py')
    started = time.perf_counter()
    replacement = runner.worker(5, config, key, str(target), context_path.read_text(encoding='utf-8'),
                                task, row['case'], str(runner.DATA))
    replacement['replacement_record'] = target.relative_to(root).as_posix()
    row['superseded_samples'] = [deepcopy(old)]
    row['samples'][4] = replacement
    row.update(runner.aggregate(row['samples']))
    row['correct'] = row['predicted'] is not None and row['predicted'] == row['expected']
    shutil.copy2(root / 'summary.json', root / 'summary_before_replacement.json')
    shutil.copy2(root / row['case'] / 'vote.json', root / row['case'] / 'vote_before_replacement.json')
    runner.base.write(root / row['case'] / 'vote.json', row)
    totals = summary(rows)
    totals['elapsed_seconds'] = saved['elapsed_seconds'] + time.perf_counter() - started
    runner.base.write(root / 'summary.json', totals)
    runner.base.write(root / 'REPLACEMENT.json', {'case': row['case'], 'sample_index': 5,
        'original_record': row['case'] + '/sample_05/result.json',
        'replacement_record': replacement['replacement_record'] + '/result.json',
        'original_usage': old['usage'], 'replacement_usage': replacement['usage'],
        'selected_status': replacement['status'], 'selected_correct': replacement['correct'],
        'user_authorized': 'Retry the immediately preceding timed-out trajectory once and replace its selected result; do not retry ordinary wrong answers.',
        'original_failure_retained': True, 'configuration_unchanged': True})
    print(json.dumps({'case': row['case'], 'replacement_status': replacement['status'],
                     'votes': row['counts'], 'voting5_correct': row['correct'],
                     'completed_cases': len(rows), 'cumulative_correct': totals['correct']}), flush=True)
    if replacement['status'] != 'concluded':
        raise RuntimeError('The single authorized retry also failed; no further retries were made')


if __name__ == '__main__':
    main()
