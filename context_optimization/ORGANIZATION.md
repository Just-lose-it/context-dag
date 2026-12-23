# 目录维护手册

更新：2026-12-14。按职责存放代码；文件位置与是否提交Git分别判断。

## 五个入口

| 目录 | 职责 | Git边界 |
| --- | --- | --- |
| general_dag/、ordinary_loop/ | 当前算法与对照实现、测试、架构说明 | 提交 |
| datasets/<dataset>/ | 数据获取与准备、样本定义、输入校验、环境工具、独立评分 | 提交源码和必要元数据；忽略大型题目正文、评测输入和环境生成物 |
| experiments/<dataset>/ | 实验问题、比较条件、预算、提示词、执行控制、分析与结果 | 提交CodeQA既有结果及按最终版本筛选的后续轨迹 |
| experiment_support/ | 跨实验API客户端、JSON记录、公共路径 | 提交，不放密钥 |
| _local/ | 六题交接实验、旧代码与旧运行归档、迁移记录、临时验证 | 全部本地保留并忽略，需另行备份 |

不再保留handoff_study、adapters和sym作为当前入口；不是给旧模块增加转发层，而是修改实际调用方。数据目录不反向依赖实验控制器。只有跨数据集、跨实验都成立的功能才放公共目录。

## 当前清晰结构

```text
context_optimization/
├── general_dag/
├── ordinary_loop/
├── datasets/
│   ├── codeqa/              # prepare、data、evaluation、environment、editor、tools
│   ├── swe_gym/             # environment、tools、selection、dag_loop准备
│   ├── musique/
│   ├── oolong/
│   └── browsecomp/
├── experiments/
│   ├── codeqa/              # general_dag/、common_loop/及rlm/（各50题）
│   └── swe_gym/             # runner、protocol、prompts和离线验证
├── experiment_support/     # client、io、paths
└── _local/
    ├── summary_handoff/     # 六题v1/v2/v3，一项实验
    ├── archive/            # 两轮旧代码与旧结果归档
    └── maintenance/        # 移动清单、校验与恢复依据
```

## CodeQA实验结果

当前入口为 [experiments/codeqa/README.md](experiments/codeqa/README.md)。目录按方法组织：

- [general_dag/](experiments/codeqa/general_dag/README.md)：当前50题37/50（74%），用户指定替换4题正确重跑后的选择汇总，原汇总33/50；原30题19/30的完整设置与记录保存在其historical30/。

- [common_loop/](experiments/codeqa/common_loop/README.md)：50题，明确选项准确率30/50（60%）。
- [rlm/](experiments/codeqa/rlm/README.md)：50题，明确选项准确率37/50（74%）；纯数字精确匹配35/50（70%）。

每个方法目录保存设置、样本清单、统一评分、逐题原始请求/响应与执行记录、源码快照、文件哈希及校验。输入集中在 [datasets/codeqa/final50/](datasets/codeqa/final50/README.md)，模型可见public与评分材料分离。实验结果按有效逻辑轨迹统计，不把逻辑tokens当作新增费用。

General DAG当前50题及稳定性分析位于 [general_dag/](experiments/codeqa/general_dag/README.md)，原30题记录和设置完整保留在其historical30/。当前37/50包含用户指定的成功重跑选择，不当作独立单轮准确率。历史原始字节保留；临时缓存不保留。当前实验目录不混放旧版本、批次脚本、诊断报告或中间处理文件。

## 数据集与实验的划分

CodeQA：prepare.py和sample*.py准备/选题；data.py校验正文；evaluation.py负责严格答案评分；environment.py、editor.py、tools.json提供只读输入与隔离环境。experiments/codeqa/按方法保存最终设置、源码与结果。

SWE-Gym：datasets/swe_gym/environment.py提供Docker环境和官方测试评分，tools.py清洗工具定义，dag_loop/prepare.py负责筛选与环境资格检查；experiments/swe_gym/runner.py运行两种方法。旧中途交接专用脚本已停用归档，不因名字中含prepare或score就继续维护。

所有已处理数据保留。CodeQA当前对照为50题，以datasets/codeqa/final50/manifest.json为准；原30题准备数据保留。public输入与evaluator_only、参考补丁和答案隔离，评测材料不得挂载给模型。忽略规则按目录限定，不用全仓库*.json。

## 六题本地交接实验

入口为[_local/summary_handoff/](_local/summary_handoff/README.md)，仍以selection.json为取舍依据，14份选定结果及对应原始证据未改变：

