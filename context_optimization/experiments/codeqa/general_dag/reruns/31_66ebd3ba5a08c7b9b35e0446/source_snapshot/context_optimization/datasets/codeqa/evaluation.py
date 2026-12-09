"""CodeQA strict answer parsing and outcome scoring; no model calls."""
import json
import re


def parse_answer(answer):
    if not isinstance(answer, str):
        return None
    text = answer.strip()
    if text.startswith('```'):
        text = re.sub(r'^```(?:json)?\s*', '', text)
        text = re.sub(r'\s*```$', '', text)
    try:
        parsed = json.loads(text)
        value = parsed.get('answer') if isinstance(parsed, dict) else parsed
    except ValueError:
        value = text
    return value if isinstance(value, str) and value in 'ABCD' and len(value) == 1 else None


def score_outcome(result, expected, provider_calls):
    error = result.get('error') or ''
    provider_failure = result['status'] == 'runtime_error' and any(
        marker in error for marker in ('HTTP ', 'URLError', 'TimeoutError', 'RemoteDisconnected', 'ConnectionError'))
    eligible = not provider_failure
    predicted = parse_answer(result.get('answer'))
    return {'predicted': predicted, 'expected': expected,
            'correct': predicted == expected if eligible else None,
            'answer_format_valid': predicted is not None,
            'evaluation_eligible': eligible,
            'infrastructure_status': ('authentication_failed' if 'HTTP 401' in error else 'provider_failed') if provider_failure else 'ok',
            'successful_provider_responses': len(provider_calls),
            'usage_reported': any(c.get('usage') is not None for c in provider_calls)}
