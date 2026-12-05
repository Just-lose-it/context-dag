# 处理好的可复用数据

全部现有处理成果留在本目录，未移动或删除。大型数据和评测输入按.gitignore留本地；准备脚本、样本定义、来源与校验清单可共享。

| 数据集 | 当前内容 |
| --- | --- |
| CodeQA | manifest.json当前注册30题；cases/保存原始context、问题和隔离评测材料；sampling/保存抽样记录 |
| SWE-Gym交接 | selection/原20题、截断和重放材料；prepared/和environment_readiness/保留准备与核验成果 |
| SWE-Gym从头对照 | swe_gym/dag_loop/保存筛选、原始基线、准备材料和独立评测控制 |
| MuSiQue | musique/data/ |
| OOLONG | oolong/samples/ |
| BrowseComp | browsecomp/samples/ |

实际可用题与内容以对应manifest或release.lock为准，不能只看旧README的历史数量。评测答案、参考补丁与evaluator_only材料不进入模型输入。旧实验结果不存入数据目录。

CodeQA正式结果在[统一结果包](../dag_loop_comparison/codeqa/results/index.html)，六题交接记录在[本地实验](../_local/summary_handoff/README.md)。维护规则见[手册](../ORGANIZATION.md)。
