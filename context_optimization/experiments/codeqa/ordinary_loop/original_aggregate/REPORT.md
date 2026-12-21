# 当前确认版本 Single loop：CodeQA 50题

准确率 **27/50（54%）**，数字答案格式50/50；执行失败0题。

按照冻结清单顺序分三批执行：01–05、06–15、16–50，各题一次，三批run.py、single_prompt.txt和配置哈希一致。不合并其他prompt版本的结果。

DeepSeek-V4.1-Flash；temperature=0；thinking disabled；max_tokens=3072；100次模型/100次环境调用上限；统一content/actions JSON Schema与最终数字格式纠正。未设置top_p。

| 批次 | 正确/题数 | 模型调用 | REPL调用 | 总tokens |
|---|---|---|---|---|
| review-five-20261221T111711720184Z | 1/5 | 46 | 37 | 297,613 |
| review-ten-20261221T112258416816Z | 5/10 | 77 | 60 | 909,950 |
| review-last35-20261221T113306621099Z | 21/35 | 331 | 267 | 2,903,774 |

合计模型调用454次、REPL调用364次、最终格式纠正39次；reported tokens 4,111,337，其中输入4,064,957、输出46,380。逐题运行时间合计835.2秒。

第16–50题启动器在每题前核对代码/提示词/配置、已加载依赖与输入哈希，并在执行异常或模型标识/参数漂移时停止；本轮未触发停止。启动脚本曾在离线预检阶段缺少Path导入，修正后通过检查才发出首个模型请求，实验实现没有变化。

完整50题覆盖、全部请求参数、无gold挂载、题目和源码哈希、原始记录哈希、模型标识、预算、依赖未漂移的核验通过。没有网络自动重试或按成绩择优替换。第41题出现一次既有结构响应恢复，计入原100次预算，不属于额外运行。

本数据集前5题曾反复用于调试；该结果按当前冻结版本单列，不替换历史60%或上一版本46%的成绩。

