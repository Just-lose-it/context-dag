# spider2_dbt/rlm 后续轨迹

仅收录每道题最后一次实际执行且接口合格的版本；旧结构/prompt轮次留在本地忽略区。按版本先后选择，不按成功与否选择。

[结果与逐题轨迹](index.html) · [结构化结果](results.json) · [样本](samples.json) · [选择依据](selection.json)

| 题目 | 运行状态 | 原评分 | 调用次数 | 执行节点 |
| --- | --- | --- | ---: | ---: |
| [dbt_f1001](cases/dbt_f1001/index.html) | completed | 通过 | 14 | — |
| [dbt_asset001](cases/dbt_asset001/index.html) | failed | 未通过 | 2 | — |

每题保留原始结果、模型请求响应、执行记录、配置、实际提示词与源码快照。原始日志中的历史绝对路径保持原义；来源与SHA-256见provenance.json和artifact_hashes.json。source/是核验快照，不是迁移后即可执行的启动脚本。

运行结束、原评分通过、完整解决原问题分别判断；不把不同示例、预算和数据集混成总准确率。

- **dbt_asset001**：仅2次模型调用后发生Empty执行/桥接异常；不能把这一条当作RLM推理能力失败。

DAG最后版预算为130次，RLM为100次；RLM采用REPL、DAG采用bash/editor，不是仅控制器不同的严格消融。
