# 本目录维护约定

- 修改前阅读 `ORGANIZATION.md`。当前外层算法为 `general_dag/runtime.py`，直接采用WebShop实验实际使用的提问交接、无mend版本；`general_dag_mend`保留供既有CodeQA实验使用，普通对照为 `ordinary_loop/runtime.py`。
- CodeQA当前结果按方法保存在 `experiments/codeqa/common_loop/` 和 `experiments/codeqa/rlm/`，各50题。只展示最终设置与结果；原始请求、响应、评分与哈希不得改写。General DAG当前50题选择汇总保存在 `experiments/codeqa/general_dag/`，原30题完整实验位于其 `historical30/`，设置、原始记录不得删除或移出该方法入口。
- 六题交接实验在 `_local/summary_handoff/`，以 `selection.json` 的用户取舍为准；不是当前在线General DAG的成绩。
- `_local/` 和已处理大型数据本地保留；归档不等于删除。未经明确要求不永久删除历史记录。
- 后续探索的选定轨迹按数据集/方法保存在 `experiments/`，统一入口为 `experiments/README.md`，选择清单为 `experiments/trajectory_selection.json`。同题同方法只收录最后一次实际执行且接口合格的结构/prompt版本；不按成功择优，旧轮次留在 `_local/`。CodeQA后续两题独立放 `general_dag/followup/`，不改写既有50题汇总。试验源码仅作为证据快照，不自动合入主实现。
- 新运行使用独立目录，记录实际代码、配置和样本依据。不自动择优替换正式结果。
- 保持模型输入与评测材料隔离；不批量改写冻结日志中的旧路径和哈希。
- 数据集准备、校验、环境与评分代码放 `datasets/<dataset>/`；实验方法、预算、提示词放 `experiments/<dataset>/`；公共代码放 `experiment_support/`。停用代码进入 `_local/archive/`，不保留旧命名的转发模块。
- 用户已授权撤销旧提交并按职责重组后重新commit；本轮用户已明确要求推送并合并远程仓库。先前已推送的历史采用revert保留，不强制改写远程分支。

- 当前提问交接50题在 `experiments/codeqa/question_dag/`：39/50；原始记录按题无损压缩并有逐文件哈希。08/10复用、39一次接口重试、22预算失败均显式保留。用户已明确授权删除本对话的其他中间尝试，辩论目录及其代码、来源证据依赖除外；清理依据见 `_local/question_handoff/cleanup_manifest.json`。

- 2026-12-21：ordinary_loop已替换为当前single loop + REPL，代码与提示词来自27/50实验；结果在experiments/codeqa/ordinary_loop/，历史common_loop 30/50保留。原始文件迁移4528份且逐文件哈希核验，50题离线回放完全一致；新运行使用独立runs目录。

- 2026-12-23：WebShop固定30题比较统一保存在`experiments/webshop/`，按第01—30题组织，每题包含五方法和ReAct五次轨迹，共270条；不按运行批次拆分。原始文件无损压缩并逐文件哈希核验，旧RLM适配成绩排除，CodeQA既有结果不变。

2026-12-23运行入口迁移：WebShop维护代码在experiments/webshop/adapted及dag_adapted，原环境在datasets/webshop/environment.py；统一输出到experiments/webshop/runs。CodeQA RLM维护入口在experiments/codeqa/rlm/adapter/run.py，复用原脚本、冻结task/system及原生64次调用保护；旧源码和原始成绩不变。
