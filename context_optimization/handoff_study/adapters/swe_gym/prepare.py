"""Offline preparation; never execute recorded commands or read evaluator answers."""
from context_optimization.handoff_study.common.paths import DATASETS_ROOT, EXPERIMENTS_ROOT
import hashlib
import json
from pathlib import Path
from .reviews import REVIEWS

ROOT = Path(__file__).resolve().parent
REPO_ROOT = ROOT.parents[3]
DATA = DATASETS_ROOT / 'swe_gym/selection'

def dump(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

def nodes_from_prefix(messages):
    nodes = []
    i = 2
    while i < len(messages):
        start = i
        if messages[i]['role'] == 'tool':
            raise ValueError('Orphan tool response')
        calls = messages[i].get('tool_calls') or []
        expected = {c['id'] for c in calls}
        if len(expected) != len(calls):
            raise ValueError('Duplicate invocation IDs')
        i += 1
        seen = set()
        while i < len(messages) and messages[i]['role'] == 'tool':
            cid = messages[i]['tool_call_id']
            if cid not in expected or cid in seen:
                raise ValueError('Unexpected tool response')
            seen.add(cid)
            i += 1
        if expected != seen:
            raise ValueError('Cut splits a tool-response batch')
        node_id = f'H{len(nodes)+1:03}'
        nodes.append({'id': node_id, 'sources': [nodes[-1]['id']] if nodes else [],
                      'kind': 'archived_step', 'start_message': start, 'end_exclusive': i,
                      'calls': [{'name': c['function']['name'], 'arguments': json.loads(c['function']['arguments'])} for c in calls],
                      'messages': messages[start:i]})
    return nodes

def main():
    manifest = json.loads((DATA/'manifest.json').read_text(encoding='utf-8'))
    config = json.loads((ROOT/'config.json').read_text(encoding='utf-8'))
    prompt = (ROOT/'summary_prompt.txt').read_text(encoding='utf-8')
    audit = []
    table = ['# 20 题截断评审（静态候选）', '', '索引为 raw_record.json messages 的零基索引；cut=k 保留 [0,k)，下一条为 k。main/conditional_main 均未通过现场恢复验证。人工已查看后缀审计质量，非盲选。', '', '|编号|任务|cut / 消息数|分组|较早比较点|理由与风险|', '|---|---|---|---|---|---|']
    for number, cut, group, earlier, reason, risk, facts in REVIEWS:
        meta = manifest[number-1]
        src = DATA/'cases'/meta['case']
        raw_bytes = (src/'raw_record.json').read_bytes()
        raw = json.loads(raw_bytes)
        prefix = raw['messages'][:cut]
        nodes = nodes_from_prefix(prefix)
        if earlier is not None:
            nodes_from_prefix(raw['messages'][:earlier])
        def node_for(index):
            return [n['id'] for n in nodes if n['start_message'] <= index < n['end_exclusive']]
        findings = []
        for idx, status, fact in facts:
            assert idx < cut
            findings.append({'text': fact, 'epistemic_status': status, 'message_indices': [idx], 'node_ids': node_for(idx)})
        summary = {'provenance': 'human_prefix_grounded_draft_NOT_model_output',
                   'goal_and_constraints': [{'text':'Continue the original task at the supplied checkpoint; preserve its scope and repository-test constraints.', 'epistemic_status':'observed', 'message_indices':[1], 'node_ids':[]}],
                   'verified_findings': findings,
                   'changes_and_attempts': 'See applied edits and failed attempts above; historical observations are not fresh verification.',
                   'current_blocker': findings[-1],
                   'uncertainties': ['The restored environment has not been verified locally.', 'No overall repair correctness is established by this handoff memo.'],
                   'next_questions': ['Which parts of the original requirements remain unmet at this checkpoint?', 'What minimal source change or diagnostic check addresses the current evidence?', 'What tests exercise the actual modified API and preserve existing behavior?']}
        case_dir = DATASETS_ROOT / 'swe_gym/prepared'/meta['case']
        bundle = {'instance_id':meta['instance_id'], 'cut':cut,
                  'original_task':raw['messages'][1]['content'],
                  'source_system':raw['messages'][0]['content'],
                  'history_nodes':nodes, 'summary_draft':summary,
                  'environment_tools':raw['tools'],
                  'environment_verified':False}
        dump(case_dir/'bundle.json', bundle)
        dump(case_dir/'summary_draft.json',summary)
        dump(case_dir/'summary_request.json', {'model_config':config['model'], 'max_output_tokens':config['summary']['max_output_tokens'], 'messages':[{'role':'system','content':prompt},{'role':'user','content':json.dumps({'original_task':bundle['original_task'],'history_nodes':nodes},ensure_ascii=False)}]})
        (case_dir/'task.txt').write_text(bundle['original_task'],encoding='utf-8')
        actions = [{'node_id':n['id'],'calls':n['calls']} for n in nodes if n['calls']]
        dump(case_dir/'replay_plan.json',{'status':'NOT_EXECUTED_NOT_NATIVE_REPLAY_FORMAT','base_commit':meta['base_commit'],'repo':meta['repo'],'actions':actions,'warning':'Restore actual checkpoint in isolation; failed calls, undo state and runtime resets require inspection. Do not execute blindly.'})
        row={'number':number,'case':meta['case'],'cut':cut,'last_included_message':cut-1,'group':group,'earlier_comparison_cut':earlier,'reason':reason,'risk':risk,'nodes':len(nodes),'raw_sha256':hashlib.sha256(raw_bytes).hexdigest(),'prefix_sha256':hashlib.sha256(json.dumps(prefix,sort_keys=True).encode()).hexdigest(),'prefix_characters':len(json.dumps(prefix)), 'source_suffix_tool_calls_for_audit_only':sum(len(m.get('tool_calls') or []) for m in raw['messages'][cut:]),'environment_verified':False}
        dump(case_dir/'review_evaluator_only.json',row)
        audit.append(row)
        table.append(f"|{number:02}|{meta['instance_id']}|{cut}/{len(raw['messages'])}|{group}|{earlier or '—'}|{reason} {risk}|")
    dump(DATASETS_ROOT / 'swe_gym/cuts.json',audit)
    (DATASETS_ROOT / 'swe_gym/review.md').write_text('\n'.join(table)+'\n',encoding='utf-8')
    dump(DATASETS_ROOT / 'swe_gym/validation.json',{'cases':len(audit),'all_cut_batches_complete':True,'all_draft_citations_before_cut':True,'summary_requests_prefix_only':True,'real_environment_replays':0,'model_summary_calls':0,'real_continuation_calls':0})
    print(json.dumps({'prepared':len(audit),'groups':{g:sum(x['group']==g for x in audit) for g in sorted({x['group'] for x in audit})}}))

if __name__ == '__main__':
    main()
