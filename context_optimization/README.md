# Context optimization

当前维护General DAG与普通loop，保留一套CodeQA正式对比结果。

| 内容 | 入口 |
| --- | --- |
| 整理规则和后续实验流程 | [目录维护手册](ORGANIZATION.md) |
| 当前General DAG及记忆机制 | [general_dag/](general_dag/README.md) |
| 普通单上下文循环 | [ordinary_loop/](ordinary_loop/README.md) |
| CodeQA正式实验：30题60次运行 | [统一总表](dag_loop_comparison/codeqa/results/index.html) |
| CodeQA最终Word报告 | [最终报告](dag_loop_comparison/codeqa/report/codeqa_report_pdf_style.docx) |
| 处理好的数据集 | [datasets/](datasets/README.md) |
| 已准备的SWE-Gym从头做题对比 | [sym/](dag_loop_comparison/sym/README.md) |
| 公共适配和记录设施 | [handoff_study/](handoff_study/README.md) |
| 六题摘要交接对照（本地） | [_local/summary_handoff/](_local/summary_handoff/README.md) |
| 其他旧实验归档（本地） | [_local/archive/20261206/](_local/archive/20261206/README.md) |

目前唯一计划提交的实验结果是CodeQA正式包。源码、准备脚本和必要配置可共享；大型数据、本地六题实验和旧运行按忽略规则留在本机。此次整理没有提交Git，也没有永久删除文件。
