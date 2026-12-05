"""Build the manually curated set from temporary API records; never execute traces."""
from pathlib import Path
import collections
import csv
import hashlib
import json
import re
import sys
from datetime import datetime, timezone

sys.stdout.reconfigure(encoding='utf-8')
ROOT=Path(__file__).resolve().parent
SELECTION=[
 (5418,'表格与数据处理','低','XML 注释与解析边界','短轨迹；从 XML 解析器局部逻辑到最小验证，作为基线。'),
 (4907,'表格与数据处理','中','查询列名与内置函数冲突','需要保留查询引擎、列名与预期错误行为，考察细节交接。'),
 (5058,'表格与数据处理','高','时间差分组中位数与缺失值','多轮复现、修改与返工；考察 NaT、dtype 和聚合语义的保留。'),
 (4972,'表格与数据处理','高','Arrow 整数转字符串出现小数','长距离源码检索与多次修正；考察整数、缺失值和 Arrow 类型信息。'),
 (4404,'数值计算与机器学习','低','拼接数组的 axis=None 兼容性','小范围 NumPy 兼容修复，与梯度、元数据类任务区分。'),
 (4543,'数值计算与机器学习','中','最小二乘残差的二维情形','线性代数形状约束，适合检查摘要是否遗漏输入维度。'),
 (402,'数值计算与机器学习','中','SSIM 损失无法传播梯度','需要保留 requires_grad 与计算图约束，而不仅是输出数值。'),
 (5731,'数值计算与机器学习','高','图像读写前后元数据不一致','较长读写链路与多轮诊断，考察空间元数据和历史证据。'),
 (1140,'类型系统与数据模型','低','to_snake 命名转换边界','字符串命名规则的局部修复，适合快速试验。'),
 (889,'类型系统与数据模型','中','dataclass 字段 repr=False 失效','检查字段配置如何传播到表示行为，区别于命名转换。'),
 (100,'类型系统与数据模型','中','泛型 Protocol 运算符触发崩溃','从错误调用复现程序到正确运行类型检查器，并修复缩进错误，保留真实返工。'),
 (4735,'类型系统与数据模型','高','为序列化方法传递 context','功能扩展及跨接口上下文传递，适合较复杂的交接。'),
 (3735,'云 API 与状态语义','低','SESv2 将邮件主题误作正文','最短的完整收尾轨迹之一，提供低成本基线。'),
 (3712,'云 API 与状态语义','中','IoT 二进制载荷触发解码错误','文本与字节的协议边界，与邮件字段映射不同。'),
 (3842,'云 API 与状态语义','中','DynamoDB 索引投影返回多余属性','需保留 INCLUDE、KEYS_ONLY 与表字段之间的语义。'),
 (3957,'云 API 与状态语义','高','DynamoDB ADD 数值精度','多轮长轨迹，考察 Decimal、浮点误差及复现证据。'),
 (5864,'配置与开发工具','低','配置异常反序列化失败','构造参数默认值与 pickle 行为，短且边界清晰。'),
 (783,'配置与开发工具','中','配置模板增加 profile_name','小型功能增加；考察模板上下文和用户需求保留。'),
 (4119,'配置与开发工具','中','配置文件解码错误处理','异常包装、编码与复现程序返工，区别于模板功能。'),
 (4572,'配置与开发工具','高','ConanFile.run 支持捕获 stderr','长轨迹中的功能扩展，涉及命令输出与参数传递。'),
]

def dump(path,value):
    path.parent.mkdir(parents=True,exist_ok=True)
    path.write_text(json.dumps(value,ensure_ascii=False,indent=2)+'\n',encoding='utf-8')

def calls(messages):
    return [(i,c) for i,m in enumerate(messages) for c in (m.get('tool_calls') or [])]

def clean(value):
    if isinstance(value,dict):return {k:clean(v) for k,v in value.items() if v is not None and k!='index'}
    if isinstance(value,list):return [clean(x) for x in value]
    return value

