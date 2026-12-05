"""Summarize completed arms without changing their frozen execution inputs."""
import hashlib
import json
from pathlib import Path
import re

ROOT=Path(__file__).resolve().parent
OUT=ROOT/'runs/pydantic-8511-five-arm-v1'
def read(p):return json.loads(p.read_text(encoding='utf-8'))
config=read(OUT/'experiment.lock.json')
if not (OUT/'execution_finished.json').exists():raise RuntimeError('All five arms must finish before reporting')
summary_usage=read(OUT/'summary/usage.json')
summary_cost=sum(u['usage']['total_tokens'] for u in summary_usage)
bundle=read(ROOT/'prepared'/config['case']/'bundle.json')
archived_paths={c['arguments']['path'] for n in bundle['history_nodes'] for c in n['calls'] if c['name']=='str_replace_editor' and c['arguments'].get('command')=='view'}
rows=[]
for method in config['methods']:
 folder=OUT/method;m=read(folder/'metrics.json');usage=read(folder/'usage.json');observations=read(folder/'observations.json')
 continuation=read(folder/'continuation.json') if (folder/'continuation.json').exists() else {}
 histories=[x for x in continuation.get('trace',[]) if x.get('tool')=='read_history']
 views=[o['arguments']['path'] for o in observations if o['tool']=='str_replace_editor' and o['arguments'].get('command')=='view']
 source=folder/'candidate.patch';patch=source.read_text(encoding='utf-8')
 changes=(folder/'all_changes.patch').read_text(encoding='utf-8')
 modified_tests=re.findall(r'^diff --git a/(tests/\S+) b/',changes,re.M)
 first_edit_call=None;tokens_to_first_edit=0
 for j,record_path in enumerate(sorted(folder.glob('call_[0-9][0-9][0-9].json')),1):
  record=read(record_path);tokens_to_first_edit+=record['response'].get('usage',{}).get('total_tokens',0)
  calls=record['response']['choices'][0]['message'].get('tool_calls',[])
  if any(c['function']['name']=='str_replace_editor' and json.loads(c['function']['arguments']).get('command') in ('str_replace','insert') and '/pydantic/' in json.loads(c['function']['arguments']).get('path','') for c in calls):
   first_edit_call=j;break
 optional_dependency_events=[{'arguments':o['arguments'],'evidence':str(o['result'])[:1800]} for o in observations if 'ModuleNotFoundError' in str(o['result']) or 'fixture \'benchmark\' not found' in str(o['result'])]
 score=m['score'];cost=summary_cost if method.startswith('summary') else 0
 row={'method':method,**m,'strict_success':bool(score.get('all_official_passed') and score.get('original_reproduction_passed') and not modified_tests),
 'summary_generation_tokens_charged':cost,'per_handoff_total_tokens':m['total_tokens']+cost,
 'cached_input_tokens':sum(u['usage'].get('prompt_tokens_details',{}).get('cached_tokens',0) for u in usage),
 'reasoning_tokens':sum(u['usage'].get('completion_tokens_details',{}).get('reasoning_tokens',0) for u in usage),
 'history_requests':[h['arguments'] for h in histories],
 'editor_view_count':len(views),'editor_views_of_archived_paths':sum(v in archived_paths for v in views),
 'within_arm_repeated_editor_paths':len(views)-len(set(views)),
 'test_modification_violations':modified_tests,'product_patch_sha256':hashlib.sha256(source.read_bytes()).hexdigest(),
 'optional_dependency_events':optional_dependency_events,
 'first_product_editor_call':first_edit_call,'tokens_through_first_product_editor_call':tokens_to_first_edit if first_edit_call else None,
 'product_changed_files':re.findall(r'^diff --git a/(\S+) b/',patch,re.M)}
 rows.append(row)
report={'case':config['case'],'cut':config['cut'],'repetitions':1,'summary_generation_tokens':summary_cost,
 'actual_campaign_total_tokens':summary_cost+sum(r['total_tokens'] for r in rows),
 'per_handoff_accounting':'Full summary generation charged to each summary arm, although actual campaign generates it only once.',
 'strict_success_criterion':config['success_criterion'],'rows':rows,
 'limitations':['One task and one run per arm; no statistical method ranking.','Re-reading can be useful verification; editor-path overlap is descriptive, not a waste metric. Shell source reads are excluded from this overlap count.','Raw token counts are not monetary costs; provider cached input is recorded separately.','Manual summary evidence corrections retained alongside raw summary.','Portable Python 3.10 image only; not a cross-version or full project test suite.']}
