# 本目录维护约定

- 修改前阅读 `ORGANIZATION.md`。当前算法为 `general_dag/runtime.py`，对照为 `ordinary_loop/runtime.py`。
- CodeQA `dag_loop_comparison/codeqa/results/` 是冻结的30题60次正式结果。不得用第20/22题诊断重跑替换原结果，不覆盖其提示词、源码快照和评分。
- 六题交接实验在 `_local/summary_handoff/`，以 `selection.json` 的用户取舍为准；不是当前在线General DAG的成绩。
- `_local/` 和已处理大型数据本地保留；归档不等于删除。未经明确要求不永久删除历史记录。
- 新运行使用独立目录，记录实际代码、配置和样本依据。不自动择优替换正式结果。
- 保持模型输入与评测材料隔离；不批量改写冻结日志中的旧路径和哈希。
- 用户已授权将CodeQA实验及相关整理创建本地Git提交；未授权推送。后续Git操作以当次用户指令为准。
