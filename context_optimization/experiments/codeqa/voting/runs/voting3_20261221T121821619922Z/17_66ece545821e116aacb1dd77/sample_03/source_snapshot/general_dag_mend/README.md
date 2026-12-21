# General DAG：提问交接与证据修订

本目录已完整替换为2026-12-19最后验证的版本。算法与提示词保持最终50题实验的原始字节；迁移只调整维护入口、导入和路径，详见[promotion.json](promotion.json)。原子目标版不再作为本目录入口，历史实验保留各自冻结源码。

## 流程

根节点读取原题与源码，将调查拆成多个具体问题。`spawn`结束当前节点，下一阶段的节点并行执行；子节点直接回答收到的问题，随后可提出后续问题或`yield`结束。收到的问题就是任务，不再声明子目标或每轮检查子目标。所有节点结束后，finalizer读取原题及节点记忆，按实际节点建议裁决；需要补查时可`spawn`新节点。

普通节点可调用`repl`、`read_dag`、`spawn`、`yield`和`mend`。finalizer仅可调用`read_dag`、`spawn`，不能修改证据状态或直接读取环境。`spawn`与`yield`不能一起执行；混合控制动作先拒绝、由原节点纠正。

## 节点记忆

保留`node_id`、`stage`、`question`、`answer`、`question_answered`、`summarized_observation`、`trajectory_ref`。其中`summarized_observation`只有`observations`，每项为：

```json
{
  "observation": "发现或解释",
  "state": "supported / uncertain / withdrawn",
  "evidence_refs": ["原始工具结果编号"],
  "item_id": "程序分配的发现编号"
}
```

`state`记录该条发现的证据支持状态。`mend(item_id, state, reason, evidence_refs)`保留原观察并登记修订理由与证据；没有依赖传播、替代链和版本字段。证据编号必须来自节点实际可见的原始工具结果，不能以控制动作回执充当源码证据。

摘要校验失败最多重试一次，仍失败则显式记录空观察兜底，保留节点答案与完整轨迹。`read_dag(node_ids)`展开指定节点；`read_dag(item_ids)`展开观察及其原始证据，两种参数互斥。

## 读取工具

采用固定RLM提交`18a936836103b62ed35770ed7001c22f114aea9a`的原始LocalREPL及输出格式化器，源码和许可在[rlm_repl_vendor](rlm_repl_vendor/manifest.json)。只迁移Python读取工具，不引入递归子模型。

每个节点有独立进程与持久变量`context`、`context_0`，同节点后续循环可以继续读取。每次执行结果正文截断到20000字符，同次多个`print`共享额度。完整输出另存轨迹。同节点、相同参数、相同可见结果连续重复时，保留两次实际读取后停止继续检索；结果变化仍可继续。

## 运行与验证

核心调度在[runtime.py](runtime.py)，五段原始组织的提示词在[prompts_en.md](prompts_en.md)。CodeQA适配、容器工具、模型接口、运行配置和50题结果在[question_dag](../experiments/codeqa/question_dag/README.md)。

```powershell
python -m pytest -q context_optimization/general_dag_mend context_optimization/experiments/codeqa/question_dag/test_repl_migration.py --import-mode=importlib
```

当前50题DAG为39/50，既有RLM为37/50。08、10按用户要求复用刚完成结果；39接口故障获准重试一次，22预算耗尽保留为无有效答案。题目相同，架构与预算不同，不作为单因素消融。