(OUT/'comparison.json').write_text(json.dumps(report,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')
names={'no_history':'不传历史','full_history':'完整历史','summary_verbose':'摘要＋按需完整历史','summary_only':'只有摘要','summary_nodes':'摘要＋选择历史节点'}
lines=['# Pydantic 10 号题：五种交接方式首轮比较','',
 '日期：2026-12-02（Asia/Shanghai）。交接点 cut=18，固定镜像、同一模型与参数，每种方法一次独立运行；三种摘要方法共用冻结摘要。', '',
 '## 结果','',
 '|方式|严格成功|官方测试通过|原始复现|模型调用|环境操作|历史查询|续跑 tokens|含摘要生成 tokens|',
 '|---|---|---:|---|---:|---:|---:|---:|---:|']
for r in rows:
 s=r['score'];passed=s.get('tests',0)-s.get('failures',0)-s.get('errors',0)-s.get('skipped',0)
 lines.append(f"|{names[r['method']]}|{'是' if r['strict_success'] else '否'}|{passed}/{s.get('tests',0)}|{'通过' if s.get('original_reproduction_passed') else '未通过'}|{r['model_calls']}|{r['environment_calls']}|{r['history_calls']}|{r['total_tokens']:,}|{r['per_handoff_total_tokens']:,}|")
lines += ['',f'摘要生成消耗 {summary_cost:,} tokens。整个本次实验实际总计 {report["actual_campaign_total_tokens"]:,} tokens（摘要只实际生成一次）。表中每次交接口径向每个摘要方法计入完整摘要生成成本；不把三次重复记账误算成真实 API 调用成本。此前 mypy 调试成本不计入本次比较。', '',
 '## 冻结与评分','',
 '- 每组最多 24 轮模型调用、30 次环境操作；检索组最多 6 次历史调用。输出上限 2048 tokens，无输入总 token 提前截断；按实际输入计成本。所有组同一规则，不追加预算、不重跑挑选结果。',
 '- 每组新建相同镜像 ID 的无网络容器，不继承其他组修改。原题与工作区相同，只有历史表示和查询权限不同。',
 '- 只在独立评估容器应用产品补丁和官方 test_patch；运行全部 169 个指定官方测试，再单独检查镜像内未被 agent 修改的原始复现。严禁以 agent 的 finish 或自写测试替代独立评分。',
 '- 摘要原稿和人工证据校对保留；校对只读交接前前缀。Pydantic 参考源代码补丁未提供给模型。',
 '- `experiment.lock.json` 保存镜像 ID、顺序、预算及输入和执行器 SHA256。', '',
 '## 调用与探索记录','', '|方式|停止状态|历史请求|编辑器查看／其中查看历史已读路径|缓存输入 tokens|', '|---|---|---|---:|---:|']
for r in rows:
 lines.append(f"|{names[r['method']]}|{r['stop_status']}|{json.dumps(r['history_requests'],ensure_ascii=False)}|{r['editor_view_count']} / {r['editor_views_of_archived_paths']}|{r['cached_input_tokens']:,}|")
lines += ['', '“历史已读路径”仅是显式编辑器 view 的路径重合统计，不含 shell 阅读，也不等同于无效重复劳动。模型可能需要确认当前源码状态。更细的重复探索结论需结合 observations 与 continuation 逐条判断。', '',
 '## 本轮解释','',
 '五组补丁都通过统一严格评分。不传历史组达到 30 次环境操作上限后停止，其余四组由模型自然给出最终回答；停止方式与补丁评分分开记录。', '',
 '两个可检索组均没有调用 read_history，不能把它们之间或与纯摘要组的成本差异解释为历史检索收益。该题能验证执行链路，但没有产生检索行为方面的效果证据。', '',
 '三种摘要组的最初若干操作都重新读取了复现文件、dataclasses.py 与 fields.py；不是完全照单接受摘要。完整历史组也再次查看关键源码，并做了更多边界条件检查。不传历史组到第 14 次模型调用才首次通过编辑器修改产品文件，其余组在第 6–7 次；该指标只是本次路径记录，不证明重新阅读没有价值。', '',
 '纯摘要和选择节点组主动扩展到全项目测试，遇到超出指定测试范围的可选依赖及既有失败；这也增加了成本。下一轮应先在所有方法的公共说明中统一给出已验证的任务测试入口，单独记录扩展测试行为，然后再冻结新版协议。当前结果不改写、不重跑选优。', '',
 '建议下一步选择对上游信息更有依赖的任务，并做少量配对重复；目前不宜直接把六题共三十组结果当成方法排名。首次模型编辑前后的累计 token、缓存输入、所有工具轨迹已保留，便于进一步定位开销。', '',
 '## 适用范围','',
 '指定 169 个官方任务测试的依赖已验证；模型自行扩大到全项目测试时，可能遇到 cloudpickle、benchmark 等可选依赖缺失。这些事件逐组保存在 comparison.json 的 optional_dependency_events 中。运行中未安装新依赖，五组镜像保持一致；但额外测试选择会影响各组成本，不能把所有耗费差异单独归因于历史压缩。', '',
 '这是一题一次的流程验证。即使某方法本次更省 token，也不能据此断言它普遍更优，或把单次通过当成稳定成功率。缓存命中影响费用，raw tokens 不能直接换算为金额。测试只覆盖该便携 Python 3.10 环境及指定范围，不能推断所有 Python 版本均正确。', '',
 'mypy 对照诊断已发现：模型补丁虽然通过官方目标测试，但原始复现仍超时；参考补丁在相同环境约 4 秒完成。因此后续坚持官方测试与原始复现双重标准。详见 `../mypy-timeout-diagnosis-v1/conclusion.md`。', '',
 '机器可读汇总：comparison.json；各方法目录保留实际请求与响应、工具观察、产品补丁、官方 JUnit、原始复现输出及成本。']
(OUT/'report.md').write_text('\n'.join(lines)+'\n',encoding='utf-8')
print(json.dumps({'actual_campaign_total_tokens':report['actual_campaign_total_tokens'],'rows':[{k:r[k] for k in ['method','strict_success','total_tokens','per_handoff_total_tokens','model_calls','history_calls']} for r in rows]}),flush=True)
