# 数据集与独立环境/评分

这里放数据准备、样本选择、输入校验、环境和评分；不放DAG/loop控制器。处理好的实际数据全部保留，按.gitignore留本地。

| 数据集 | 可维护代码与元数据 | 本地数据 |
| --- | --- | --- |
| CodeQA | prepare.py、sample*.py、sampling/、manifest.json、data.py、evaluation.py、environment.py、editor.py、tools.json | cases/原始context与隔离评测材料、request_previews* |
| SWE-Gym | environment.py、tools.py、selection/准备脚本、dag_loop/prepare.py与筛选清单 | selection/cases/、prepared/、environment_readiness/、dag_loop环境与任务材料 |
| MuSiQue | 当前无独立维护的新适配代码 | musique/data/ |
| OOLONG | 当前无独立维护的新适配代码 | oolong/samples/ |
| BrowseComp | 当前无独立维护的新适配代码 | browsecomp/samples/ |

CodeQA当前30题，以manifest.json为准；SWE-Gym可用题以对应release.lock为准。public输入与evaluator_only、答案、参考补丁保持隔离，不把评测资料交给模型。旧数据未移动，历史准备脚本本地归档保留。

CodeQA实验见[experiments/codeqa/](../experiments/codeqa/README.md)，维护规则见[手册](../ORGANIZATION.md)。
