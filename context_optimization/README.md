# General DAG

当前外层实现是 [general_dag/runtime.py](general_dag/runtime.py)：直接采用本次WebShop实验实际使用的提问交接版本，**不包含`mend`、`set_subgoal`或`check_subgoal`原语**。原`general_dag`目录已归档；`general_dag_mend`与两个实验各自的执行源码、提示词和成绩保留不变。

## 两个实验在哪里

| 实验 | 结果与完整记录 | 可运行代码 | 数据／环境 | 怎么运行 |
|---|---|---|---|---|
| CodeQA · 固定50题 | [experiments/codeqa/](experiments/codeqa/README.md)，各方法目录保存逐题结果及原始轨迹 | DAG：`question_dag/`；单循环：`ordinary_loop/`；Compiler：`llmcompiler/adapter/`；RLM：`rlm/adapter/`；Voting：`voting/`，均在该实验目录下 | [datasets/codeqa/final50/](datasets/codeqa/final50/README.md) | [CodeQA HOW_TO_RUN](experiments/codeqa/HOW_TO_RUN.md) |
| WebShop · 连续30题 | [experiments/webshop/](experiments/webshop/README.md)，[30题总表](experiments/webshop/index.html)，`cases/`每题包含所有方法与ReAct五条轨迹，共270次物理运行 | [adapted/](experiments/webshop/adapted/)运行ReAct、Voting、RLM、Compiler；[dag_adapted/](experiments/webshop/dag_adapted/)运行DAG | [datasets/webshop/](datasets/webshop/README.md)，含环境客户端、原作者服务源码与数据选择；大型商品数据和索引保留在本地 | [WebShop HOW_TO_RUN](experiments/webshop/HOW_TO_RUN.md) |

[全部实验入口](experiments/README.md)。新运行写入各实验的`runs/`或`batches/`，不覆盖已归档结果。原始请求、响应、配置、实际提示词及源码快照保存在逐题记录中；历史版本以这些快照为准。

## 当前DAG的整体逻辑

```text
完整原题 → 根节点A调查并提出具体问题
                    ↓ spawn
           子节点按来源依赖就绪后并行调查
                    ↓
          回答收到的问题，再spawn或yield
                    ↓
       自动生成精简观察，归档答案与完整轨迹
                    ↓
          finalizer汇总证据、继续真实操作
             ↓ 需要补查           ↓ 任务结束
          spawn新问题         返回真实结果
             ↓
        补查节点结束后回到同一个finalizer
```

### 提问、交接与调度

每个普通节点收到完整原题、自己的具体问题和已有节点记忆。它调查并回答收到的问题，再决定是否产生后续问题。`spawn`结束当前普通节点，由运行时分配新节点ID；当前节点不会因子节点结束而恢复。子节点在父节点与所声明的`sources`均已归档后启动，独立节点可以并行。问题分解用于当前需要调查的证据，不预先把尚未确定的后续动作当作已知步骤。

`yield`结束当前节点并提交答案。普通节点结束后，运行时保存节点ID、阶段、问题、答案、是否回答、精简观察和完整轨迹入口。模型不需要声明子目标或逐轮给出完成判定。

### 节点记忆与回读

自动摘要将调查结果整理为`observation`、`state`、`evidence_refs`和程序分配的`item_id`。证据编号必须来自节点实际可见的原始工具结果，控制动作回执不能充当原始证据。

摘要校验失败会反馈错误并重试一次；再次失败时保留空观察，同时保留节点答案和完整轨迹，不直接丢弃整题。没有原始证据可引用的节点直接保留空观察。`read_dag()`读取已归档记忆，`read_dag(node_ids=[...])`按需展开对应节点的完整交互；历史嵌套回读使用节点引用，避免将相同轨迹递归复制进上下文。

本版本没有`mend`工具，节点不通过额外修订原语改写先前观察。

### 普通节点、私有探索与finalizer

当前复制的版本保留本次交互任务的环境约定：普通节点在各自私有副本中用`explore`调查，副本从已捕获的真实动作前缀建立，副本的导航与选项不会转移到真实环境。只有finalizer通过`observe`读取真实状态、通过`act`执行真实动作。

finalizer保留自己的消息历史，执行真实动作后接收反馈并继续，不会每次重启整个DAG。证据不足时可`spawn`补查节点，补查完成后继续使用同一个finalizer上下文。在WebShop中，真实购买返回结束状态后才结束任务，文本推荐和私有副本都不能完成购买。

### 原语和预算

| 原语 | 作用 |
|---|---|
| `read_dag` | 查看图、归档记忆和指定节点轨迹 |
| `spawn` | 提交当前问题的答案，并创建带具体问题和来源的后续节点；finalizer可发起补查 |
| `yield` | 普通节点回答问题并结束 |
| `explore` | 普通节点在自己的环境副本中调查 |
| `observe` | finalizer读取当前真实状态，不推进环境 |
| `act` | finalizer按当前状态修订号执行一个真实动作 |

