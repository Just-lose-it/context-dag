# General DAG

General DAG 是一个由模型驱动的任务执行框架，将工具调用任务组织为多个具有明确子目标的上下文节点。模型在执行过程中决定如何分工、如何交接，以及何时读取已有节点的详细记录；节点之间通过摘要传递调查结果，最后由 finalizer 汇总作答。

项目围绕三个问题展开：**如何划分任务、如何组织节点记忆、如何将已有证据传给后续节点**。当前实现包含子目标控制、动态创建后续节点、自动摘要、轨迹归档和按需回读，并在 CodeQA 上与普通连续工具循环进行对比。

## 执行流程

任务从根节点开始。每个节点先观察当前状态，再声明一个子目标、选择理由和完成条件，随后调用任务工具进行调查。每批环境操作结束后，模型检查子目标的完成情况；完成后可以创建后续节点继续工作，也可以直接结束当前节点。

```text
原始任务
   ↓
根节点：观察 → 声明子目标 → 调用工具 → 检查完成情况
   ↓
节点结束，自动生成摘要并归档完整轨迹
   ↓
后续节点：接收已有摘要，按任务需要继续调查或读取历史
   ↓
所有节点结束 → finalizer 汇总证据并输出答案
```

`spawn` 可以创建多个负责不同调查范围的节点，也可以创建一个继续处理剩余问题的节点。每个后续节点通过 `sources` 指定已有来源节点，形成任务之间的依赖关系。当前执行器按阶段串行处理节点。

## 节点记忆

记忆组织借鉴 HiAgent，将当前调查和已经结束的工作分开保存。

| 信息 | 保存与使用方式 |
| --- | --- |
| 当前节点的交互 | 完整保留模型消息、工具调用和观察 |
| 已结束节点的结果 | 自动整理为子目标、完成状态、关键观察、未解决问题和证据ID |
| 已结束节点的详细过程 | 归档为原始轨迹，后续节点可通过节点ID读取 |
| 最终答案 | finalizer 根据原始任务和节点摘要综合生成 |

摘要在节点结束时生成。后续节点默认获得历史摘要，需要具体命令、代码片段或观察细节时，通过 `read_dag(node_ids=[...])` 读取此前阶段指定节点的摘要和完整轨迹。finalizer 接收全部节点摘要，也可通过 `read_dag` 回查后再作答；它不能调用环境工具或创建新节点。

## 控制接口

| 接口 | 作用 |
| --- | --- |
| `set_subgoal` | 声明当前子目标、选择理由和完成条件 |
| `check_subgoal` | 根据已有观察判断子目标是否完成 |
| `spawn` | 结束当前节点，为后续节点指定任务范围和来源节点 |
| `yield` | 结束当前节点 |
| `read_dag()` | 查看节点登记信息和全部可见的历史摘要 |
| `read_dag(node_ids=[...])` | 读取指定历史节点的摘要和完整交互 |
| `read_dag(verbose=True)` | 展开全部可见历史轨迹；同时提供 node_ids 时仅展开指定节点 |

当前实现位于 [general_dag/runtime.py](general_dag/runtime.py)。更详细的执行状态和记忆流程见 [General DAG说明](general_dag/README.md)与[架构图](general_dag/architecture/current_architecture.svg)。

## 使用方式

调用方提供任务工具定义 `environment_tools`、工具执行函数 `execute(name, arguments)` 和模型回调 `complete(messages, tools)`，即可将 General DAG 接入具体任务：

```python
from context_optimization.general_dag.runtime import build

runtime = build(environment_tools, execute)
trace = []
answer = runtime.run(task, complete, trace=trace, max_nodes=12, max_turns=32)
```

`trace` 记录节点控制、工具观察、摘要和归档事件。实验控制器负责统计worker、摘要和finalizer的调用，并统一管理模型与环境预算。

从 `context-dag` 仓库根目录安装并运行离线测试：

```powershell
python -m pip install -e . pytest
python -m pytest -q context_optimization/general_dag
```

模型调用示例见 [general_dag/demo.py](general_dag/demo.py)，接入实际任务的控制器见 [experiments/codeqa/experiment.py](experiments/codeqa/experiment.py)。

## CodeQA：与普通loop对比

在 LongBench v2 的 CodeQA 子集中选取30道题，每题分别运行 General DAG 和普通loop，共60次正式运行。普通loop在同一段连续对话中保留全部历史，持续调用工具并直接作答；General DAG使用子目标、摘要交接和最终汇总流程。该正式集合使用旧版单次作答 finalizer，具体实现以结果包的源码与提示词快照为准，不包含当前新增的 finalizer 回查。

两组使用 DeepSeek-V4.1-Flash，关闭思考模式，共用原始输入与工具。每题每组最多64次模型调用、80次环境操作，单次输出最多3072 token；DAG最多12个节点，每节点32轮，摘要与finalizer计入全局模型预算。

| 指标 | General DAG | 普通loop |
| --- | ---: | ---: |
| 选项正确 | 19/30（63.3%） | 19/30（63.3%） |
| 模型调用 | 593 | 269 |
| 环境工具调用 | 332 | 378 |
| 总token | 4,587,191 | 2,998,708 |

本次对比中，两种方法的选项正确率相同，General DAG的总token高约53%。DAG在19道题中创建了后续节点。逐题分析重点关注跨分支判断标准、子目标完成条件、节点交接时机，以及finalizer如何使用已有证据。

- [结果总表与完整轨迹](experiments/codeqa/results/index.html)
- [逐题分析与实际节点结构](experiments/codeqa/results/analysis/report.html)
- [统计汇总](experiments/codeqa/results/summary.json)
- [实验设置与运行命令](experiments/codeqa/README.md)

## 项目结构

```text
context_optimization/
├── general_dag/          General DAG执行器、记忆机制、测试与架构说明
├── ordinary_loop/        普通连续工具循环，作为实验对照
├── datasets/             数据准备、样本清单、环境和独立评分
├── experiments/          实验控制器、提示词、预算与结果
│   └── codeqa/
│       ├── results/      30题正式记录、轨迹、分析与实验源码快照
│       └── report/       Word报告与版本说明
├── experiment_support/   公共API客户端与记录工具
└── _local/               本地运行、历史材料与临时验证
```

源码、实验设置和CodeQA正式结果纳入Git；大型数据和本地运行产物通过忽略规则管理。文件维护与后续实验的保存方式见[目录维护手册](ORGANIZATION.md)。仓库基础框架见[外层项目介绍](../README.md)。
