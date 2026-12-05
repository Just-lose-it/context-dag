"""Add cases21-30 to the original 20 paired runs, reusing frozen policy/transport.

python extend_to_thirty.py run|report|audit
The prior case20 rerun and cancelled whole-campaign attempt are diagnostics only.
"""
import argparse
import html
import json
import os
from pathlib import Path
import random
import shutil
import subprocess
import sys
import time
import campaign as c

OUT = c.e.HERE / 'runs/campaign_30_extension'
PREVIOUS = c.ROOT


def registry():
    # Read the frozen original registry rather than rebuilding it from the now
    # extended dataset manifest. Exactly one original result per case/arm.
    old = c.e.read(PREVIOUS / 'canonical_registry.json')
    assert len(old) == 40
    records = c.e.verify()['records']
    new = [{'case': r['case'], 'arm': arm, 'folder': str(OUT / r['case'] / arm)}
           for r in records[20:] for arm in ('general_dag', 'loop')]
    assert len(records) == 30 and len(new) == 20
    return old + new


def prepare():
    manifest = c.e.verify()
    prior = c.e.read(PREVIOUS / 'continuation/experiment.lock.json')
    config = c.e.read(c.e.HERE / 'config.json')
    assert prior['config'] == config
    for rel, sha in prior['source_hashes'].items(): assert c.e.digest(c.e.REPO / rel) == sha
    assert c.e.digest(c.e.DATA / 'versions/manifest_before_round_04.json') == prior['data_manifest_sha256']
    before = c.e.read(c.e.DATA / 'versions/manifest_before_round_04.json')
    assert manifest['records'][:20] == before['records']
    assert all(manifest['artifacts'][rel] == sha for rel, sha in before['artifacts'].items())
    selection = c.e.read(c.e.DATA / 'sampling/round_04.json')
    assert selection['selected_ids'] == [r['id'] for r in manifest['records'][20:]]
    assert not (set(selection['selected_ids']) & {r['id'] for r in before['records']})
    image = subprocess.run(['docker','image','inspect',config['base_image_tag'],'--format','{{.Id}}'],
                           capture_output=True, text=True, check=True).stdout.strip()
    assert image == prior['image_id']
    hashes = {str(p.relative_to(c.e.REPO)).replace('\\','/'): c.e.digest(p)
              for p in [*c.e.source_paths(), Path(c.__file__), Path(__file__)]}
    path = OUT / 'experiment.lock.json'
    if path.exists():
        lock = c.e.read(path)
        assert lock['source_hashes'] == hashes and lock['data_manifest_sha256'] == c.e.digest(c.e.DATA / 'manifest.json')
        assert lock['image_id'] == image and lock['config'] == config
        return lock
    rng = random.Random(config['order_seed'])
    plan = []
    for row in manifest['records'][20:]:
        arms = list(config['arms']); rng.shuffle(arms)
        plan.extend({'case': row['case'], 'arm': arm} for arm in arms)
    lock = {**prior, 'plan': plan, 'source_hashes': hashes,
            'data_manifest_sha256': c.e.digest(c.e.DATA / 'manifest.json'),
            'scope': '10 additional unseen random cases, cases21-30; one trajectory per arm; prompts and budgets unchanged',
            'sampling': selection, 'previous_registry': str(PREVIOUS / 'canonical_registry.json'),
            'started_unix': time.time(),
            'excluded_diagnostics': ['case20_dag_repeat_01', 'dag_rerun_20_01 (cancelled)']}
    OUT.mkdir(parents=True, exist_ok=False)
    c.atomic(path, lock)
    c.atomic(OUT / 'canonical_registry_30.json', registry())
    for rel in hashes:
        target = OUT / 'source_snapshot' / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(c.e.REPO / rel, target)
    return lock


def summarize(rows):
    output = {}
    for arm in ('general_dag','loop'):
        selected = [r for r in rows if r['arm'] == arm]
        output[arm] = {'n': len(selected), 'content_correct': sum(r['content_correct'] for r in selected),
            'strict_correct': sum(r['correct'] is True for r in selected),
            'valid_format': sum(r['answer_format_valid'] for r in selected),
            'tasks_with_spawn': sum(r['spawn_calls'] > 0 for r in selected),
            'spawn_calls': sum(r['spawn_calls'] for r in selected),
            'model_calls': sum(r['model_calls'] for r in selected),
            'usage': {k: sum(r['usage'][k] for r in selected) for k in ('prompt_tokens','completion_tokens','total_tokens')},
            'retries': sum(r.get('retries',0) for r in selected)}
    return output


