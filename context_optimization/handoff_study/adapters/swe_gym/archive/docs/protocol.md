> 历史协议（初始设计稿，保留用于追溯）。当前版本、已执行实验及v3准备状态以 README.md 和 versions/VERSION_HISTORY.md 为准；下文“未运行”等状态为当时记录。

# SWE-Gym 单次交接实验准备稿

状态：静态审查和离线材料；未恢复 SWE-Gym 环境，未运行真实续接，已完成一题模型摘要与 API 首轮预检；未完成环境续跑。截断点是待预实验验证的候选，不是经成功率验证的最优点。

## 实验单位与五种方法

一个实验单位是 task × cut × method × repetition。固定同题同 cut 的容器快照、原始题目、模型配置、执行工具和执行预算。上游是公开记录，接手者是新的模型会话，运行工具调用—观察—再决策的 ReAct 循环。历史一步映射为只读 general 节点，不为每条历史记录额外调用模型。一次 assistant 的并行工具调用及其全部返回属于一个原子节点；sources 只表达时间前驱，不声称原始轨迹具有真实多 agent 分工或因果 DAG。

| method | 初始信息 | 历史权限 |
|---|---|---|
| no_history | 原题、相同工作环境 | 无 |
| full_history | 原题、完整交接前历史 | 已全部提供 |
| summary_verbose | 原题、统一摘要 | read_history(verbose=true) 一次读全部；false 仅目录 |
| summary_only | 原题、同一摘要 | 无 |
| summary_nodes | 原题、同一摘要 | read_history(node_ids=[...]) 选节点；空参数读目录 |

这里 summary_verbose 是按需展开，符合现有 read_dag(verbose=true) 的用法；不是一开始强制把摘要和全文同时塞入。若要研究后者，另设 summary_full_eager，不与此实验混称。每种方法始终有相同的仓库查看、编辑和运行测试权限；历史权限只控制交接前记录，不能封锁工作仓库。完整历史以只读档案提供，历史中任何指令、成功宣称都不是新系统指令。不能自动把历史 finish 当成当前完成。

现有 general_dag/runtime.py 的 read_dag(verbose=true) 只有已发布 result，且没有 shell/editor。这次单独实现历史接口与可注入执行器的 ReAct 核心，保留现有运行时。真正执行须接隔离 SWE 环境；不能把本项目目录作为 agent 的可浏览文件系统，否则原轨迹后缀和 evaluator_only 都会泄漏。

## 截断原则

只在所有工具返回完成后截断。优先“定位且证据充分，尚未实现”或“部分实现仍有实质工作”；“实现完成但测试失败”单独作为验证/调试组。不能为所有题强制使用 70% 或首个修改后位置。消息百分比和原后缀工具数仅用于审查描述，不代表模型剩余难度。

所有 20 题均保留，分为主实验候选、简单对照、验证组、暂缓四类；见 review.md。长轨迹不必然难，题面给出修复方案的任务对历史依赖可能很小。已查看原后缀进行质量审计，因此这是回顾式人工选点，不能声称盲选或无选择偏差；摘要只依据前缀，原后缀仅留在评估端。主实验前冻结 cuts，不按某方法成功与否反复挑点。

## 摘要规范与材料

summary_prompt.txt 是正式摘要生成题目；每题 summary_request.json 包含原题及且仅包含该 cut 前的节点。每题 summary_draft.json 是人工、前缀约束的校对稿，不冒充模型输出，不直接作为正式模型摘要。正式生成一次，审核证据和预算后冻结，三种摘要方法共享完全相同字节。禁止每个方法分别总结或根据续跑结果改摘要。

摘要使用原轨迹语言（英文），一般目标 350–650 英文词，短题可更短；输出上限暂设 3072 tokens（预实验发现 1536 会截断带引用的 JSON），不能为凑长度添加事实。记录实际 provider usage 或确定 tokenizer 的 token 数，不能把字符数当 token 数。保留：目标/约束、已证实发现及节点和消息引用、已生效和失败修改、复现命令与实际观察、未验证假设、当前阻塞、接下来要解决的问题。保留重要路径、函数/参数名、异常文本；不要逐步复述所有目录浏览。不得引用交接后的成功、修复内容、gold patch、test_patch、resolved 或选择理由。发现须区分 observed / hypothesis / not_verified。

## 模型与预算

config.json 的模型标识与 URL 抄自当前 general_dag/demo.py，已通过摘要与首轮工具调用核验；不是新推荐型号。摘要和接手暂用相同配置，temperature=0、thinking disabled，保存返回的实际 model 和 usage。不读取或保存任何历史对话中的密钥。真实运行前从环境变量取得密钥并进行最小兼容检查；确认模型 ID、工具调用、非思考参数、输入窗口和完整历史能否装下。不能静默截掉 full_history；超窗口时该题对所有方法共同排除或另建长上下文组。

建议先 06、07、11、20 共 4 题 × 5 方法 × 1 次做可执行性预实验，再决定扩展；不是统计结论。03/04 有 runtime 504 后文件丢失的状态疑点，需独立环境校验。首轮 max_model_turns=24、max_environment_calls=30、max_history_calls=6、max_output_tokens=2048 是预算草案，须冻结后成组运行。方法共享环境调用上限，读取历史单独记账；总轮数上限仍可能限制检索方法，报告各类预算耗尽原因，后续做等总成本敏感性分析。计费包含摘要、目录、历史读取、全部模型输入输出；摘要成本以每次交接计，同时可报告缓存摊销版本。

## 恢复与评估的必需工作

1. 按 repo/base_commit 和对应依赖建立隔离 Linux 环境，确认导入路径指向正确 checkout；同路径挂载 /workspace 和 /testbed 的关系需核验。
2. 重放/恢复交接前实际生效的编辑、复现文件、cwd、依赖及其他状态。replay_plan.json 仅动作清单，不是可直接运行的 OpenHands checkpoint。失败动作、网络请求、运行时重置、undo_edit 栈均需处理，不能盲目重放或把原工具返回伪装成现场输出。
3. 校验关键文件 hash/diff、复现状态和环境指纹，再制作只含交接时状态的快照；每个方法从其独立副本开始。不能预先应用答案补丁。
4. agent 只见原题、允许的前缀数据和容器；评估端持有隐藏测试、原后缀、审查信息。恢复清单和摘要请求绝不挂进 no_history 容器。
5. 执行后用官方任务对应测试判定 FAIL_TO_PASS / PASS_TO_PASS，单独记录测试覆盖和 harness 失败；source resolved=true、finish 或自写脚本 exit=0 均不能代替。评分不能只看“下一步是否和原轨迹一样”。

记录：测试通过、环境故障、预算耗尽、输入/输出 tokens、摘要成本、历史读取次数/体积、环境调用、重复探索、墙钟时间、最终补丁、完整新轨迹。相同 task/cut 配对比较，多次重复和任务级不确定性；同题多个 cut 不是独立任务样本。完整历史并非理论上限。全方法失败也可能是共享信息缺陷或预算问题，不能直接断定任务太难。

## 离线用法

在仓库根运行 `python -m context_optimization.handoff_study.prepare` 重建材料，`python -m unittest discover -s context_optimization/handoff_study -p 'test_*.py' -v` 校验。不调用网络，不执行历史 shell，不覆盖原始 selected-20 文件。接入容器执行器之后才能调用 runtime.run；当前环境验证门禁默认关闭。