def validate_rounds(messages,allow_finish=True):
    pending={}
    boundaries=[]
    for i,m in enumerate(messages):
        if m['role']=='assistant':
            assert not pending,('unfinished previous tool round',i,list(pending))
            for c in m.get('tool_calls') or []:
                f=c['function'];json.loads(f['arguments'])
                if f['name']=='finish' and allow_finish:continue
                assert c['id'] not in pending
                pending[c['id']]=f['name']
        elif m['role']=='tool':
            assert m['tool_call_id'] in pending,('orphan tool response',i,m.get('tool_call_id'))
            del pending[m['tool_call_id']]
            if not pending:boundaries.append(i+1)
    assert not pending,('unfinished final tool round',list(pending))
    return boundaries

def main():
    tmp=ROOT/'_selection_tmp'
    pool={x['row_idx']:x for x in json.loads((tmp/'candidates.json').read_text(encoding='utf-8'))}
    tasks={x['instance_id']:x for x in json.loads((tmp/'tasks.json').read_text(encoding='utf-8'))}
    manifest=[]
    for number,(idx,category,difficulty,topic,reason) in enumerate(SELECTION,1):
        item=pool[idx];row=item['row'];ms=row['messages'];task=tasks[row['instance_id']]
        assert not item.get('truncated_cells'),idx
        assert row['resolved'] is True
        report=row['test_result']['report']
        assert report['resolved'] and not any(report[k] for k in ['empty_generation','error_eval','failed_apply_patch','test_timeout'])
        all_calls=calls(ms)
        assert any(c['function']['name']=='finish' for _,c in all_calls)
        boundaries=validate_rounds(ms)
        finish_index=min(i for i,c in all_calls if c['function']['name']=='finish')
        usable=[b for b in boundaries if 3<b<finish_index and b<len(ms)-2]
        cut=min(usable,key=lambda b:abs(b-len(ms)*.5))
        assert ms[cut-1]['role']=='tool'
        validate_rounds(ms[:cut],allow_finish=False)
        mutation=next((i for i,c in all_calls if c['function']['name']=='str_replace_editor' and json.loads(c['function']['arguments']).get('command') in ['create','str_replace','insert','undo_edit']),None)
        source_paths=sorted({json.loads(c['function']['arguments']).get('path') for _,c in all_calls if c['function']['name']=='str_replace_editor' and json.loads(c['function']['arguments']).get('command') in ['str_replace','insert','undo_edit'] and json.loads(c['function']['arguments']).get('path')})
        key=f'{number:02d}_{row["instance_id"]}'
        case=ROOT/'cases'/key
        dump(case/'raw_record.json',row)
        dump(case/'task_environment.json',{k:task[k] for k in ['instance_id','repo','base_commit','version','problem_statement']})
        dump(case/'evaluator_only'/'reference_and_tests.json',{k:task[k] for k in ['patch','test_patch','hints_text','PASS_TO_PASS','FAIL_TO_PASS']})
        dump(case/'handoff_prefix.json',{'messages':ms[:cut],'tools':row['tools']})
        normalized=clean({'messages':ms[:cut],'tools':row['tools']})
        for tool in normalized['tools']:
            tool['function'].setdefault('parameters',{'type':'object','properties':{}})
        dump(case/'handoff_prefix_normalized.json',normalized)
        replay=[{'message_index':i,'tool_call_id':c['id'],'name':c['function']['name'],'arguments':json.loads(c['function']['arguments'])} for i,c in calls(ms[:cut])]
        dump(case/'replay_plan.json',{'status':'NOT_EXECUTED','note':'这是工具调用清单，不是 OpenHands 原生事件格式；需在匹配环境中适配执行并核对观测。','repo':task['repo'],'base_commit':task['base_commit'],'prefix_end_exclusive':cut,'actions':replay})
        info={'number':number,'case':key,'instance_id':row['instance_id'],'source_row_index':idx,'category':category,'complexity':difficulty,'topic':topic,'selection_reason':reason,'repo':task['repo'],'base_commit':task['base_commit'],'version':task['version'],'run_id':row['run_id'],'messages':len(ms),'tool_calls':len(all_calls),'text_characters':sum(len(m.get('content') or '') for m in ms),'serialized_messages_bytes':len(json.dumps(ms,ensure_ascii=False).encode('utf-8')),'modified_paths':source_paths,'source_resolved':True,'local_resume_verified':False,'source_api_truncated_cells':item.get('truncated_cells',[]),'handoff':{'prefix_end_exclusive':cut,'next_message_index':cut,'prefix_messages':cut,'prefix_tool_calls':len(replay),'first_editor_mutation_message':mutation,'requires_environment_replay':True},'raw_record_sha256':hashlib.sha256((case/'raw_record.json').read_bytes()).hexdigest()}
        dump(case/'selection.json',info)
        trace=[f'# {key}',f'\n主题：{topic}；类别：{category}；轨迹复杂度：{difficulty}。',f'\n源数据标记成功；本地续跑尚未验证。完整轨迹含后续答案，不应整体传给截断点模型。',f'\n建议交接边界：取 messages[:{cut}]，下一条消息索引 {cut}（均从 0 开始）。']
        for i,m in enumerate(ms):
            trace.append(f'\n## 消息 {i} · {m["role"]}'+ (' · 建议交接后第一条' if i==cut else ''))
            if m.get('content'):trace.append('\n'+m['content'])
            for c in m.get('tool_calls') or []:
                trace.append('\n工具调用：`'+c['function']['name']+'`，ID：`'+c['id']+'`\n\n```json\n'+json.dumps(json.loads(c['function']['arguments']),ensure_ascii=False,indent=2)+'\n```')
            if m.get('tool_call_id'):trace.append('\n对应调用：`'+m['tool_call_id']+'`')
        (case/'trajectory.md').write_text('\n'.join(trace)+'\n',encoding='utf-8')
        manifest.append(info)
    assert len(manifest)==20 and len({x['instance_id'] for x in manifest})==20
    assert set(collections.Counter(x['category'] for x in manifest).values())=={4}
    dump(ROOT/'manifest.json',manifest)
    with (ROOT/'manifest.csv').open('w',encoding='utf-8-sig',newline='') as f:
        keys=['number','instance_id','category','complexity','topic','repo','messages','tool_calls','source_row_index','source_resolved','local_resume_verified']
        w=csv.DictWriter(f,fieldnames=keys,extrasaction='ignore');w.writeheader();w.writerows(manifest)
    provenance={'retrieved_utc':datetime.now(timezone.utc).isoformat(),'trajectory_dataset':'SWE-Gym/OpenHands-Sampled-Trajectories','trajectory_revision':'baf3a4e4bff514d48ddc08a93a2ade5c126212c7','trajectory_split':'train.raw','source_rows':6055,'source_resolved_rows':491,'candidate_pool_rows':len(pool),'candidate_unique_tasks':len({v['row']['instance_id'] for v in pool.values()}),'candidate_filter':'"resolved"=true','filter_offsets':[0,300,400],'sampling_note':'目的性筛选：只取成功轨迹，按任务类型与交互复杂度覆盖；不是随机样本，不用于估计整体成功率。','task_dataset':'SWE-Gym/SWE-Gym','task_revision':'bb94ed9e39bbeb96a7fcbfb533b80f25a7fd59cb','api_note':'轨迹从 dataset-server 的 main 索引读取；记录获取时的 Hub SHA，不将 API 结果声称为原始 Parquet 字节。','sources':['https://huggingface.co/datasets/SWE-Gym/OpenHands-Sampled-Trajectories','https://huggingface.co/datasets/SWE-Gym/SWE-Gym','https://github.com/SWE-Gym/SWE-Gym','https://docs.openhands.dev/openhands/usage/v0/advanced/V0_configuration-options'],'status':'20 records structurally validated; no sandbox replay or model continuation executed'}
    dump(ROOT/'provenance.json',provenance)
    headings=['# SWE-Gym 精选 20 条真实执行轨迹','',f'覆盖 {len({x["repo"] for x in manifest})} 个仓库，5 类各 4 条，20 个不同任务。候选池为 {len(pool)} 条成功运行记录，按任务 ID 去重后人工选择。','', '这批是源数据标记成功且有 finish 收尾的原始记录。已核对消息完整性、工具调用参数及调用/返回配对；尚未实际重放环境、运行续接模型或重新评测，不能称为开箱即用的中间状态检查点。','', '## 20 条清单','', '|编号|类型|复杂度|任务与阅读入口|消息数|工具调用数|','|---|---|---|---|---:|---:|']
    for x in manifest:
        headings.append(f'|{x["number"]:02d}|{x["category"]}|{x["complexity"]}|[{x["topic"]}](cases/{x["case"]}/trajectory.md)|{x["messages"]}|{x["tool_calls"]}|')
    headings+=['','## 怎么看和怎么用于实验','','每个 cases 子目录包含：','','- `trajectory.md`：完整可阅读轨迹，含工具参数和原始观测。','- `raw_record.json`：原始记录，保留 messages、tools、run_id、评测结果。','- `task_environment.json`：问题、仓库、base_commit 和版本。','- `selection.json`：选择理由、统计和建议交接边界，索引从 0 开始。','- `handoff_prefix.json`：只含建议边界前的消息和工具定义，不含后续消息或评测字段。','- `handoff_prefix_normalized.json`：在上述基础上删除 API 导出产生的 null 字段，并为空的工具参数补 object schema；没有改变消息文本，但未验证目标服务的兼容性。','- `replay_plan.json`：前缀里的工具动作清单；没有执行，不能直接冒充 OpenHands 原生事件文件。','- `evaluator_only/reference_and_tests.json`：参考补丁、测试补丁、隐藏测试标识和提示，只供评测，不给交接模型。','','建议交接点选在轨迹中段、一个完整工具轮次结束之后。它不是瞬时状态快照，环境仍需恢复到该点。原始记录和完整 Markdown 含后续解法与补丁，实验输入请使用 handoff_prefix 文件。','','先恢复 task_environment 指定的初始代码与依赖，再将 replay_plan 适配到匹配版本的工具执行器，重放至边界并核对实际观测。最后分别向下游模型提供完整前缀、摘要或摘要加回查；不要让上下文压缩改变环境恢复所用的动作。若真实观测发生分歧，该边界必须重新核验，不能直接认为恢复成功。','','复杂度是人工筛选标签：结合问题语义、检索跨度、工具轮次和返工过程。高复杂度不等于官方题目更难；低复杂度不代表所有模型都容易解决。消息数不是工具调用数，也不是 token 数。','','## 筛选边界与排除项','','已排除同一 instance_id 的多次运行、API 标明截断的记录、缺少 finish 的运行、工具调用不完整或参数无法解析的记录。尤其没有选择 moto-5587 和 dvc-4075 的长轨迹：它们虽有成功标签，但未正常收尾。仍保留真实错误、错误尝试和修正过程，不将它们清洗成理想轨迹。','','此样本按研究用途选择，偏向成功运行，不用于报告整体成功率或作为独立未污染测试集。20 条都来自同一数据源；运行模型见每条 run_id。','','可先阅读 01（XML 局部修复）、07（梯度）、11（Protocol 崩溃）、16（数值精度）、20（stderr 功能扩展），比较不同上下文需求。','','## 来源与复核','','源数据与版本信息见 provenance.json，逐条 SHA-256 见 manifest.json。manifest.csv 可用 Excel 打开。此文件夹只保留最终 20 条，不保留候选池及完整源数据。']
    (ROOT/'README.md').write_text('\n'.join(headings)+'\n',encoding='utf-8')
    print(json.dumps({'selected':len(manifest),'repos':len({x['repo'] for x in manifest}),'categories':dict(collections.Counter(x['category'] for x in manifest)),'complexity':dict(collections.Counter(x['complexity'] for x in manifest)),'messages_range':[min(x['messages'] for x in manifest),max(x['messages'] for x in manifest)],'calls_range':[min(x['tool_calls'] for x in manifest),max(x['tool_calls'] for x in manifest)]},ensure_ascii=False))

if __name__=='__main__':main()
