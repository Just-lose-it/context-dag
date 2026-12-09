"""Local recorded execution with RLM-style truncated-response continuation."""
from copy import deepcopy
import os
import time
from run_codeqa_retry import experiment as E
from context_optimization._local.general_dag_continuation.general_dag.response_utils import extract_final_json


def run_arm(case, arm, out, config, image_id, *, client_factory=E.Client):
    out.mkdir(parents=True, exist_ok=False)
    key = os.environ.get(config['model']['api_key_env'], '').strip()
    if not key:
        raise RuntimeError('Missing credential environment variable; no API request sent')
    sandbox = E.Sandbox(case, image_id)
    (out / 'provider').mkdir()
    client = client_factory(key, config['model'], out / 'provider')
    started = time.monotonic()
    try:
        E.write(out / 'environment.json', sandbox.start())
        observations = []
        def execute(name, args):
            result = sandbox.execute(name, args)
            observations.append({'tool': name, 'arguments': deepcopy(args), 'observation': result})
            E.write(out / ('observation_%03d.json' % len(observations)), observations[-1])
            return result
        def complete(messages, tools):
            payload = {'model': config['model']['requested_model'], 'temperature': config['temperature'],
                       'thinking': config['thinking'], 'max_tokens': config['max_output_tokens'], 'messages': messages}
            if tools:
                payload.update(tools=tools, tool_choice='auto')
            E.write(out / ('request_%03d.json' % (len(client.calls) + 1)), payload)
            label = 'call_%03d' % (len(client.calls) + 1)
            choice = client.call(payload, label)
            E.prune_completed_request(out, label)
            reply = deepcopy(choice['message'])
            if choice.get('finish_reason') == 'length':
                reply['_truncated'] = True
            return reply
        result = E.policy(arm, E.task_text(case), complete, execute, config)
        raw_answer = result['answer']
        normalized = extract_final_json(raw_answer)
        expected = E.read(E.DATA / 'cases' / case / 'evaluator_only.json')['answer']
        raw_score = E.score_outcome(result, expected, client.calls)
        result['raw_answer'] = raw_answer
        if normalized is not None:
            result['answer'] = normalized
        E.write(out / 'trajectory.json', result)
        usage = {k: sum((r.get('usage') or {}).get(k, 0) for r in client.calls)
                 for k in ('prompt_tokens', 'completion_tokens', 'total_tokens')}
        summary = {k: v for k, v in result.items() if k not in ('trace', 'requests')}
        summary.update(case=case, arm=arm, **E.score_outcome(result, expected, client.calls),
                       raw_correct=raw_score['correct'], raw_predicted=raw_score['predicted'],
                       raw_answer_format_valid=raw_score['answer_format_valid'],
                       final_json_extracted=normalized is not None,
                       truncated_responses=sum(c.get('finish_reason') == 'length' for c in client.calls),
                       usage=usage, elapsed_seconds=round(time.monotonic() - started, 3), retries=0,
                       provider_models=sorted({c.get('model', '') for c in client.calls}))
        E.write(out / 'result.json', summary)
        return summary
    finally:
        E.write(out / 'provider_usage.json', client.calls)
        sandbox.close()
