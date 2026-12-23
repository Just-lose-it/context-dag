"""Extract a complete final-answer object without guessing or using evaluator data."""
import json


def extract_numeric_choice(text):
    if isinstance(text, str) and text.strip() in ('0', '1', '2', '3'):
        return text.strip()
    return None


def extract_final_json(text):
    if not isinstance(text, str):
        return None
    decoder = json.JSONDecoder()
    candidates = []
    for position, character in enumerate(text):
        if character != '{':
            continue
        try:
            obj, _ = decoder.raw_decode(text[position:])
        except ValueError:
            continue
        if (isinstance(obj, dict) and obj.get('answer') in ('A', 'B', 'C', 'D')
                and isinstance(obj.get('evidence'), str) and obj['evidence'].strip()):
            candidates.append(obj)
    if not candidates or len({obj['answer'] for obj in candidates}) != 1:
        return None
    return json.dumps(candidates[-1], ensure_ascii=False)
