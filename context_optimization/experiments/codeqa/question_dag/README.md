# 提问交接DAG：CodeQA 50题

当前正式实现：[general_dag_mend](../../../general_dag_mend/README.md)。本实验保存2026-12-19最终版的完整50题，DAG **39/50（78%）**，既有RLM **37/50（74%）**。前20题17/20，后30题22/30。

## 设置与取舍

DeepSeek-V4.1-Flash，原Paratera接口，thinking disabled，temperature=0，单次输出上限3072 tokens。三题并行，每题最多四个节点并行，12个节点、100次模型调用上限。配置见[codeqa_config.json](codeqa_config.json)。模型原题与既有RLM逐字一致，评分材料不传给模型。RLM沿用既有记录，没有重跑；不同架构与预算不构成单因素实验。

08、10按用户要求复用刚完成的同版本结果，其余48题新跑；39首次因SSL连接中断失败，用户授权额外重试一次，本表固定使用该次重试，不按成功择优。原失败在[infrastructure_failures/39_first](infrastructure_failures/39_first/result.json)。22耗尽100次预算，没有有效答案，保留并计入50题。合计49题有有效答案，10题答错。

DAG对、RLM错：04、06、11、14、34、35。RLM对、DAG错：25、37、43、48。

问题、答案归档及finalizer可见性检查通过49/50；22未完成。这不保证答案语义正确。重复查询防御触发38次，摘要兜底0次。源码、题目、模型与关闭思考的51条运行核验全部通过。

## 原始证据与用量

[results.json](results.json)为50题逐题对照；[summary.json](summary.json)区分选定逻辑轨迹和新增实际调用；[selection.json](selection.json)记录来源；[verification.json](verification.json)保留核验；[batch_metadata](batch_metadata)保存四个来源批次的协议与索引。

每题`cases/<id>/records.zip`无损保存完整原目录：原始模型请求响应、工具结果、REPL完整输出、执行轨迹、实际提示词及源码快照。压缩包内的字节未改写，包括冻结的原路径。目录外的result/config/prompts/task/交接与重复读取报告是原文件副本。迁移不是新的模型运行。

[original_files.json](original_files.json)保存压缩包内6211个原文件的SHA-256；[artifact_hashes.json](artifact_hashes.json)覆盖发布文件。51份原始运行包括50题选定记录和39首次失败，不含本对话已被替代的中间尝试。

选定50条逻辑轨迹共2120次调用、33,173,150个已报告tokens；本次新增49次题目执行（48题加39接口重试），共2039次有记录模型调用、31,849,567个已报告tokens。未返回的失败请求无法确认服务端用量。这些数字不直接等同于新增费用。

## 离线验证与新运行

```powershell
python -m context_optimization.experiments.codeqa.question_dag.verify
python -m pytest -q context_optimization/general_dag_mend context_optimization/experiments/codeqa/question_dag/test_repl_migration.py --import-mode=importlib
```

新运行通过环境变量`PARATERA_API_KEY`或隐藏输入提供凭证，不写入源码。默认输出到忽略的`runs/`，不覆盖本实验。

```powershell
python -m context_optimization.experiments.codeqa.question_dag.run_case --case 08_66f530ce821e116aacb32f09
python -m context_optimization.experiments.codeqa.question_dag.run_batch --selection run_selection.json --label fresh50
```

维护入口的导入和路径已调整，算法和提示词未改；历史执行以每题压缩包内冻结源码为准。旧18题mend复测保留在[历史入口](../general_dag_mend/README.md)。

## 逐题结果

