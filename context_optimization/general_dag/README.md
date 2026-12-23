# General DAG

当前实现直接采用WebShop 30题实验实际使用的提问交接版，源文件来自`experiments/webshop/dag_adapted/core/`，逐文件字节一致。不含`mend`、`set_subgoal`或`check_subgoal`原语。

普通节点调查收到的问题，形成答案并通过`spawn`或`yield`结束；子节点在依赖归档后并行执行。节点结束时自动生成精简观察，完整轨迹保留，后续节点通过`read_dag`按需回读。摘要校验错误反馈后重试一次，仍失败保留空观察、节点答案和完整轨迹。

本版保留实验中的交互式环境约定：普通节点使用`explore`调查私有副本，finalizer通过`observe`和`act`在真实环境中继续执行，必要时再`spawn`补查；真实购买结束任务。环境及工具由`build(environment_tools, execute)`注入，实际接入示例见[WebShop适配](../experiments/webshop/dag_adapted/adapter.py)。

外层旧版本已归档，来源与原文件哈希见[promotion.json](promotion.json)。`legacy_runtime.py`仅保留原有历史调用兼容，不是当前算法入口。`general_dag_mend`及两个实验的冻结代码、提示词和成绩未修改。

[完整逻辑与两组实验结果](../README.md) · [WebShop运行说明](../experiments/webshop/HOW_TO_RUN.md) · [CodeQA运行说明](../experiments/codeqa/HOW_TO_RUN.md)