def report():
    rows = []
    for item in registry():
        path = Path(item['folder']) / 'result.json'
        if not path.exists(): continue
        r = c.e.read(path)
        answer, method = c.explicit(r.get('answer'))
        rows.append({**r, 'explicit_answer': answer, 'extraction': method,
                     'content_correct': answer == r['expected'], 'source_folder': item['folder']})
    new = [r for r in rows if int(r['case'][:2]) > 20]
    c.atomic(OUT / 'results.json', [{k:v for k,v in r.items() if k not in ('explicit_answer','extraction','content_correct','source_folder')} for r in new])
    paired = []
    for case in sorted({r['case'] for r in rows}):
        arms = {r['arm']:r for r in rows if r['case'] == case}
        if len(arms) != 2: continue
        paired.append({'case':case, 'expected':arms['loop']['expected'],
                       **{a:{k:r[k] for k in ('explicit_answer','content_correct','correct','spawn_calls','model_calls','usage','status')}
                          for a,r in arms.items()}})
    groups = {'previous_20':summarize([r for r in rows if int(r['case'][:2]) <= 20]),
              'additional_10':summarize(new), 'all_30':summarize(rows)}
    value = {'completed_new_pairs':sum(int(p['case'][:2]) > 20 for p in paired), 'completed_total_pairs':len(paired),
             'groups':groups, 'paired':paired, 'results':rows,
             'metrics':'Explicit unique final choice accuracy and original strict JSON score separated; official labels unchanged.',
             'limitations':['First4 are exploratory; first case predates prompt-example revision.',
                 'Case01 option ambiguity previously noted; case16 original context lacks literal monotonic_sign implementation.',
                 'Original20 canonical results retained. Case20 diagnostic rerun and cancelled case01 attempt excluded.',
                 'Transport retries logged separately; rejected response tokens and unknown missing-response billing not hidden.']}
    c.atomic(OUT / 'combined_30.json',value)
    parts = ['<meta charset="utf-8"><title>CodeQA 30组对照实验</title><style>body{font:16px/1.65 system-ui;max-width:1500px;margin:30px auto}table{border-collapse:collapse}td,th{padding:8px;border:1px solid #bbb}pre{white-space:pre-wrap;overflow-wrap:anywhere}</style>',
             f"<h1>CodeQA：普通loop / general DAG，累计30组</h1><p>新增完成 {value['completed_new_pairs']}/10 组，累计 {len(paired)}/30 组。prompt、模型、工具与预算沿用上一轮；思考关闭。</p>",
             '<p>正确率按最终明确选项报告；严格JSON评分另列。原20组使用原始正式结果，第20题单独重跑不替换原结果。</p>',
             '<table><tr><th>分组</th><th>方法</th><th>选项正确</th><th>严格评分正确</th><th>发生spawn题数</th><th>模型调用</th><th>总tokens</th></tr>']
    for name, arms in groups.items():
        for arm,a in arms.items():
            parts.append(f"<tr><td>{name}</td><td>{arm}</td><td>{a['content_correct']}/{a['n']}</td><td>{a['strict_correct']}/{a['n']}</td><td>{a['tasks_with_spawn']}</td><td>{a['model_calls']}</td><td>{a['usage']['total_tokens']:,}</td></tr>")
    parts.extend(['</table><h2>逐题结果与完整轨迹</h2><table><tr><th>题目</th><th>标准</th><th>DAG选择</th><th>loop选择</th><th>DAG spawn</th><th>DAG tokens</th><th>loop tokens</th></tr>'])
    for p in paired:
        d,l = p['general_dag'],p['loop']
        link = ('trajectories/' if int(p['case'][:2]) > 20 else '../campaign_20/trajectories/') + p['case'] + '.html'
        parts.append(f"<tr><td><a href=\"{link}\">{p['case']}</a></td><td>{p['expected']}</td><td>{d['explicit_answer']} {'✓' if d['content_correct'] else '✗'}</td><td>{l['explicit_answer']} {'✓' if l['content_correct'] else '✗'}</td><td>{d['spawn_calls']}</td><td>{d['usage']['total_tokens']:,}</td><td>{l['usage']['total_tokens']:,}</td></tr>")
    parts.extend(['</table><h2>解释范围</h2><pre>',html.escape(json.dumps(value['limitations'],ensure_ascii=False,indent=2)),'</pre>',
                  '<p><a href="complete_trajectory.html">新增10题全部完整轨迹</a> · <a href="verification.json">本轮检查及额外调用消耗</a></p>'])
    (OUT/'comparison.html').write_text('\n'.join(parts),encoding='utf-8')
    print(json.dumps({'event':'progress','completed_new_pairs':value['completed_new_pairs'],'groups':groups}),flush=True)
    return value


