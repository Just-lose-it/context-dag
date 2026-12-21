# General DAG

当前实现是[general_dag_mend](general_dag_mend/README.md)：通过具体问题组织多个上下文节点，节点调查后回答收到的问题，并决定继续提问拆分或结束。节点以精简观察和证据编号交接，完整轨迹按需回读，最终由finalizer综合裁决。

## 执行流程

```text
原始题目 → 根节点读取源码 → spawn多个问题
                              ↓
                       下一阶段并行节点
                       回答收到的问题
                              ↓
                精简观察摘要 + 答案 + 完整轨迹归档
                              ↓
                 后续提问调查，或finalizer裁决
                              ↓ 需要补查
                     spawn新节点后再次裁决
```

节点不再使用`set_subgoal`或每轮`check_subgoal`。普通节点可以`mend`已有发现的证据状态；finalizer只读证据，依据实际节点建议作答，必要时提出补查问题。源码读取使用每节点独立、持久的RLM REPL工具，不调用RLM子模型。

节点记忆包括问题、答案、是否已回答、精简观察和轨迹入口。每项观察只保留`observation`、`state`、`evidence_refs`与程序生成的`item_id`。完整提示词、字段和接口见[实现说明](general_dag_mend/README.md)。

## CodeQA结果

| 方法 | 结果 | 输入 tokens | 输出 tokens | 总 tokens | 说明 |
|---|---:|---:|---:|---:|---|
| 当前提问交接DAG | **39/50（78%）** | 32,511,474 | 661,676 | **33,173,150** | [设置、逐题对照与完整记录](experiments/codeqa/question_dag/README.md) |
| RLM | **37/50（74%）** | 46,968,883 | 611,377 | **47,580,260** | [既有50题结果](experiments/codeqa/rlm/README.md) |
| 当前 Single loop + REPL | **27/50（54%）** | 4,064,957 | 46,380 | **4,111,337** | [本次50题结果与逐题token](experiments/codeqa/ordinary_loop/README.md) |
| 原General DAG | **37/50（74%）** | 11,446,439 | 265,568 | **11,712,007** | [历史选择汇总](experiments/codeqa/general_dag/README.md)，包含定向成功重跑 |
| Common loop（历史） | **30/50（60%）** | 5,477,646 | 128,016 | **5,605,662** | [原50题结果](experiments/codeqa/common_loop/README.md) |

表中token为各方法选定50条逻辑轨迹的接口报告用量，不等同于新增费用；各方法预算和架构不同。

提问交接DAG实验复用用户指定的08、10；39接口中断获准额外重试一次，原失败保留。22用尽100次模型调用，未产生有效答案，也计入50题。模型为DeepSeek-V4.1-Flash，关闭思考，三题并行、每题最多四个节点并行。RLM沿用既有记录，架构及预算不同。

## 目录

- [general_dag_mend](general_dag_mend/README.md)：当前提问交接、并行调度、证据修订和原始提示词。
- [general_dag](general_dag/README.md)：原子目标版实现与历史实验对照。
- [ordinary_loop](ordinary_loop/README.md)：当前single loop + REPL，50题27/50（54%）。
- [experiments](experiments/README.md)：按数据集和方法保存设置、运行、原始证据和评分。
- [datasets](datasets)：数据准备、工具环境及独立评分。
- [experiment_support](experiment_support)：公共模型接口等支持。

从仓库根目录运行测试：`python -m pytest -q`。当前实现的独立验证命令见[实现说明](general_dag_mend/README.md)，50题原始记录的离线校验见[实验说明](experiments/codeqa/question_dag/README.md)。历史原始记录、其他实验及辩论相关内容按各自入口保留。
