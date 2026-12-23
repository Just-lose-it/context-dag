# 实验结果与轨迹

[WebShop连续30题](webshop/README.md)：五方法同组30题、ReAct每题5次，共270条物理轨迹。DAG平均84.17分、21/30满分；Compiler 80.56分、21/30；ReAct 67.50分、15/30；Voting 55.56分、13/30；修正后RLM 57.78分、14/30；ReAct Voting@5为75.83分、17/30。统一按第01—30题展示，每题包含全部方法、实际提示词、轨迹、配置和原始记录，不按来源批次拆分。

[LLMCompiler](codeqa/llmcompiler/README.md)：同组50题25/50（50%），每题仅选最后一次实际运行；22预算耗尽、39 HTTP 429未答均保留。选定轨迹已返回24,256,297 tokens，原版代码独立保存在[llmcompiler](../llmcompiler/README.md)。

当前[Ordinary loop + REPL](codeqa/ordinary_loop/README.md)：完整50题27/50（54%），454次模型调用，4,111,337 tokens。原common_loop 60%记录保留为历史对照。

当前[Voting@3](codeqa/voting/README.md)：同组50题31/50（62%），每题3条独立single-loop轨迹并行，共150条，6,390,755 tokens。temperature=1.0、top_p=0.9；固定第一条的同温度Single@1为28/50（56%）。三批原始记录、完整配置、源码快照及核验均保存于该方法目录。

[Voting@5补样](codeqa/voting/REPORT5.md)：复用上述150条、再补100条，最终31/50（62%）；第07题一次超时按用户明确要求重跑替换，原始失败保留。不采用替换时30/50（60%）。实际新增3,531,510 tokens，含原超时；[逐题页面](codeqa/voting/index5.html)和核验均已保存。

[统一结果入口](index.html) · [后续轨迹选择清单](trajectory_selection.json)

实验方法、提示词、预算与结果按数据集和方法保存；数据准备和独立评分实现在 `../datasets/<dataset>/`，公共API客户端在 `../experiment_support/`。

既有 [CodeQA](codeqa/README.md) 三种方法各50题的结果及其历史说明保持原样。后续探索不合并进该50题分数。

## 当前提问交接DAG的50题复测

[完整实验](codeqa/question_dag/README.md)：DAG39/50，既有RLM37/50；08、10复用，39接口故障重试一次，22预算耗尽保留。独立于下面58条历史后续轨迹，不改写既有实验分数。

## 后续探索轨迹

截至2026-12-17，选定后续轨迹共58条，覆盖54道不同任务；其中2026-12-14整理40条，本次新增General DAG mend的18题。每种方法对每道题仅保留最后一次实际执行且接口合格的版本；按版本先后选择，不按成绩择优。失败、预算耗尽、严格格式失败保留原始记录。

| 数据集／方法 | 轨迹数 | 入口 |
| --- | ---: | --- |
| codeqa/general_dag_mend | 18 | [当前架构、设置与逐题轨迹](codeqa/general_dag_mend/README.md) |
| codeqa/general_dag/followup | 2 | [设置、结果与逐题轨迹](codeqa/general_dag/followup/README.md) |
| musique/general_dag | 2 | [设置、结果与逐题轨迹](musique/general_dag/README.md) |
| oolong/general_dag | 2 | [设置、结果与逐题轨迹](oolong/general_dag/README.md) |
| bigcodebench/general_dag | 2 | [设置、结果与逐题轨迹](bigcodebench/general_dag/README.md) |
| swe_gym/general_dag | 5 | [设置、结果与逐题轨迹](swe_gym/general_dag/README.md) |
| longbench_v2/general_dag | 2 | [设置、结果与逐题轨迹](longbench_v2/general_dag/README.md) |
| longproc/general_dag | 2 | [设置、结果与逐题轨迹](longproc/general_dag/README.md) |
| dabstep/general_dag | 2 | [设置、结果与逐题轨迹](dabstep/general_dag/README.md) |
| textcraft/general_dag | 2 | [设置、结果与逐题轨迹](textcraft/general_dag/README.md) |
| scienceworld/general_dag | 2 | [设置、结果与逐题轨迹](scienceworld/general_dag/README.md) |
| fanoutqa/general_dag | 2 | [设置、结果与逐题轨迹](fanoutqa/general_dag/README.md) |
| appworld/general_dag | 2 | [设置、结果与逐题轨迹](appworld/general_dag/README.md) |
| widesearch/general_dag | 2 | [设置、结果与逐题轨迹](widesearch/general_dag/README.md) |
| oolong_pairs/general_dag | 5 | [设置、结果与逐题轨迹](oolong_pairs/general_dag/README.md) |
| oolong_pairs/rlm | 2 | [设置、结果与逐题轨迹](oolong_pairs/rlm/README.md) |
| spider2_dbt/general_dag | 2 | [设置、结果与逐题轨迹](spider2_dbt/general_dag/README.md) |
| spider2_dbt/rlm | 2 | [设置、结果与逐题轨迹](spider2_dbt/rlm/README.md) |

各方法目录沿用 `README.md`、`index.html`、`results.json`、`samples.json`、`selection.json`、`cases/`、`source/`、`artifact_hashes.json` 和 `verification.json`。混合来源的每题配置、实际提示词与来源在 `cases/<id>/` 保存；源码快照按内容归并，不以当前默认配置冒充历史设置。

## 取舍与实现

- 同题较早的结构/prompt试跑、断线诊断、CodeQA已收录轨迹的副本、未执行的100次预算配置、临时采集脚本和图表不加入结果目录；原件留在 `_local/`。
- MATH-500、PlanBench和S-NIAH的单节点初筛整组留在本地；本次选择聚焦证据交接、跨分支状态与最终收尾。BrowseComp解密题目、预测和轨迹按基准防泄漏要求留在本地。
- 旧六题冻结摘要交接实验仍在 `_local/summary_handoff/`，不与在线自动摘要实验混合。
- 后期DAG运行时函数/类与当前实现一致，差异主要为示例、prompt措辞和预算。只保留实际运行快照；不将废弃试验prompt或任务适配强加到主实现。
- 运行结束、原评分通过、完整解决问题分别记录。MONAI扩展反例、Conan位置参数兼容性和格式评分问题的已有复核单独保留；不改写原成绩。
- Pairs中DAG有5题、RLM有原先2题；DBT各2题，但DAG末版130次、RLM100次且工具接口不同。不把它们视为严格的单因素消融，也不汇总跨数据集总准确率。

新运行使用独立的 `runs/<name>/`（默认忽略）；选定结果经原始字节、配置、提示词和评分核对后再纳入上述方法目录。

2026-12-17新增的 `general_dag_mend` 独立于原 `general_dag`，保存当前提示词的17道原错题及04对照题，不替换既有50题成绩。17题修复5题、2题流程失败；18题合计6题正确。只重放finalizer的诊断仍留在本地，39号原失败尝试仅作恢复依据。

运行说明：[CodeQA](codeqa/HOW_TO_RUN.md) · [WebShop](webshop/HOW_TO_RUN.md)。
