# CodeQA 实验

[怎么运行](HOW_TO_RUN.md)

当前提问交接DAG、Voting@3与既有方法均有同一组50题的结果入口。General DAG当前纳入用户指定的4题成功重跑结果，另保留原30题完整实验。

| 方法 | 当前汇总 | 设置 | 逐题记录 |
| --- | --- | --- | --- |
| 提问交接DAG（当前） | **39/50（78%）** | [配置与说明](question_dag/README.md) | [50题总表](question_dag/index.html) |
| General DAG | **37/50（74%）**，定向重跑选择汇总；替换前33/50 | [config.json](general_dag/config.json) | [50题总表](general_dag/index.html) |
| Ordinary loop + REPL（当前） | **27/50（54%）** | [配置与记录](ordinary_loop/README.md) | [50题总表](ordinary_loop/index.html) |
| Voting@3（当前loop独立采样3次） | **31/50（62%）** | [配置与核验](voting/README.md) | [50题总表](voting/index.html) |
| Voting@5（复用前三次，再补两次） | **31/50（62%）**，07号一次超时按用户要求重跑替换 | [完整设置与替换说明](voting/REPORT5.md) | [50题总表](voting/index5.html) |
| Common loop（历史） | **30/50（60%）** | [config.json](common_loop/config.json) | [50题总表](common_loop/index.html) |
| LLMCompiler（CodeQA／多REPL适配） | **25/50（50%）**，22预算耗尽、39限流未答 | [设置与原版边界](llmcompiler/README.md) | [50题总表](llmcompiler/index.html) |
| RLM | **37/50（74%）** | [config.json](rlm/config.json) | [50题总表](rlm/index.html) |

使用DeepSeek-V4.1-Flash，关闭思考，单次输出上限3072 tokens。Voting@3使用temperature=1.0、top_p=0.9，每题3条独立轨迹；其固定sample_01同温度单次参照为28/50（56%）。其他表列方法沿用temperature=0。预算、提示词、恢复和控制器细节见各自目录；实际每题源码以原始记录的快照为准。

统一输入：[datasets/codeqa/final50](../../datasets/codeqa/final50/README.md)。General DAG分数沿用完整最终JSON选项提取，并已用common loop／RLM同一提取器复核，50题预测与37/50分数完全一致；接口格式分单列。General DAG采用错误题重跑后仅保留成功的用户选择，因此表格是现有记录汇总，不代表同一预注册协议下的独立50题配对试验，不能据此认定稳定性或机制优劣。

[General DAG错题与稳定性分析](general_dag/analysis.md)记录17题的新旧变化与版本区别；[原30题实验](general_dag/historical30/README.md)仍完整保留在general_dag目录中，19/30（63.3%）。没有改写common loop或RLM结果。

## General DAG mend 当前架构复测

[独立结果入口](general_dag_mend/README.md)保存当前证据状态维护版的18道不同题：原33/50基线中的17道错题，加04号对照题。17题修复5题、10题仍错、2题流程失败；04正确。此定向复测不合并进上表，也不是新的50题准确率。

## 当前提问交接DAG完整复测

[question_dag](question_dag/README.md)保存最终版本50题：39对、10错、22题预算耗尽无有效答案。08、10复用刚完成记录；39接口中断后按用户授权重试一次并保留原失败。既有RLM同题37/50，没有重跑或改写。当前实现已替换[general_dag_mend](../../general_dag_mend/README.md)；下面旧版18题复测属于历史记录。