- v1六题，Moto使用用户指定原样复跑195,751，原118,400只留归档。
- v2只列Mypy 684,120和Moto 251,348两个完整节点读取试验；其他题不填0。停止的Moto v2复跑317,013不进主比较。
- v3六题1,255,255 token，保留Mypy失败；Moto早停后继续执行的片段合并，缓存回放不重复计入。
- v1/v3回读均为0。14.6%差异是指定基线下的描述结果，不是重复平均或检索因果收益。该v3是预先冻结的交接摘要，不是当前General DAG在线自动摘要。

## 旧代码归档

[_local/archive/20261206/](_local/archive/20261206/README.md)保留第一轮旧运行。[_local/archive/20261206_responsibilities/](_local/archive/20261206_responsibilities/README.md)保留原handoff_study完整源码、停止维护的旧测试、旧索引及重构前CodeQA控制器。均未永久删除。

冻结日志中的旧路径、code_reference和哈希保留原含义，不批量改写。code_reference指向维护源码，不足以证明历史等价。回放旧程序需在隔离副本恢复旧布局，不能把归档脚本当当前入口运行。

## LLMCompiler原版与50题（2026-12-21）

`llmcompiler/upstream/`逐字保存官方固定提交的57文件，许可证、论文和哈希来源单独记录。`experiments/codeqa/llmcompiler/`保存维护中的数据集适配与每题最后一次选定轨迹（50个case，各一个records.zip），25/50。原始请求/响应/源码快照字节保留，22预算失败和39限流未答不择优回填；其他轮次只留本地_local。维护入口仅解耦导入和路径，原作者核心不改动。

## 以后怎么保存

1. 当前算法源码只维护一份，Git区分日常改良；长期并存的对照按机制命名，不堆runtime_vN_final.py。
2. 一项实验定义问题和条件；每次运行使用新的experiments/<dataset>/runs/<study>-<method>-<date>-<repeat>/。保留实际源码、配置、提示词、样本ID/哈希、usage、错误和评分。
3. 同次断线恢复不算独立重跑；替换结果要记录明确理由或用户决定。失败与预算耗尽不因结果不好移除。
4. 行为验证放相应test文件；链路冒烟保留脚本，输出标记smoke；临时探索放_local/scratch/。
5. 新数据集代码先放datasets/<dataset>/，新实验控制先放experiments/<dataset>/；确有共用需求再提取公共代码。
6. 旧探索先归档，另行明确要求后才永久删除。本地忽略内容需要备份。

仓库根目录执行 `D:/a/python.exe -m pytest -q` 运行当前测试；根pyproject.toml已限定测试入口，排除本地归档、结果快照、运行输出和数据正文，避免历史测试被误收集。

当前Codex沙箱默认临时目录含 `#`，会触发既有BrowseComp SQLite只读URI测试的路径解析问题。此次完整验证仅在测试进程中将 `tempfile.tempdir` 指向 `_local/maintenance/responsibilities_20261206/test_tmp/`，73项全部通过；没有修改该基准代码或跳过测试。

## Git与本次撤销

旧提交cd98b64已推送，因此以revert提交撤销，保留公开历史；随后创建新的CodeQA对比实验提交，不强制改写远程分支。本轮没有推送新提交。

.gitattributes保留精确字节，避免Windows换行转换使源码/数据哈希失效。Git提交代码、既有CodeQA结果和已筛选的后续轨迹，排除本地六题、被替代的试跑、归档、大型数据和其他对话的未提交飞书报告文件。

## 后续轨迹的最终版本筛选

2026-12-14按用户要求从忽略区选入40条轨迹，覆盖36道不同任务。统一入口为 [实验总览](experiments/README.md)，逐题来源、保留理由和排除范围见 [选择清单](experiments/trajectory_selection.json)。既有CodeQA三组50题保持原样；后续CodeQA两题使用独立followup目录。

按数据集、方法保存最终实际运行。混合来源的每题配置、提示词和来源独立记录，源码以内容归并为冻结快照。原始结果、请求响应、工具观察和轨迹逐字节保留；已有独立复核与原始评分分开。结构/prompt变更前的版本、纯接口诊断、未执行配置和图表不进入结果入口，也不从本地删除。

此次核对未发现需要再合入主实现的DAG函数/类改动；旧示例、预算试验和任务专用适配只作为运行证据保存。取最后版本不取最好成绩，不汇总不同预算与任务的总准确率。BrowseComp解密内容留在本地；冻结摘要六题仍按原selection.json独立保留。

本轮清单和校验位于 `_local/maintenance/responsibilities_20261206/`。移动后修改的当前源码与原始证据区别记录；历史归档和正式结果按哈希验证。恢复前先核对清单，再移回空目标，不能覆盖后来产生的文件。

