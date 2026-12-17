# General DAG mend · CodeQA 最终架构轨迹

[逐题总表](index.html) · [结果](results.json) · [选择依据](selection.json) · [输入哈希](samples.json) · [原始文件映射](original_files.json) · [校验](verification.json)

本组保存 `finalizer_review_user_edit + no_secondary_inference` 的完整运行：原 General DAG 33/50 基线中的17道错题，加04号对照题，共18道不同题。按实际版本筛选，每题保留最后一次完整尝试，不按正确与否择优；22预算耗尽和39结构化响应解析失败也保留。

原17道错题答对5道（07、10、14、16、49），10道正常回答仍错，2道流程失败；04答对，因此本目录共6/18。它是错误题定向复测，不能换算成新的50题准确率，也不替换原General DAG、RLM和common loop的50题汇总。

## 设置与实现

模型为DeepSeek-V4.1-Flash，thinking关闭、temperature=0、单次输出上限3072 tokens；总调用上限100、最多12个节点、worker上限30轮、finalizer上限32轮。全部选定运行的模型可见架构、提示词及配置一致。维护源码位于 `../../../general_dag_mend/`；这里的 `source/` 按内容归并实际运行快照，不能用维护源码代替历史证据。

同一条轨迹保留 `result.json`、`trajectory.json`、`provider/`、`observation_*.json`、`prompts.json`、`config.json`、`task.json`、来源与用量等原始文件。`source.json` 映射归并后的快照；`record.json` 记录选定路径。原始绝对路径、评分和文件字节不改写。临时 `trajectory.partial.json` 已由最终轨迹覆盖，不收录重复版本。原始输入正文仍在本地数据集，不另复制上传。

## 恢复和排除范围

39号保留最后的恢复失败轨迹，46次逻辑调用包含38次已接受前缀重放、8次新请求。`supporting_attempts/original/` 保存恢复来源和第一次解析拒绝的响应，仅作恢复依据，不另算一题，不累计进选定逻辑用量。原始失败调用、重放和费用不可混为新增调用；诊断补答不作为正常最终答案。早期快照的 `recovery.py` 与恢复修正版不同，非恢复题没有执行该路径；各实际版本完整保留。

较早提示词版本、最终回答阶段的六条direct/brief重放诊断、补答和其他试跑留在 `_local/`。此处没有信息掩蔽或局部专家讨论实现。

## 运行与校验

从仓库根目录运行 `python context_optimization/experiments/codeqa/general_dag_mend/run_case.py --case <完整题号>`；需准备本地final50数据、容器环境及`PARATERA_API_KEY`环境变量，默认写入忽略的`runs/`。配置从本目录读取，凭证不落盘。

执行 `python context_optimization/experiments/codeqa/general_dag_mend/verify.py` 校验归档哈希及逐题结果。此次整理没有调用模型；原始文件与本地来源的逐字节核对见`original_files.json`。
