# scienceworld/general_dag 后续轨迹

仅收录每道题最后一次实际执行且接口合格的版本；旧结构/prompt轮次留在本地忽略区。按版本先后选择，不按成功与否选择。

[结果与逐题轨迹](index.html) · [结构化结果](results.json) · [样本](samples.json) · [选择依据](selection.json)

| 题目 | 运行状态 | 原评分 | 调用次数 | 执行节点 |
| --- | --- | --- | ---: | ---: |
| [scienceworld_1](cases/scienceworld_1/index.html) | concluded | 未通过 | 79 | 7 |
| [scienceworld_2](cases/scienceworld_2/index.html) | failed | 未通过 | 100 | 7 |

每题保留原始结果、模型请求响应、执行记录、配置、实际提示词与源码快照。原始日志中的历史绝对路径保持原义；来源与SHA-256见provenance.json和artifact_hashes.json。source/是核验快照，不是迁移后即可执行的启动脚本。

运行结束、原评分通过、完整解决原问题分别判断；不把不同示例、预算和数据集混成总准确率。

- **scienceworld_1**：环境done=true但原生分数为-100；正常收尾不等于任务成功。