## General DAG mend 独立版本（2026-12-17）

`general_dag_mend/` 保存证据条目索引、`mend` 修订和证据链查询版，独立于原 `general_dag/`。本次从本地当前默认版本整理，仅调整包导入；提示词和算法不变，尚未实现信息掩蔽。CodeQA 配置和选定结果按职责放在 `experiments/codeqa/general_dag_mend/`；原50题汇总不被替换。冻结运行保留实际源码快照和原始字节，维护源码的来源与导入调整见 `general_dag_mend/promotion.json`。

2026-12-17将该版本18道不同CodeQA题纳入 `experiments/codeqa/general_dag_mend/`，与历史50题及2026-12-14的40条后续轨迹分开。总选择清单现58条、54道不同任务；18题仅计每题一次，39号原失败记录作为恢复支持不额外计数。原始文件逐字节复制，源码归并为两个实际快照（仅恢复辅助路径不同）；本次没有调用模型。

## 2026-12-19 当前版本替换

`general_dag_mend/`已替换为最终提问交接版：没有子目标声明与逐轮检查；问题交接、并行拆分、精简证据观察、普通节点mend、只读finalizer及每节点RLM REPL。算法和提示词与39/50实验字节一致。运行适配与结果在`experiments/codeqa/question_dag/`，保留全部50题、39首次接口失败与授权重试、08/10复用来源。旧general_dag和旧18题mend实验属于历史对照。

本次用户明确要求永久清理本对话中除最终实验外的中间尝试；只在`_local/question_handoff`中按清单清理，辩论目录及其公共代码和来源证据依赖不动。最终实验原件在迁入实验目录并校验无损压缩哈希后清理；冻结原始内容中的旧路径不改写。其他对话的内容和原有未提交RLM修改不在本次提交范围。

## 2026-12-21 Ordinary loop替换与结果迁入

ordinary_loop当前为single loop + REPL完整单段上下文实现；CodeQA当前50题27/50（54%），结果和可执行适配在experiments/codeqa/ordinary_loop/。三批共454次模型调用，4,111,337 tokens。原common_loop 30/50不改写，旧ordinary_loop源码归档至_local/archive/ordinary_loop_before_repl_20261221/。

本地选定三批与results50_current已经实际移动；原始文件4528份保持字节和历史路径不变，记录见original_files.json。维护源码只调整导入、路径、运行脚本拆分及移除未执行DAG分支；50题完整离线回放核对请求、工具调用及答案一致。迁移没有模型调用。

## 2026-12-23 WebShop连续30题

`experiments/webshop/`统一保存同组30题五方法比较与ReAct Voting@5，共270条物理轨迹；按题号而非来源批次组织，每题一个`records.zip`保留全部实际提示词、响应、轨迹、配置和源码。`selection.json`保留实际来源，不追写旧输入；修正后RLM整题单次completion的30条记录替代旧RLM适配成绩。数据选取和大型本地数据引用在`datasets/webshop/`。`verify.py`离线核验完整原始文件哈希、模型调用、得分和轨迹投票，已有CodeQA成绩不变，旧轮次仍保留在`_local/`。

2026-12-23运行入口迁移：WebShop维护代码在experiments/webshop/adapted及dag_adapted，原环境在datasets/webshop/environment.py；统一输出到experiments/webshop/runs。CodeQA RLM维护入口在experiments/codeqa/rlm/adapter/run.py，复用原脚本、冻结task/system及原生64次调用保护；旧源码和原始成绩不变。

## 2026-12-23 外层General DAG直接替换

按用户明确要求，`general_dag/`直接采用`experiments/webshop/dag_adapted/core/`的8个原文件，逐字一致，无mend、set_subgoal、check_subgoal。原目录完整归档且逐文件核验，路径见`general_dag/promotion.json`；保留原legacy_runtime供旧调用使用。`general_dag_mend`和两个实验的执行源码、提示词及成绩不改。根README集中说明当前流程、CodeQA/WebShop两组结果和准确目录，CodeQA旧成绩不冒称本次外层版本复测。

2026-12-23运行入口复核：在不含_local旧代码和.dependencies缓存的副本及全新Python环境验证。CodeQA Ordinary loop与Voting各使用其原实验逐字保留的loop和提示词，避免外层提示词后续更新影响复现；Voting仍校验原源码，验证时只逆转已记录的导入/路径迁移。测试移除本机绝对路径，旧DAG测试入口归档；SWE-Gym独立指向自身原有固定源码，避免外层WebShop核心替换改变旧实验。原始轨迹与成绩不改。