| 题号 | DAG/参考 | DAG | 既有RLM | 原始记录 |
|---|---|---|---|---|
| 01 | B/D | 错 | B（错） | [结果](cases/01_66f57379821e116aacb33b7a/result.json) · [完整记录](cases/01_66f57379821e116aacb33b7a/records.zip) |
| 02 | C/D | 错 | C（错） | [结果](cases/02_66fa788abb02136c067c6d75/result.json) · [完整记录](cases/02_66fa788abb02136c067c6d75/records.zip) |
| 03 | A/A | 对 | A（对） | [结果](cases/03_66faa0f5bb02136c067c722c/result.json) · [完整记录](cases/03_66faa0f5bb02136c067c722c/records.zip) |
| 04 | D/D | 对 | B（错） | [结果](cases/04_66fa69a4bb02136c067c6b75/result.json) · [完整记录](cases/04_66fa69a4bb02136c067c6b75/records.zip) |
| 05 | C/C | 对 | C（对） | [结果](cases/05_66ed3e90821e116aacb1f82f/result.json) · [完整记录](cases/05_66ed3e90821e116aacb1f82f/records.zip) |
| 06 | C/C | 对 | D（错） | [结果](cases/06_66ecf139821e116aacb1e0e1/result.json) · [完整记录](cases/06_66ecf139821e116aacb1e0e1/records.zip) |
| 07 | C/C | 对 | C（对） | [结果](cases/07_66f2e874821e116aacb2c0af/result.json) · [完整记录](cases/07_66f2e874821e116aacb2c0af/records.zip) |
| 08 | C/C | 对 | C（对） | [结果](cases/08_66f530ce821e116aacb32f09/result.json) · [完整记录](cases/08_66f530ce821e116aacb32f09/records.zip) |
| 09 | B/B | 对 | B（对） | [结果](cases/09_67066b87bb02136c067cfaa3/result.json) · [完整记录](cases/09_67066b87bb02136c067cfaa3/records.zip) |
| 10 | B/B | 对 | B（对） | [结果](cases/10_66fa50acbb02136c067c6827/result.json) · [完整记录](cases/10_66fa50acbb02136c067c6827/records.zip) |
| 11 | B/B | 对 | D（错） | [结果](cases/11_66fa7c81bb02136c067c6e09/result.json) · [完整记录](cases/11_66fa7c81bb02136c067c6e09/records.zip) |
| 12 | A/C | 错 | A（错） | [结果](cases/12_66fa700bbb02136c067c6c06/result.json) · [完整记录](cases/12_66fa700bbb02136c067c6c06/records.zip) |
| 13 | A/A | 对 | A（对） | [结果](cases/13_66f2cb0f821e116aacb2ba6d/result.json) · [完整记录](cases/13_66f2cb0f821e116aacb2ba6d/records.zip) |
| 14 | C/C | 对 | A（错） | [结果](cases/14_66f51ab2821e116aacb325fb/result.json) · [完整记录](cases/14_66f51ab2821e116aacb325fb/records.zip) |
| 15 | A/A | 对 | A（对） | [结果](cases/15_66fa2734bb02136c067c627a/result.json) · [完整记录](cases/15_66fa2734bb02136c067c627a/records.zip) |
| 16 | C/C | 对 | C（对） | [结果](cases/16_66fb75adbb02136c067c7d73/result.json) · [完整记录](cases/16_66fb75adbb02136c067c7d73/records.zip) |
| 17 | A/A | 对 | A（对） | [结果](cases/17_66ece545821e116aacb1dd77/result.json) · [完整记录](cases/17_66ece545821e116aacb1dd77/records.zip) |
| 18 | C/C | 对 | C（对） | [结果](cases/18_66fb77e7bb02136c067c7db1/result.json) · [完整记录](cases/18_66fb77e7bb02136c067c7db1/records.zip) |
| 19 | D/D | 对 | D（对） | [结果](cases/19_6708a096bb02136c067d1789/result.json) · [完整记录](cases/19_6708a096bb02136c067d1789/records.zip) |
| 20 | C/C | 对 | C（对） | [结果](cases/20_6707f349bb02136c067d13b9/result.json) · [完整记录](cases/20_6707f349bb02136c067d13b9/records.zip) |
| 21 | A/A | 对 | A（对） | [结果](cases/21_66f908e3bb02136c067c4992/result.json) · [完整记录](cases/21_66f908e3bb02136c067c4992/records.zip) |
| 22 | None/B | 无有效答案 | None（错） | [结果](cases/22_66f3e318821e116aacb2f9d1/result.json) · [完整记录](cases/22_66f3e318821e116aacb2f9d1/records.zip) |
| 23 | A/A | 对 | A（对） | [结果](cases/23_66f1dac1821e116aacb27df1/result.json) · [完整记录](cases/23_66f1dac1821e116aacb27df1/records.zip) |
| 24 | A/D | 错 | C（错） | [结果](cases/24_66ebdd1c5a08c7b9b35e113b/result.json) · [完整记录](cases/24_66ebdd1c5a08c7b9b35e113b/records.zip) |
| 25 | B/C | 错 | C（对） | [结果](cases/25_66f3c219821e116aacb2eb4e/result.json) · [完整记录](cases/25_66f3c219821e116aacb2eb4e/records.zip) |
| 26 | B/B | 对 | B（对） | [结果](cases/26_66fa1b54bb02136c067c5df7/result.json) · [完整记录](cases/26_66fa1b54bb02136c067c5df7/records.zip) |
| 27 | A/A | 对 | A（对） | [结果](cases/27_66fa1e4cbb02136c067c5edf/result.json) · [完整记录](cases/27_66fa1e4cbb02136c067c5edf/records.zip) |
| 28 | B/B | 对 | B（对） | [结果](cases/28_66fa208bbb02136c067c5fc1/result.json) · [完整记录](cases/28_66fa208bbb02136c067c5fc1/records.zip) |
| 29 | C/C | 对 | C（对） | [结果](cases/29_66fa36c9bb02136c067c6517/result.json) · [完整记录](cases/29_66fa36c9bb02136c067c6517/records.zip) |
| 30 | A/A | 对 | A（对） | [结果](cases/30_66f3df1e821e116aacb2f7be/result.json) · [完整记录](cases/30_66f3df1e821e116aacb2f7be/records.zip) |
| 31 | C/A | 错 | C（错） | [结果](cases/31_66ebd3ba5a08c7b9b35e0446/result.json) · [完整记录](cases/31_66ebd3ba5a08c7b9b35e0446/records.zip) |
| 32 | D/D | 对 | D（对） | [结果](cases/32_66ec3644821e116aacb1c312/result.json) · [完整记录](cases/32_66ec3644821e116aacb1c312/records.zip) |
| 33 | C/C | 对 | C（对） | [结果](cases/33_66ec56dd821e116aacb1cd0e/result.json) · [完整记录](cases/33_66ec56dd821e116aacb1cd0e/records.zip) |
| 34 | D/D | 对 | C（错） | [结果](cases/34_66ed5be2821e116aacb1fb57/result.json) · [完整记录](cases/34_66ed5be2821e116aacb1fb57/records.zip) |
| 35 | B/B | 对 | D（错） | [结果](cases/35_66f39ac5821e116aacb2da81/result.json) · [完整记录](cases/35_66f39ac5821e116aacb2da81/records.zip) |
| 36 | C/C | 对 | C（对） | [结果](cases/36_66f3ad93821e116aacb2e29f/result.json) · [完整记录](cases/36_66f3ad93821e116aacb2e29f/records.zip) |
| 37 | B/D | 错 | D（对） | [结果](cases/37_66f3cb88821e116aacb2eeb9/result.json) · [完整记录](cases/37_66f3cb88821e116aacb2eeb9/records.zip) |
| 38 | B/B | 对 | B（对） | [结果](cases/38_66f3fd3a821e116aacb30533/result.json) · [完整记录](cases/38_66f3fd3a821e116aacb30533/records.zip) |
| 39 | D/A | 错 | B（错） | [结果](cases/39_66f40c5e821e116aacb30ad2/result.json) · [完整记录](cases/39_66f40c5e821e116aacb30ad2/records.zip) |
| 40 | D/D | 对 | D（对） | [结果](cases/40_66fa3843bb02136c067c655d/result.json) · [完整记录](cases/40_66fa3843bb02136c067c655d/records.zip) |
| 41 | A/A | 对 | A（对） | [结果](cases/41_66fa542bbb02136c067c686d/result.json) · [完整记录](cases/41_66fa542bbb02136c067c686d/records.zip) |
| 42 | B/B | 对 | B（对） | [结果](cases/42_66fa5fbcbb02136c067c6959/result.json) · [完整记录](cases/42_66fa5fbcbb02136c067c6959/records.zip) |
| 43 | A/B | 错 | B（对） | [结果](cases/43_66fa6702bb02136c067c6abb/result.json) · [完整记录](cases/43_66fa6702bb02136c067c6abb/records.zip) |
| 44 | B/B | 对 | B（对） | [结果](cases/44_66fa7269bb02136c067c6c73/result.json) · [完整记录](cases/44_66fa7269bb02136c067c6c73/records.zip) |
| 45 | D/D | 对 | D（对） | [结果](cases/45_66fcf36fbb02136c067c919e/result.json) · [完整记录](cases/45_66fcf36fbb02136c067c919e/records.zip) |
| 46 | B/B | 对 | B（对） | [结果](cases/46_66fcf80dbb02136c067c928e/result.json) · [完整记录](cases/46_66fcf80dbb02136c067c928e/records.zip) |
| 47 | D/D | 对 | D（对） | [结果](cases/47_66fcfb5fbb02136c067c93ae/result.json) · [完整记录](cases/47_66fcfb5fbb02136c067c93ae/records.zip) |
| 48 | A/D | 错 | D（对） | [结果](cases/48_6700eb6ebb02136c067cb152/result.json) · [完整记录](cases/48_6700eb6ebb02136c067cb152/records.zip) |
| 49 | C/C | 对 | C（对） | [结果](cases/49_6708ae87bb02136c067d1847/result.json) · [完整记录](cases/49_6708ae87bb02136c067d1847/records.zip) |
| 50 | C/C | 对 | C（对） | [结果](cases/50_670cb73fbb02136c067d2502/result.json) · [完整记录](cases/50_670cb73fbb02136c067d2502/records.zip) |
