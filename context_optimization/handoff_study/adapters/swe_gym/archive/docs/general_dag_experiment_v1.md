> Historical v1 documentation. Current algorithm: `../../general_dag/runtime.py`; dataset layout and current entries: `../datasets/README.md`. Local runtime variants below are retained for comparisons.

# General DAG 五题上下文交接实验 v1

本目录独立于旧实验。只准备离线材料、调度与工具适配、容器基线验证以及评分接线；没有 API 客户端、密钥读取或付费运行命令。`first_request.offline.json` 仅导出，不发送。

## 沿用的内容

- 五题为 Dask-6749、MONAI-5686、Pydantic-8511、Moto-5960、Conan-15121；Mypy 不在本轮。
- 使用 v3 已冻结的子目标摘要、原始 H 节点和相同 cut；不重新生成摘要，不放入续接结果、参考补丁或隐藏测试。
- 复用旧实验精确 image_id、base commit、checkpoint、模型设置（DeepSeek-V4.1-Flash，temperature=0，thinking disabled，输出 2048）、90 秒命令限制、180 秒官方测试限制。
- **全图**共用 24 次模型请求、30 次环境操作、6 次历史读取。spawn、读图、汇合所需模型请求也计入 24；不额外送规划/总结请求，不复刻 Moto v3 的三轮早停探针。
- 环境仍是无网络、无宿主挂载的 Docker 容器，工具为 execute_bash、str_replace_editor、finish；沿用输出截断和 /workspace 虚拟路径映射。read_history 保持 v3 的 S 子目标粒度。
- 在新鲜独立评分容器中运行原 FAIL_TO_PASS / PASS_TO_PASS。Dask、MONAI 保留原始复现检查；Pydantic 保留 30 秒复现及精确输出 `x(y=3) a(b=1)`；Moto、Conan 的原始复现标为不适用。
- 候选产品补丁相对于 base commit 导出，包含 Conan 的交接前修改；评分应用时先恢复 base，避免重复应用该修改。测试补丁仅由控制端加载。

## DAG 语义与有意的差别

`runtime.py` 复用 General DAG 的 Node 和工具 schema，单独实现代码任务调度，不修改原 demo、runtime 或旧交接 runner。

根节点 A 从冻结摘要及原题开始，自行决定是否 spawn；不预置“正确修法”或固定拆题答案。spawn 终止当前上下文，子节点显式指定来源；新阶段等待当前阶段全部结束，因此支持 A→B/C→D，D 可读取 B 和 C 的最终结果。`read_dag(verbose=true)` 返回显式来源结果，历史 S/H ID 不充当 DAG 节点 ID。

首版采用确定顺序的串行节点，共享一份 live checkpoint。保留多分支与汇合能力，但不声称获得并发加速。多个分支可能依次改动同一仓库，结果应说明修改和验证状态；最终以独立评分为准。

每节点内部保留所有下游消息、完整工具观察与回读结果，跨节点只传固定交接材料、节点 prompt 和显式发布结果。完整各节点日志保存在 trace 和 node_messages。**这改变了 v3 的下游上下文驻留方式，是新条件，不能并入原 v3 或旧五组比较。**初始摘要每个新节点都提供，明确计入输入成本。

分支中的局部普通回答只结束该节点；多分支阶段不允许 finish 结束全图。所有节点 yield 后创建有代码工具的 consolidation 节点，也消耗同一全局预算和节点上限（12）。最后的普通回答/finish 只代表模型停止，独立 task_completed 才代表评分完成。

## 文件与入口

- `driver.py prepare`：核验已有摘要/bundle hash、冻结配置与实现 hash，导出五份首轮请求。已有目录直接拒绝，不覆盖。
- `driver.py baseline-only`：校验 image/checkpoint，执行现有评分基线，不调用模型。所有输出只能写入新目录。
- `driver.run_case(..., complete=...)`：为未来授权运行保留依赖注入接口。省略 complete 时仅运行基线；本轮不会注入真实模型客户端。callback 可返回 assistant message，或 `{message, usage, finish_reason}`；记录实际 usage，缺失时标为不完整，绝不把未知费用当作零。精确请求/响应逐次保存，length 截断在执行工具前拒绝。
- `verify_offline.py`：禁用网络运行新旧离线测试，校验旧交接目录所有非缓存文件的前后 hash；结果是模拟验证，绝不是五题模型修复成绩。
- `verify_baselines.py`：依次验证五个真实容器基线，不提供任何模型 callback。
- `verify_tools.py`：用九条本地脚本响应驱动 Conan 的真实 shell、编辑器只读、历史回读、多来源汇合和评分；不调用模型、不改源码，保留预期失败，不计为模型修复结果。
- `scoring.py`：复用现有 priority evaluator，补回 Pydantic 原精确复现判据。

工作区 Python 3.12 可运行（工作区根目录）：

```powershell
./.rlm-runtime/python.exe -c "import sys; sys.path[:0]=['context-dag','context-dag/src']; from context_optimization.handoff_study.general_dag_experiment.driver import main; main()" prepare --release context-dag/context_optimization/handoff_study/general_dag_experiment/releases/20261203-v1

./.rlm-runtime/python.exe -c "import sys; sys.path[:0]=['context-dag','context-dag/src']; from context_optimization.handoff_study.general_dag_experiment.verify_offline import main; main()" --output context-dag/context_optimization/handoff_study/general_dag_experiment/offline_validation/NEW-NAME
```

容器基线用同一 Python 入口，把 action 改成 `baseline-only`，并提供 `--release`、完整 `--case` 和新的 `--output`。Docker 不可达应报告环境阻塞，不能记为任务失败；不自动 rebuild/pull 或更换依赖。

冻结版本如需修改，创建新 release，不改旧 lock。当前容器验证状态及离线测试结果见 `offline_validation/`，不能从 prepare 状态推断已经通过真实基线。

## 本次验证记录（2026-12-03）

- 冻结材料：`releases/20261203-v1/`，五份独立配置及首轮请求，均未发送。
- 离线测试：`offline_validation/20261203-v1-unit-02/report.json`，50 项通过（19 项新适配测试、27 项旧交接测试、4 项原 General DAG 测试），测试期间禁用网络；当时检查的 1,912 个旧文件前后 hash 一致。最终复核见 `offline_validation/20261203-v1-final-unit/`。
- 真实容器基线：`offline_validation/20261203-v1-containers/report.json`，五题都匹配原基线，共 628 个官方测试、8 个预期失败、0 error、0 skipped，所有回归测试通过；这不是修复结果。
- 上述容器验证过程中，旧目录的 Moto original-v1 运行记录和版本索引出现其他工作更新，报告如实保留 `legacy_files_unchanged=false`，进程也因此退出 1；五题 `all_baselines_verified=true`。本适配器没有写入那些路径，不能把这次全目录检查称为通过。最终复核保存逐文件 hash，冻结输入另有独立 hash 验证。
- 真实工具接线：`offline_validation/20261203-v1-real-tool-wiring/wiring_report.json`，全部九项检查通过，Conan 原有产品 diff 完全保留，未修改产品源码，旧目录前后 hash 一致。其 metrics 中 9 次 model_calls 是脚本驱动的逻辑轮次，真实模型 API 调用为 0；缺失 usage 不代表模型零成本运行。

所有新产物仅在本目录内，不改原 General DAG 实现、旧 runtime、冻结摘要或旧实验结果。本轮尚无 General DAG 的真实模型任务成功率或 token 节省结论。
