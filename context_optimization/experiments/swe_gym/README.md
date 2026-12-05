> 2026-12-06职责重构：环境与独立评分已放入datasets/swe_gym/environment.py，当前目录只保留对比控制器、协议和提示词。旧sym名称不再作为入口。
> 2026-12-06整理：已准备数据全部保留；原runs/冒烟和诊断输出归档到../../_local/archive/20261206/sym_runs/。下文已有运行路径为历史说明。后续执行使用新的runs/<name>/，默认忽略，不计作当前需提交的实验结果。

# General DAG 与普通 loop 对照实验

本目录保存General DAG与普通loop在SWE-Gym上的对照控制器。题目、候选池、筛选结果、原始测试、环境镜像 ID 和环境核验记录统一位于 `../../datasets/swe_gym/dag_loop/`。

## 对照条件

两组从同一原始 `base_commit` 的干净仓库开始，不输入历史轨迹、摘要、中途补丁、复现脚本或参考解法。每组使用独立容器，使用相同模型、工具、测试和全局预算。

模型启动前还会将 Git 历史收缩为原始提交及其源码树，清除其他引用、reflog 和不可达对象，防止从兼容镜像的较新提交读取修复。

- `general_dag`：直接复用 `../../general_dag/runtime.py` 当前实现，每个节点一个子目标，结束时自动摘要，可回查旧节点轨迹。所有节点串行操作同一个仓库。全局模型请求上限包含摘要和最终汇总。
- `loop`：单个连续 ReAct 对话，保留全部消息与工具观测，不压缩、不重置、不委派。

`protocol.json` 默认每组 64 次模型请求、80 次环境操作、最多输出 3072 tokens；DAG 最多 12 节点、每节点最多 32 轮。DAG 专有的控制工具调用仍消耗模型请求。相同请求上限并不等于相同 token 费用，原始 usage 和耗时分别记录。第一轮为一次重复，正式研究应增加预先指定的重复次数。两组顺序按固定随机种子决定。

`prompts/` 保存此次 prompt 的可阅读快照。运行时从 `runner.py` 的 COMMON/LOOP 和当前 DAG runtime 组合实际 prompt；开始实验时保存源代码快照和 SHA-256。没有沿用写死 Pydantic 的旧 runner。

## 运行

在 `context-dag` 仓库根目录的 PowerShell 中执行。此机器可用的 Python 是 `D:/a/python.exe`；PATH 中的 `python.exe` 是不可用的 WindowsApps 别名。

```powershell
# 验证冻结数据与可运行题目清单，不调用模型
& D:/a/python.exe context_optimization/experiments/swe_gym/runner.py check

# 导出两组首个请求到数据集目录，不调用模型
& D:/a/python.exe context_optimization/experiments/swe_gym/runner.py preview

# 在终端为当前进程设置 PARATERA_API_KEY 后，启动配对实验
& D:/a/python.exe context_optimization/experiments/swe_gym/runner.py run --output context_optimization/experiments/swe_gym/runs/pair-01
```

可以加 `--cases 10_pydantic__pydantic-8511` 只运行指定的合格题。输出目录必须不存在。程序对每组运行重新核验基线，再调用模型；基线变化会中止。没有自动重试、恢复或追加预算。API key 只从环境变量读取，不写入实验文件。准备阶段没有调用付费模型。

每组输出 `initial_state.json`、完整请求/响应与 usage、`trajectory.json`、`candidate.patch`、独立测试日志、JUnit 和 `result.json`。配对计划和最终配置位于 `experiment.lock.json`。只有产品包目录的补丁进入评分，不将模型修改的测试带入评测。原始官方测试在独立、离线、干净的容器中应用。

离线控制器检查已通过：8 项协议单测，以及 `runs/offline_controller_smoke_v2/SMOKE_ONLY.json` 中的两组真实容器链路检查。假模型只执行 `pwd`，未修复原题，因此评分应保持基线失败；这些文件不属于模型实验结果。可用 `verify_offline.py --output <新目录>` 重跑零 API 检查。较早的 `offline_controller_smoke/` 保留了假回调未遵循 DAG 动态工具状态的诊断，不计入通过结果。

## 数据与解释边界

数据是否能跑以数据目录中的 `release.lock.json` 的 `ready_cases` 为准。只有原始基线恰好出现预期目标失败、回归测试通过、参考修复后所有冻结测试通过的题才会进入清单。参考补丁仅用于独立评测器的正对照，不给实验模型。

某些历史 PASS_TO_PASS 参数 ID 受 Python/pytest 表示变化影响时，会展开为原测试函数的全部参数用例；实际 ID 冻结在 task.json，`regression_selector_expansion` 标明是否扩大。FAIL_TO_PASS 不做这种模糊匹配。

这不是以前的中途交接实验，新的成功标准为冻结的官方目标与回归测试全部通过，不额外依赖旧轨迹中的复现脚本。已用过的旧题标记为开发集，新题也按环境可用性筛选；不能据此声称整个 SWE-Gym 的无偏成功率或 DAG 并行加速。模型声明完成、DAG 是否实际拆分、独立测试成功分别记录。