环境与模型通过`build(environment_tools, execute)`和`complete(messages, tools)`接入。模型调用总预算覆盖普通节点、摘要、finalizer和纠正调用；本地轮次、节点数量与并发上限由调用参数限定。WebShop本组使用100次模型调用、最多12个节点、每普通节点30轮、finalizer32轮、最多4个节点并行；真实动作最多50步，真实＋私有探索＋回放总计最多100步。

接口响应格式错误由实验适配层反馈模型，在同一上下文内重新输出，纠正仍计入原预算；普通工具错误按运行时反馈处理，不以参考答案干预决策。具体调用协议和完整提示词见[当前核心](general_dag/README.md)、[运行代码](general_dag/runtime.py)及[prompts_en.md](general_dag/prompts_en.md)。

## WebShop · 同组连续30题结果

| 方法 | 平均得分（百分制） | 满分数 | 满分率 |
|---|---:|---:|---:|
| DAG | **84.17** | **21/30** | **70.00%** |
| Compiler | 80.56 | 21/30 | 70.00% |
| ReAct Voting@5 | 75.83 | 17/30 | 56.67% |
| ReAct | 67.50 | 15/30 | 50.00% |
| RLM | 57.78 | 14/30 | 46.67% |
| Voting | 55.56 | 13/30 | 43.33% |

使用本地10k商品环境、种子233及固定30道指令；不是论文官方500题评测。模型为DeepSeek-V4.1-Flash、关闭思考，单次输出上限3072 tokens。RLM使用修正后的整题单次原生completion重跑结果；其余方法按用户要求沿用完成记录再补齐，实际提示词版本和来源逐题保留。ReAct Voting@5对每题五次完整轨迹的实际购买投票，不按得分挑选。全部270条轨迹及18,591个原始文件已通过离线核验。

[设置和核验](experiments/webshop/README.md) · [逐题结果、提示词和轨迹](experiments/webshop/index.html) · [运行说明](experiments/webshop/HOW_TO_RUN.md)

## CodeQA · 同组50题结果

| 方法 | 正确数 | 正确率 | 选定轨迹已报告tokens |
|---|---:|---:|---:|
| 提问交接DAG | **39/50** | **78.00%** | 33,173,150 |
| RLM | 37/50 | 74.00% | 47,580,260 |
| Voting@3 | 31/50 | 62.00% | 6,390,755 |
| Voting@5 | 31/50 | 62.00% | 9,907,037 |
| Ordinary loop + REPL | 27/50 | 54.00% | 4,111,337 |
| Compiler | 25/50 | 50.00% | 24,256,297 |

CodeQA是各方法当时固定实现的历史50题结果；DAG对应保留在`general_dag_mend`和实验快照中的提问交接版，**没有用刚替换的外层无mend版本重新跑CodeQA**。08、10按用户要求复用，39接口中断后补跑，22预算耗尽保留；Voting@5包含用户指定的一次超时替换。完整取舍见各方法说明，旧General DAG定向重跑等历史对照保留在[CodeQA总入口](experiments/codeqa/README.md)。

表中tokens为选定轨迹已报告用量，不是新增费用；Voting@5包含复用的前三次轨迹，不应与Voting@3重复相加。当前模型均为DeepSeek-V4.1-Flash、关闭思考；各方法预算、工具协议和采样设置按实际配置保留，不能将两组实验混作同一协议。

[CodeQA结果与各方法入口](experiments/codeqa/README.md) · [DAG50题原始记录](experiments/codeqa/question_dag/index.html) · [运行说明](experiments/codeqa/HOW_TO_RUN.md)

## 目录

```text
context_optimization/
├── general_dag/               # 当前外层：本次实验的提问交接、无mend版本
├── general_dag_mend/          # 保留的CodeQA提问交接与mend实现
├── ordinary_loop/             # Single loop + REPL核心
├── llmcompiler/upstream/      # 固定原作者源码
├── experiments/
│   ├── codeqa/                # 50题结果、各方法入口、HOW_TO_RUN.md
│   └── webshop/               # 连续30题结果、各方法入口、HOW_TO_RUN.md
├── datasets/
│   ├── codeqa/final50/        # CodeQA公开输入与独立评分材料
│   └── webshop/              # WebShop环境、原服务源码、样本与数据引用
├── experiment_support/        # 公共接口及REPL支持
└── _local/                    # 大型数据、旧运行与归档；不是当前维护入口
```

旧外层`general_dag`归档位置及逐文件哈希见[general_dag/promotion.json](general_dag/promotion.json)。两个实验的源码和结果没有随本次外层替换而改写。
