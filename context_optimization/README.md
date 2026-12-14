# General DAG

General DAG 是一个由模型驱动的任务执行框架，将工具调用任务组织为多个具有明确子目标的上下文节点。模型在执行过程中决定如何分工、如何交接，以及何时读取已有节点的详细记录；节点之间通过摘要传递调查结果，最后由 finalizer 汇总作答。

项目围绕三个问题展开：**如何划分任务、如何组织节点记忆、如何将已有证据传给后续节点**。当前实现包含子目标控制、动态创建后续节点、自动摘要、轨迹归档和按需回读，并在 CodeQA 上与普通连续工具循环、RLM进行对比。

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
所有节点结束 → finalizer 回读、汇总 → 输出答案
                         ↓ 需要补查
                  spawn新节点 → 调查、摘要 → 新一轮finalizer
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

摘要在节点结束时生成。后续节点默认获得历史摘要，需要具体命令、代码片段或观察细节时，通过 `read_dag(node_ids=[...])` 读取此前阶段指定节点的摘要和完整轨迹。finalizer 接收全部节点摘要，也可通过 `read_dag` 回查后再作答；它不能直接调用环境工具，但可以用 `spawn` 创建有明确问题和证据要求的补查节点，待其归档后重新审查。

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

普通节点常规上限30轮，finalizer跨审查轮次共32轮；所有worker、摘要、复核和一次到限收尾请求共享默认64次模型调用预算。全局预算耗尽仍可能没有最终答案。错误参数与执行异常可反馈给模型修复；无参数工具空字符串兼容仅限真正无参数schema。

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

模型调用示例见 [general_dag/demo.py](general_dag/demo.py)，实验设置与结果见 [CodeQA](experiments/codeqa/README.md)。

## CodeQA实验结果

三种方法对同一组50道Code Repository Understanding题目作答，使用DeepSeek-V4.1-Flash，关闭思考，temperature=0，单次输出上限3072 tokens。明确最终选项评分已用同一提取程序交叉核验。

| 方法 | 明确选项正确 | 模型调用 | 逻辑tokens |
| --- | ---: | ---: | ---: |
| General DAG | 37/50（74%） | 1,088 | 11,712,007 |
| Common loop | 30/50（60%） | 458 | 5,605,662 |
| RLM | 37/50（74%） | 749 | 47,580,260 |

General DAG通过子目标节点、自动摘要和可补查的finalizer完成任务；Common loop保留单一消息上下文，通过隔离工具环境读取代码文本；RLM采用论文公开提示词、固定版本运行时和LocalREPL，depth=1。三种控制器的预算、环境与终止方式见各自设置。

General DAG的37/50包含用户指定纳入的第7、10、14、22题成功重跑结果，替换前为33/50；它是定向重跑后的选择汇总，不是一次全新独立运行。表中调用及tokens只统计各方法入选的逻辑轨迹，不包含General DAG未入选的重跑和其他历史开销，也不等同新增费用。这些端到端描述性结果不用于单独归因上下文管理收益或判断稳定性。

- [General DAG当前50题与稳定性分析](experiments/codeqa/general_dag/README.md)（原30题完整记录在其historical30/）
- [实验总览](experiments/codeqa/README.md)
- [Common loop设置与50题记录](experiments/codeqa/common_loop/README.md)
- [RLM设置与50题记录](experiments/codeqa/rlm/README.md)

后续探索另收录40条选定轨迹，覆盖36道不同任务，按数据集和方法保存；同题结构/prompt重跑只收录最后一次实际执行且接口合格的版本。结果、配置、实际提示词、原始交互与源码快照见[实验总览](experiments/README.md)和[逐题入口](experiments/index.html)。这些任务专用设置不合并进上述CodeQA 50题分数，较早轮次仍留在本地归档。

## 项目结构

```text
context_optimization/
├── general_dag/          General DAG执行器、记忆机制、测试与架构说明
├── ordinary_loop/        普通连续工具循环，作为实验对照
├── datasets/             数据准备、样本清单、环境和独立评分
├── experiments/          实验控制器、提示词、预算与结果
│   └── codeqa/
│       ├── general_dag/  当前50题选择汇总、分析及原30题historical30/
│       ├── common_loop/  50题设置、结果与逐题记录
│       └── rlm/          50题设置、结果与逐题记录
├── experiment_support/   公共API客户端与记录工具
└── _local/               本地运行、历史材料与临时验证
```

源码、实验设置和CodeQA正式结果纳入Git；大型数据和本地运行产物通过忽略规则管理。文件维护与后续实验的保存方式见[目录维护手册](ORGANIZATION.md)。仓库基础框架见[外层项目介绍](../README.md)。
