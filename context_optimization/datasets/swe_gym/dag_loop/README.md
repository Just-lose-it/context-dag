# SWE-Gym：DAG／loop 原始起点数据

实验代码、prompt、配置与运行结果在 `../../../dag_loop_comparison/sym/`。本目录仅维护数据及其准备流程，不复用旧交接点作为实验起点。

- `sources/`：官方 SWE-Gym-Lite 完整 230 条候选题及获取时 Hub SHA。原始候选数据含解法和测试，仅供准备与评测，不作为模型输入。来源：[官方数据集](https://huggingface.co/datasets/SWE-Gym/SWE-Gym-Lite)。Dataset Viewer API 返回值与 Hub SHA 分别记录，不声称是该 SHA 下 Parquet 的逐字节下载。
- `old20_audit.json`：旧 20 题逐题审查。没有兼容镜像的题保留为 reserve；mypy 因旧复现超时与补充测试 skip 暂隔离。
- `candidate_index.json`：230 条候选题的索引、旧题重叠情况和本轮候选标记。新题选择不参考两组实验结果。
- `cases/<case>/task.json`：原始题干、base_commit、冻结镜像、精确测试选择器、产品目录；runner 只将 problem_statement 传给模型。
- `cases/<case>/evaluator_only.json`：官方参考补丁、测试补丁、FAIL_TO_PASS 和 PASS_TO_PASS。只供独立评测器读取。
- `validation/<case>/`：依赖检查、基线测试、参考修复正对照、readiness。
- `preparation_attempts/`：失败的准备尝试，保留以便审计，不计入模型实验。
- `release.lock.json`：唯一的可运行题清单与数据 SHA-256。`ready_cases` 之外的题不可直接启动。

`prepare.py` 复用已有兼容环境，取题目精确原始 Git 提交，删除中途改动和旧复现/回放文件，建立独立 fresh 镜像。在不同容器中运行基线与参考修复的官方测试。只有基线失败集合恰好对应目标测试、回归无失败、参考修复全部通过的题才合格。参考修复从不应用到 agent 镜像。

## 本轮结果（2026-12-05）

审查旧 20 题与官方 Lite 全部 230 条候选，对 6 道旧题和 6 道新题实际恢复原始环境并验证。最终 9 题合格（旧题 5 道、新题 4 道），每组冻结测试合计 774 项。

| 合格题 | 来源 | 测试数 | 原始失败数 | 参考修复后失败数 |
| --- | --- | ---: | ---: | ---: |
| dask-6749 | 旧题 | 287 | 2 | 0 |
| MONAI-5686 | 旧题 | 10 | 2 | 0 |
| pydantic-8511 | 旧题 | 169 | 1 | 0 |
| moto-5960 | 旧题 | 158 | 2 | 0 |
| conan-15121 | 旧题 | 4 | 1 | 0 |
| moto-5885 | 新题 | 3 | 2 | 0 |
| pydantic-8500 | 新题 | 45 | 1 | 0 |
| pydantic-8525 | 新题 | 46 | 1 | 0 |
| pydantic-8583 | 新题 | 52 | 1 | 0 |

本轮实际尝试但不纳入的题：旧 pydantic-8316 展开后的回归集合有 1 项 skip；新 moto-5699 缺少 pytz，无法收集测试；新 pydantic-8567 在基线和参考修复后均有 3 项回归失败。没有放宽通过条件或用源数据的成功标签替代核验。其余旧题和 Lite 候选保留为未就绪候选，不混入可运行集合。

准备过程（仓库根目录）：

```powershell
& D:/a/python.exe context_optimization/datasets/swe_gym/dag_loop/prepare.py --resume
```

`--retry-failed` 会先归档失败的准备记录再重做；这是环境准备重试，不是模型实验重试。可以用 `--only <case> ...` 限定候选题。准备时拉取原始 Git 提交需要网络，实验容器与评测容器禁用网络，不挂载宿主目录。不以旧轨迹成功标签代替实际环境核验。
