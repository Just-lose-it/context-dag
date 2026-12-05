# Context optimization

当前维护General DAG与普通loop，保留一套CodeQA正式对比结果。

| 内容 | 入口 |
| --- | --- |
| 整理规则和后续实验流程 | [目录维护手册](ORGANIZATION.md) |
| 当前General DAG及记忆机制 | [general_dag/](general_dag/README.md) |
| 普通单上下文循环 | [ordinary_loop/](ordinary_loop/README.md) |
| CodeQA正式实验：30题60次运行 | [统一总表](experiments/codeqa/results/index.html) |
| CodeQA最终Word报告 | [最终报告](experiments/codeqa/report/codeqa_report_pdf_style.docx) |
| 处理好的数据集 | [datasets/](datasets/README.md) |
| 已准备的SWE-Gym从头做题对比 | [experiments/swe_gym/](experiments/swe_gym/README.md) |
| 跨实验共用的API客户端与记录工具 | [experiment_support/](experiment_support/README.md) |
| 六题摘要交接对照（本地） | [_local/summary_handoff/](_local/summary_handoff/README.md) |
| 其他旧实验归档（本地） | [_local/archive/20261206/](_local/archive/20261206/README.md) |

职责边界：`datasets/`放数据准备、输入校验、环境与评分；`experiments/`放方法控制、预算、提示词和结果；`experiment_support/`放共用客户端与记录工具。停用的交接实验代码整体移入本地归档，不再作为当前代码入口。

唯一收录的正式实验结果是CodeQA。大型数据、本地六题实验与旧运行按忽略规则保留，未永久删除。Git撤销和重新提交的说明见维护手册。