def audit():
    config=c.e.read(OUT/'experiment.lock.json')['config']
    checks,retries=[],[]
    trajectory_dir=OUT/'trajectories';trajectory_dir.mkdir(exist_ok=True)
    for case in sorted({p['case'] for p in c.e.read(OUT/'experiment.lock.json')['plan']}):
        parts=['<meta charset="utf-8"><style>body{font:16px system-ui;max-width:1300px;margin:30px auto}pre{white-space:pre-wrap;overflow-wrap:anywhere}details{margin:12px}</style>',
               '<h1>'+case+'</h1><a href="../comparison.html">返回汇总</a>']
        def detail(title,value):
            return '<details><summary>'+html.escape(title)+'</summary><pre>'+html.escape(json.dumps(value,ensure_ascii=False,indent=2))+'</pre></details>'
        for arm in ('general_dag','loop'):
            folder=OUT/case/arm;r=c.e.read(folder/'result.json');t=c.e.read(folder/'trajectory.json')
            wires=[c.e.read(p) for p in sorted((folder/'provider').glob('call_[0-9][0-9][0-9].json'))]
            obs=[c.e.read(p) for p in sorted(folder.glob('observation_*.json'))]
            assert len(wires)==r['model_calls']<=config['max_model_calls']
            assert len(obs)==r['environment_calls']<=config['max_environment_calls']
            for i,w in enumerate(wires):
                req,raw=w['request'],w['response']
                assert raw['model']==config['model']['requested_model'] and req['thinking']=={'type':'disabled'}
                assert req['temperature']==config['temperature'] and req['max_tokens']==config['max_output_tokens']
                assert (raw['usage'].get('completion_tokens_details') or {}).get('reasoning_tokens',0)==0
                if i<len(t['requests']):
                    expected=t['requests'][i]
                    assert req['messages']==expected['messages'] and req.get('tools',[])==expected['tools']
                    assert raw['choices'][0]['message']==expected['reply']
            assert r['usage']=={k:sum(w['response']['usage'][k] for w in wires) for k in r['usage']}
            replay=None
            if r['status']=='concluded':
                calls,observations=iter(t['requests']),iter(obs)
                def complete(messages,tools):
                    expected=next(calls);assert messages==expected['messages'] and tools==expected['tools'];return expected['reply']
                def execute(name,args):
                    expected=next(observations);assert name==expected['tool'] and args==expected['arguments'];return expected['observation']
                assert c.e.policy(arm,c.e.task_text(case),complete,execute,config)==t
                assert next(calls,None) is None and next(observations,None) is None
                replay=True
            attempts=[c.e.read(p) for p in sorted(folder.glob('transport_attempts/*/attempt_[0-9][0-9][0-9].json')) if not c.e.read(p)['ok']]
            retries.extend(attempts)
            checks.append({'case':case,'arm':arm,'status':r['status'],'replay_equal':replay,'wire_usage_config_verified':True})
            parts.extend(['<hr><h2>'+arm+'</h2>',detail('原始结果',r),detail('环境',c.e.read(folder/'environment.json')),detail('完整运行事件',t['trace'])])
            for i,w in enumerate(wires,1):parts.extend(['<h3>调用'+str(i)+'</h3>',detail('完整回复',w['response']['choices'][0]),detail('完整请求与实际prompt',w['request']),detail('完整API响应',w['response'])])
            for i,o in enumerate(obs,1):parts.append(detail('环境操作'+str(i),o))
            parts.append(detail('失败的传输尝试',attempts))
        (trajectory_dir/(case+'.html')).write_text('\n'.join(parts),encoding='utf-8')
    c.atomic(OUT/'verification.json',{'checks':checks,'failed_transport_attempts':retries,
        'known_rejected_response_usage':{k:sum((r.get('usage') or {}).get(k,0) for r in retries) for k in ('prompt_tokens','completion_tokens','total_tokens')},
        'missing_response_attempts_billing_unknown':sum(r.get('usage') is None for r in retries)})
    subprocess.run([sys.executable,str(c.e.HERE/'render_run.py'),str(OUT)],check=True)
    print(json.dumps({'verified_new_arms':len(checks),'failed_transport_attempts':len(retries)}),flush=True)


def main():
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('command',choices=['run','report','audit']);args=parser.parse_args()
    if args.command=='report':report();return
    if args.command=='audit':audit();return
    lock=prepare();c.NEW=OUT
    preflight=c.e.read(c.e.DATA/'environment_preflight.json')
    assert all(any(r['case']==p['case'] and r['image_id']==lock['image_id'] for r in preflight['records']) for p in lock['plan'])
    report()
    for item in lock['plan']:
        result=c.run_arm(item,lock)
        print(json.dumps({'event':'arm_completed',**{k:result[k] for k in ('case','arm','status','spawn_calls','usage')}}),flush=True)
        report()
    assert report()['completed_new_pairs']==10
    audit()
    for rel,sha in lock['source_hashes'].items():assert c.e.digest(c.e.REPO/rel)==sha
    c.e.verify()
    secret=os.environ[lock['config']['model']['api_key_env']].encode()
    assert all(secret not in p.read_bytes() for p in OUT.rglob('*') if p.is_file())
    c.atomic(OUT/'credential_check.json',{'credential_persisted':False})


if __name__=='__main__':
    try:main()
    except c.Halt as exc:
        c.atomic(OUT/'HALTED.json',{'reason':str(exc),'time_unix':time.time()})
        raise SystemExit(str(exc))
