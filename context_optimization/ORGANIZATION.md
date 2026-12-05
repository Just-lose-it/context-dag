# 目录维护手册

更新：2026-12-06。按职责存放代码；文件位置与是否提交Git分别判断。

## 五个入口

| 目录 | 职责 | Git边界 |
| --- | --- | --- |
| general_dag/、ordinary_loop/ | 当前算法与对照实现、测试、架构说明 | 提交 |
| datasets/<dataset>/ | 数据获取与准备、样本定义、输入校验、环境工具、独立评分 | 提交源码和必要元数据；忽略大型题目正文、评测输入和环境生成物 |
| experiments/<dataset>/ | 实验问题、比较条件、预算、提示词、执行控制、分析与结果 | 提交当前代码；目前只收录CodeQA正式结果 |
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
│   ├── codeqa/              # experiment、checkpoint、prompts、results、report
│   └── swe_gym/             # runner、protocol、prompts和离线验证
├── experiment_support/     # client、io、paths
└── _local/
    ├── summary_handoff/     # 六题v1/v2/v3，一项实验
    ├── archive/            # 两轮旧代码与旧结果归档
    └── maintenance/        # 移动清单、校验与恢复依据
```

## CodeQA正式结果

[results/index.html](experiments/codeqa/results/index.html) 是唯一正式集合：30题、60次运行。完整逐题记录、轨迹、评分、提示词、配置、源码快照和分析保持原字节。

第20和22题诊断重跑不替换正式结果；第22题原始32轮上限失败保留。前4题是探索样本，第1题早于提示示例修订；选项正确率和严格JSON合规单独报告。不能按重跑中较好的结果自动替换。

最新认可报告为 `experiments/codeqa/report/codeqa_report_pdf_style.docx`。历史版本和排版输出本地归档，报告源文件保留。正式results不可作为新运行输出目录，分析脚本可能写入结果包，不能为了检查布局直接重新生成冻结报告。

当前控制器的导入、模块位置和源码快照清单已调整；不代表历史实验重新运行。历史实际代码仍以results/source_snapshot/和原始锁为准，其中旧路径不改写。prompt.lock的提示文本和General DAG源码校验继续生效。

## 数据集与实验的划分

CodeQA：prepare.py和sample*.py准备/选题；data.py校验正文；evaluation.py负责严格答案评分；environment.py、editor.py、tools.json提供只读输入与隔离环境。experiments/codeqa/只组织DAG/loop、预算、提示词、恢复和结果分析。

SWE-Gym：datasets/swe_gym/environment.py提供Docker环境和官方测试评分，tools.py清洗工具定义，dag_loop/prepare.py负责筛选与环境资格检查；experiments/swe_gym/runner.py运行两种方法。旧中途交接专用脚本已停用归档，不因名字中含prepare或score就继续维护。

所有已处理数据保留。CodeQA当前30题，以manifest为准。public输入与evaluator_only、参考补丁和答案隔离，评测材料不得挂载给模型。忽略规则按目录限定，不用全仓库*.json。

## 六题本地交接实验

入口为[_local/summary_handoff/](_local/summary_handoff/README.md)，仍以selection.json为取舍依据，14份选定结果及对应原始证据未改变：

- v1六题，Moto使用用户指定原样复跑195,751，原118,400只留归档。
- v2只列Mypy 684,120和Moto 251,348两个完整节点读取试验；其他题不填0。停止的Moto v2复跑317,013不进主比较。
- v3六题1,255,255 token，保留Mypy失败；Moto早停后继续执行的片段合并，缓存回放不重复计入。
- v1/v3回读均为0。14.6%差异是指定基线下的描述结果，不是重复平均或检索因果收益。该v3是预先冻结的交接摘要，不是当前General DAG在线自动摘要。

## 旧代码归档

[_local/archive/20261206/](_local/archive/20261206/README.md)保留第一轮旧运行。[_local/archive/20261206_responsibilities/](_local/archive/20261206_responsibilities/README.md)保留原handoff_study完整源码、停止维护的旧测试、旧索引及重构前CodeQA控制器。均未永久删除。

冻结日志中的旧路径、code_reference和哈希保留原含义，不批量改写。code_reference指向维护源码，不足以证明历史等价。回放旧程序需在隔离副本恢复旧布局，不能把归档脚本当当前入口运行。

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

.gitattributes保留精确字节，避免Windows换行转换使源码/数据哈希失效。Git提交代码和唯一正式CodeQA结果，排除本地六题、归档、大型数据和其他对话的未提交飞书报告文件。

本轮清单和校验位于 `_local/maintenance/responsibilities_20261206/`。移动后修改的当前源码与原始证据区别记录；历史归档和正式结果按哈希验证。恢复前先核对清单，再移回空目标，不能覆盖后来产生的文件。
