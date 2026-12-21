"""Synthetic native compiler + real isolated REPL check; no model API calls."""
import asyncio
from datetime import datetime, timezone
import hashlib
import json
from pathlib import Path
import sys
import time
import re
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parent))
from bootstrap import PACKAGE, baseline
import run
from repl_tool import ReplResource
from model import RecordedTransport
from test_recovery import Responses, completion
from prompts import repl_action
from src.utils.logger_utils import enable_logging


async def main():
    reference = baseline()
    checks = run.verify_sources()
    out = PACKAGE / 'validation' / ('docker_' + datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%S%fZ'))
    public = out / 'dataset/cases/synthetic/public'
    public.mkdir(parents=True)
    source = '# synthetic fixture\nanswer_value = 42\n'
    (public / 'context.txt').write_text(source, encoding='utf-8')
    reference.write(out / 'dataset/manifest.json', {'records': [{'case': 'synthetic',
        'context_sha256': hashlib.sha256((public / 'context.txt').read_bytes()).hexdigest()}]})
    prior_data = reference.env.DATA
    reference.env.DATA = out / 'dataset'
    config = run.configuration()
    config['max_replans'] = 2  # Synthetic feature check; not the released QA/default experiment setting.
    sandbox = reference.env.Sandbox('synthetic', config['image'], log_dir=out / 'repl')
    resource = ReplResource(sandbox, config, out)
    transport = RecordedTransport(config, 'synthetic-no-api-key', out, resource)
    failed = json.loads((Path(__file__).resolve().parent / 'fixtures/malformed_provider.json').read_text(encoding='utf-8'))['response']
    left = repl_action('import time\nsaved = 41\nprint("PROBE_START", time.time())\ntime.sleep(2)\nprint("PROBE_END", time.time())\nprint(saved)')
    right = repl_action('import time\nprint("PROBE_START", time.time())\ntime.sleep(2)\nprint("PROBE_END", time.time())\nprint(context)')
    isolated_probe = '\ntry:\n    print(saved)\nexcept NameError:\n    print("ISOLATED")'
    dependent = repl_action('left = $1\nright = $2\nprint(left["output"])\nprint(right["output"])' + isolated_probe)
    opener = Responses([failed, completion(f'1. {left}\n2. {right}\n3. {dependent}\n4. join()'),
        completion('<｜｜DSML｜｜ invoke name="join">'),
        completion('Thought: Use prior observations for another check.\nAction: Replan(Check observed value 41 plus 1)'),
        completion('1. ' + repl_action('print(41 + 1)' + isolated_probe) + '\n2. join()'),
        completion('Thought: The synthetic result is 42.\nAction: Finish(1)')])
    started = time.perf_counter()
    try:
        environment = await asyncio.to_thread(sandbox.start)
        enable_logging(False)
        compiler = run.build(transport, resource, config)
        with patch('urllib.request.build_opener', return_value=opener):
            answer = await asyncio.wait_for(compiler.arun('Synthetic fixture: 0 means 0, 1 means 42. Choose the correct digit.'), timeout=45)
        rows = sorted(resource.rows, key=lambda row: row['index'])
        intervals = [(float(re.search(r'(?m)^PROBE_START ([\d.]+)', row['observation']['output'])[1]),
                      float(re.search(r'(?m)^PROBE_END ([\d.]+)', row['observation']['output'])[1])) for row in rows[:2]]
        overlap = min(end for start, end in intervals) - max(start for start, end in intervals)
        isolated = all(re.search(r'(?m)^ISOLATED\s*$', row['observation']['output']) for row in rows[2:])
        dependencies_passed = '41' in rows[2]['observation']['output'] and source.strip() in rows[2]['observation']['output']
        report = {'passed': answer == '1' and resource.count == 4 and transport.count == 6 and len(transport.recoveries) == 2 and overlap > 0 and isolated and dependencies_passed,
                  'checks': checks, 'synthetic_only': True, 'live_model_api_calls': 0,
                  'scripted_model_responses': transport.count, 'environment_calls': resource.count,
                  'recovery_attempts': len(transport.recoveries),
                  'answer': answer, 'environment': environment,
                  'peak_active_repl_tasks': resource.peak_active,
                  'measured_execution_overlap_seconds': overlap,
                  'native_dependency_results_confirmed': dependencies_passed,
                  'isolated_namespaces_confirmed': isolated,
                  'elapsed_seconds': time.perf_counter() - started}
        reference.write(out / 'report.json', report)
        print(json.dumps({'output': str(out), **report}, ensure_ascii=False))
        if not report['passed']:
            raise RuntimeError('Synthetic integration failed')
    finally:
        try:
            await asyncio.to_thread(sandbox.close)
        finally:
            reference.env.DATA = prior_data


if __name__ == '__main__':
    asyncio.run(main())