| 题号 | 输出 | 标准答案 | 结果 | 模型/REPL调用 | 原始记录 |
|---|---|---|---|---|---|
| 01 | B | D | 错 | 18/16 | [记录](../runs/review-five-20261221T111711720184Z/01_66f57379821e116aacb33b7a/result.json) |
| 02 | C | D | 错 | 3/1 | [记录](../runs/review-five-20261221T111711720184Z/02_66fa788abb02136c067c6d75/result.json) |
| 03 | D | A | 错 | 17/16 | [记录](../runs/review-five-20261221T111711720184Z/03_66faa0f5bb02136c067c722c/result.json) |
| 04 | B | D | 错 | 5/3 | [记录](../runs/review-five-20261221T111711720184Z/04_66fa69a4bb02136c067c6b75/result.json) |
| 05 | C | C | 对 | 3/1 | [记录](../runs/review-five-20261221T111711720184Z/05_66ed3e90821e116aacb1f82f/result.json) |
| 06 | D | C | 错 | 8/6 | [记录](../runs/review-ten-20261221T112258416816Z/06_66ecf139821e116aacb1e0e1/result.json) |
| 07 | C | C | 对 | 11/9 | [记录](../runs/review-ten-20261221T112258416816Z/07_66f2e874821e116aacb2c0af/result.json) |
| 08 | C | C | 对 | 6/4 | [记录](../runs/review-ten-20261221T112258416816Z/08_66f530ce821e116aacb32f09/result.json) |
| 09 | A | B | 错 | 4/3 | [记录](../runs/review-ten-20261221T112258416816Z/09_67066b87bb02136c067cfaa3/result.json) |
| 10 | B | B | 对 | 6/4 | [记录](../runs/review-ten-20261221T112258416816Z/10_66fa50acbb02136c067c6827/result.json) |
| 11 | D | B | 错 | 2/1 | [记录](../runs/review-ten-20261221T112258416816Z/11_66fa7c81bb02136c067c6e09/result.json) |
| 12 | A | C | 错 | 6/4 | [记录](../runs/review-ten-20261221T112258416816Z/12_66fa700bbb02136c067c6c06/result.json) |
| 13 | D | A | 错 | 19/18 | [记录](../runs/review-ten-20261221T112258416816Z/13_66f2cb0f821e116aacb2ba6d/result.json) |
| 14 | C | C | 对 | 10/8 | [记录](../runs/review-ten-20261221T112258416816Z/14_66f51ab2821e116aacb325fb/result.json) |
| 15 | A | A | 对 | 5/3 | [记录](../runs/review-ten-20261221T112258416816Z/15_66fa2734bb02136c067c627a/result.json) |
| 16 | A | C | 错 | 13/11 | [记录](../runs/review-last35-20261221T113306621099Z/16_66fb75adbb02136c067c7d73/result.json) |
| 17 | A | A | 对 | 6/4 | [记录](../runs/review-last35-20261221T113306621099Z/17_66ece545821e116aacb1dd77/result.json) |
| 18 | C | C | 对 | 3/1 | [记录](../runs/review-last35-20261221T113306621099Z/18_66fb77e7bb02136c067c7db1/result.json) |
| 19 | D | D | 对 | 7/5 | [记录](../runs/review-last35-20261221T113306621099Z/19_6708a096bb02136c067d1789/result.json) |
| 20 | C | C | 对 | 6/4 | [记录](../runs/review-last35-20261221T113306621099Z/20_6707f349bb02136c067d13b9/result.json) |
| 21 | A | A | 对 | 14/12 | [记录](../runs/review-last35-20261221T113306621099Z/21_66f908e3bb02136c067c4992/result.json) |
| 22 | C | B | 错 | 52/50 | [记录](../runs/review-last35-20261221T113306621099Z/22_66f3e318821e116aacb2f9d1/result.json) |
| 23 | A | A | 对 | 3/2 | [记录](../runs/review-last35-20261221T113306621099Z/23_66f1dac1821e116aacb27df1/result.json) |
| 24 | A | D | 错 | 20/19 | [记录](../runs/review-last35-20261221T113306621099Z/24_66ebdd1c5a08c7b9b35e113b/result.json) |
| 25 | B | C | 错 | 7/5 | [记录](../runs/review-last35-20261221T113306621099Z/25_66f3c219821e116aacb2eb4e/result.json) |
| 26 | A | B | 错 | 4/3 | [记录](../runs/review-last35-20261221T113306621099Z/26_66fa1b54bb02136c067c5df7/result.json) |
| 27 | A | A | 对 | 5/3 | [记录](../runs/review-last35-20261221T113306621099Z/27_66fa1e4cbb02136c067c5edf/result.json) |
| 28 | B | B | 对 | 6/4 | [记录](../runs/review-last35-20261221T113306621099Z/28_66fa208bbb02136c067c5fc1/result.json) |
| 29 | C | C | 对 | 4/2 | [记录](../runs/review-last35-20261221T113306621099Z/29_66fa36c9bb02136c067c6517/result.json) |
| 30 | A | A | 对 | 4/2 | [记录](../runs/review-last35-20261221T113306621099Z/30_66f3df1e821e116aacb2f7be/result.json) |
| 31 | C | A | 错 | 4/2 | [记录](../runs/review-last35-20261221T113306621099Z/31_66ebd3ba5a08c7b9b35e0446/result.json) |
| 32 | D | D | 对 | 12/11 | [记录](../runs/review-last35-20261221T113306621099Z/32_66ec3644821e116aacb1c312/result.json) |
| 33 | C | C | 对 | 6/4 | [记录](../runs/review-last35-20261221T113306621099Z/33_66ec56dd821e116aacb1cd0e/result.json) |
| 34 | D | D | 对 | 15/13 | [记录](../runs/review-last35-20261221T113306621099Z/34_66ed5be2821e116aacb1fb57/result.json) |
| 35 | D | B | 错 | 4/3 | [记录](../runs/review-last35-20261221T113306621099Z/35_66f39ac5821e116aacb2da81/result.json) |
| 36 | A | C | 错 | 10/8 | [记录](../runs/review-last35-20261221T113306621099Z/36_66f3ad93821e116aacb2e29f/result.json) |
| 37 | B | D | 错 | 8/6 | [记录](../runs/review-last35-20261221T113306621099Z/37_66f3cb88821e116aacb2eeb9/result.json) |
| 38 | B | B | 对 | 5/3 | [记录](../runs/review-last35-20261221T113306621099Z/38_66f3fd3a821e116aacb30533/result.json) |
| 39 | B | A | 错 | 29/27 | [记录](../runs/review-last35-20261221T113306621099Z/39_66f40c5e821e116aacb30ad2/result.json) |
| 40 | D | D | 对 | 14/13 | [记录](../runs/review-last35-20261221T113306621099Z/40_66fa3843bb02136c067c655d/result.json) |
| 41 | B | A | 错 | 6/3 | [记录](../runs/review-last35-20261221T113306621099Z/41_66fa542bbb02136c067c686d/result.json) |
| 42 | B | B | 对 | 5/3 | [记录](../runs/review-last35-20261221T113306621099Z/42_66fa5fbcbb02136c067c6959/result.json) |
| 43 | A | B | 错 | 5/3 | [记录](../runs/review-last35-20261221T113306621099Z/43_66fa6702bb02136c067c6abb/result.json) |
| 44 | C | B | 错 | 5/3 | [记录](../runs/review-last35-20261221T113306621099Z/44_66fa7269bb02136c067c6c73/result.json) |
| 45 | D | D | 对 | 5/3 | [记录](../runs/review-last35-20261221T113306621099Z/45_66fcf36fbb02136c067c919e/result.json) |
| 46 | B | B | 对 | 22/21 | [记录](../runs/review-last35-20261221T113306621099Z/46_66fcf80dbb02136c067c928e/result.json) |
| 47 | D | D | 对 | 6/4 | [记录](../runs/review-last35-20261221T113306621099Z/47_66fcfb5fbb02136c067c93ae/result.json) |
| 48 | A | D | 错 | 7/5 | [记录](../runs/review-last35-20261221T113306621099Z/48_6700eb6ebb02136c067cb152/result.json) |
| 49 | C | C | 对 | 3/1 | [记录](../runs/review-last35-20261221T113306621099Z/49_6708ae87bb02136c067d1847/result.json) |
| 50 | C | C | 对 | 6/4 | [记录](../runs/review-last35-20261221T113306621099Z/50_670cb73fbb02136c067d2502/result.json) |
