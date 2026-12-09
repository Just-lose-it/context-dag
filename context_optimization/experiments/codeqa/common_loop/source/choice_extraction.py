"""Gold-independent final-choice extraction shared across the comparison reports."""
import json
import re


def label(value):
    if isinstance(value,int) and not isinstance(value,bool) and 0<=value<=3:
        return 'ABCD'[value]
    if isinstance(value,str):
        value=value.strip()
        if value in ('A','B','C','D'):return value
        if value in ('0','1','2','3'):return 'ABCD'[int(value)]
    return None


def object_pairs(pairs):
    result={}
    for key,value in pairs:
        if key=='answer' and key in result and result[key]!=value:
            raise ValueError('Conflicting duplicate answer keys')
        result[key]=value
    return result


def extract(answer):
    if not isinstance(answer,str):return None,'no_final_answer'
    text=answer.strip().strip('\"\'')
    direct=label(text)
    if direct:return direct,'bare_choice'
    text=text.replace('**','')
    candidates=[]
    final_pattern=r'(?m)^\s*FINAL\(\s*[\"\']?([A-D0-3])[\"\']?\s*\)'
    if re.match(final_pattern,text):
        candidates.extend((label(x),'leading_FINAL') for x in re.findall(final_pattern,text))
    # Do not mine still-running REPL analysis for an answer field or a number.
    if '```repl' in text and not candidates:return None,'unfinished_repl_analysis'
    decoder=json.JSONDecoder(object_pairs_hook=object_pairs)
    duplicate_conflict=False
    for match in re.finditer(r'\{',text):
        try:obj,_=decoder.raw_decode(text[match.start():])
        except json.JSONDecodeError:continue
        except ValueError:
            duplicate_conflict=True
            continue
        if isinstance(obj,dict) and label(obj.get('answer')):
            candidates.append((label(obj['answer']),'json_answer_field'))
    if duplicate_conflict:return None,'conflicting_answer_fields'
    phrase=r'(?i)(?:the\s+correct\s+answer\s+is|final\s+answer\s*[:：]|最终答案\s*[:：]|答案\s*[:：])\s*[\(\[（]?\s*([A-D0-3])(?=\s|[\)\]）.,。]|$)'
    candidates.extend((label(x.upper()),'explicit_answer_phrase') for x in re.findall(phrase,text))
    leading=re.match(r'^([A-D0-3])\s*[:.)]\s+',text)
    if leading:
        candidates.extend((label(x),'leading_choice_label') for x in re.findall(r'(?m)^\s*([A-D0-3])\s*[:.)]\s+',text))
    choices={c for c,_ in candidates if c}
    if len(choices)==1:
        return next(iter(choices)),'+'.join(sorted({rule for _,rule in candidates}))
    return None,'conflicting_choices' if choices else 'no_unambiguous_final_choice'
