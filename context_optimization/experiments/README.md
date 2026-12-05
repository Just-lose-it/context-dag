# 实验

这里保存研究问题、比较方法、提示词、预算、控制器和结果；数据准备与评分实现在 `../datasets/<dataset>/`，公共API客户端在 `../experiment_support/`。

| 实验 | 入口 | 状态 |
| --- | --- | --- |
| General DAG vs ordinary loop / CodeQA | [codeqa/](codeqa/README.md) | 30题60次正式运行，结果提交Git |
| General DAG vs ordinary loop / SWE-Gym | [swe_gym/](swe_gym/README.md) | 数据与控制器已准备，不与CodeQA结果混合 |

新运行输出放各实验的 `runs/<name>/`，默认忽略。旧交接试验在本地归档，六题选定对照见[本地实验](../_local/summary_handoff/README.md)。
