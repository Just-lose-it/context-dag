# Voting@3 · CodeQA完整50题

最终 **31/50（62%）**。三批按冻结清单顺序覆盖01–03、04–13、14–50，各题仅3次独立执行，全部150条轨迹正常结束，没有运行失败、接口重试或清理错误。

复用27/50（54%）的ordinary_loop + REPL实现。DeepSeek-V4.1-Flash、关闭思考、temperature=1.0、top_p=0.9、单次输出上限3072；每条loop上限100次模型和100次环境调用；每题3个独立进程和容器并行，题目间顺序执行。不交换候选信息，只对最终选项计票。

总tokens **6,390,755**（输入6,299,869，输出90,886）；模型请求1007次、REPL调用746次；三批墙钟合计972.3秒。token为接口报告用量，不代表账单金额。

| 方法 | 同组50题正确率 |
|---|---|
| 当前提问交接DAG | 39/50（78%） |
| RLM | 37/50（74%） |
| 旧General DAG（定向重跑选择汇总） | 37/50（74%） |
| Voting@3 | 31/50（62%） |
| 同温度Single@1（每题固定sample_01） | 28/50（56%） |
| 当前Single loop（temperature=0） | 27/50（54%） |

累计有7道平票题，其中4道正确。平票按预先固定的sample编号选择并列最高票中最先出现的候选；未查看gold裁决。不将平票正确表述为多数一致。无效答案弃权、全无效计错，本次没有失败轨迹。

这是固定开发集描述性比较：不同方法的温度、预算、上下文及工具协议仍有差异；旧General DAG含用户指定成功重跑，不能仅凭该表归因机制或宣称显著优势。投票对比temperature=0基线还包含采样参数变化；固定sample_01提供同温度单次参照。

[逐题页面](index.html) · [机器可读结果](results.json) · [全量核验](verification.json)

## 批次

| 题号 | 正确 | tokens | 原始结果与核验 |
|---|---|---:|---|
| 01–03 | 1/3 | 493,415 | [结果](runs/voting3_20261221T120300612330Z/summary.json) / [核验](runs/voting3_20261221T120300612330Z/audit.json) |
| 04–13 | 7/10 | 866,857 | [结果](runs/voting3_20261221T121230661934Z/summary.json) / [核验](runs/voting3_20261221T121230661934Z/audit.json) |
| 14–50 | 23/37 | 5,030,483 | [结果](runs/voting3_20261221T121821619922Z/summary.json) / [核验](runs/voting3_20261221T121821619922Z/audit.json) |

## 逐题

| 题号 | 三次答案（固定编号顺序） | 投票 | 标准 | 正确 | 平票 | tokens | 记录 |
|---|---|---|---|---|---|---:|---|
| 01 | C / B / C | C | D | 否 | 否 | 107,455 | [原始记录](runs/voting3_20261221T120300612330Z/01_66f57379821e116aacb33b7a/vote.json) |
| 02 | C / B / C | C | D | 否 | 否 | 50,756 | [原始记录](runs/voting3_20261221T120300612330Z/02_66fa788abb02136c067c6d75/vote.json) |
| 03 | A / A / A | A | A | 是 | 否 | 335,204 | [原始记录](runs/voting3_20261221T120300612330Z/03_66faa0f5bb02136c067c722c/vote.json) |
| 04 | D / C / B | D | D | 是 | 是 | 32,902 | [原始记录](runs/voting3_20261221T121230661934Z/04_66fa69a4bb02136c067c6b75/vote.json) |
| 05 | C / C / C | C | C | 是 | 否 | 23,750 | [原始记录](runs/voting3_20261221T121230661934Z/05_66ed3e90821e116aacb1f82f/vote.json) |
| 06 | D / A / D | D | C | 否 | 否 | 143,095 | [原始记录](runs/voting3_20261221T121230661934Z/06_66ecf139821e116aacb1e0e1/vote.json) |
| 07 | C / B / A | C | C | 是 | 是 | 150,537 | [原始记录](runs/voting3_20261221T121230661934Z/07_66f2e874821e116aacb2c0af/vote.json) |
| 08 | C / C / C | C | C | 是 | 否 | 61,844 | [原始记录](runs/voting3_20261221T121230661934Z/08_66f530ce821e116aacb32f09/vote.json) |
| 09 | A / B / B | B | B | 是 | 否 | 55,261 | [原始记录](runs/voting3_20261221T121230661934Z/09_67066b87bb02136c067cfaa3/vote.json) |
| 10 | B / C / B | B | B | 是 | 否 | 82,192 | [原始记录](runs/voting3_20261221T121230661934Z/10_66fa50acbb02136c067c6827/vote.json) |
| 11 | D / D / D | D | B | 否 | 否 | 9,823 | [原始记录](runs/voting3_20261221T121230661934Z/11_66fa7c81bb02136c067c6e09/vote.json) |
| 12 | A / A / A | A | C | 否 | 否 | 34,377 | [原始记录](runs/voting3_20261221T121230661934Z/12_66fa700bbb02136c067c6c06/vote.json) |
| 13 | D / A / A | A | A | 是 | 否 | 273,076 | [原始记录](runs/voting3_20261221T121230661934Z/13_66f2cb0f821e116aacb2ba6d/vote.json) |
| 14 | C / A / C | C | C | 是 | 否 | 82,011 | [原始记录](runs/voting3_20261221T121821619922Z/14_66f51ab2821e116aacb325fb/vote.json) |
| 15 | D / A / A | A | A | 是 | 否 | 23,323 | [原始记录](runs/voting3_20261221T121821619922Z/15_66fa2734bb02136c067c627a/vote.json) |
| 16 | C / C / B | C | C | 是 | 否 | 578,227 | [原始记录](runs/voting3_20261221T121821619922Z/16_66fb75adbb02136c067c7d73/vote.json) |
| 17 | D / B / A | D | A | 否 | 是 | 157,074 | [原始记录](runs/voting3_20261221T121821619922Z/17_66ece545821e116aacb1dd77/vote.json) |
| 18 | C / C / C | C | C | 是 | 否 | 27,379 | [原始记录](runs/voting3_20261221T121821619922Z/18_66fb77e7bb02136c067c7db1/vote.json) |
| 19 | D / D / D | D | D | 是 | 否 | 74,473 | [原始记录](runs/voting3_20261221T121821619922Z/19_6708a096bb02136c067d1789/vote.json) |
| 20 | A / C / A | A | C | 否 | 否 | 54,780 | [原始记录](runs/voting3_20261221T121821619922Z/20_6707f349bb02136c067d13b9/vote.json) |
| 21 | A / A / A | A | A | 是 | 否 | 97,247 | [原始记录](runs/voting3_20261221T121821619922Z/21_66f908e3bb02136c067c4992/vote.json) |
| 22 | B / C / D | B | B | 是 | 是 | 584,714 | [原始记录](runs/voting3_20261221T121821619922Z/22_66f3e318821e116aacb2f9d1/vote.json) |
| 23 | A / C / A | A | A | 是 | 否 | 47,478 | [原始记录](runs/voting3_20261221T121821619922Z/23_66f1dac1821e116aacb27df1/vote.json) |
| 24 | B / D / A | B | D | 否 | 是 | 155,704 | [原始记录](runs/voting3_20261221T121821619922Z/24_66ebdd1c5a08c7b9b35e113b/vote.json) |
| 25 | C / C / D | C | C | 是 | 否 | 70,932 | [原始记录](runs/voting3_20261221T121821619922Z/25_66f3c219821e116aacb2eb4e/vote.json) |
| 26 | A / B / D | A | B | 否 | 是 | 61,269 | [原始记录](runs/voting3_20261221T121821619922Z/26_66fa1b54bb02136c067c5df7/vote.json) |
| 27 | A / A / A | A | A | 是 | 否 | 46,268 | [原始记录](runs/voting3_20261221T121821619922Z/27_66fa1e4cbb02136c067c5edf/vote.json) |
| 28 | B / B / B | B | B | 是 | 否 | 61,455 | [原始记录](runs/voting3_20261221T121821619922Z/28_66fa208bbb02136c067c5fc1/vote.json) |
| 29 | C / C / C | C | C | 是 | 否 | 53,872 | [原始记录](runs/voting3_20261221T121821619922Z/29_66fa36c9bb02136c067c6517/vote.json) |
| 30 | A / A / A | A | A | 是 | 否 | 56,769 | [原始记录](runs/voting3_20261221T121821619922Z/30_66f3df1e821e116aacb2f7be/vote.json) |
| 31 | C / C / C | C | A | 否 | 否 | 65,290 | [原始记录](runs/voting3_20261221T121821619922Z/31_66ebd3ba5a08c7b9b35e0446/vote.json) |
| 32 | A / D / A | A | D | 否 | 否 | 161,921 | [原始记录](runs/voting3_20261221T121821619922Z/32_66ec3644821e116aacb1c312/vote.json) |
| 33 | A / C / C | C | C | 是 | 否 | 84,677 | [原始记录](runs/voting3_20261221T121821619922Z/33_66ec56dd821e116aacb1cd0e/vote.json) |
| 34 | D / D / A | D | D | 是 | 否 | 229,312 | [原始记录](runs/voting3_20261221T121821619922Z/34_66ed5be2821e116aacb1fb57/vote.json) |
| 35 | D / D / D | D | B | 否 | 否 | 67,985 | [原始记录](runs/voting3_20261221T121821619922Z/35_66f39ac5821e116aacb2da81/vote.json) |
| 36 | A / A / A | A | C | 否 | 否 | 65,502 | [原始记录](runs/voting3_20261221T121821619922Z/36_66f3ad93821e116aacb2e29f/vote.json) |
| 37 | A / B / B | B | D | 否 | 否 | 338,716 | [原始记录](runs/voting3_20261221T121821619922Z/37_66f3cb88821e116aacb2eeb9/vote.json) |
| 38 | B / C / C | C | B | 否 | 否 | 60,217 | [原始记录](runs/voting3_20261221T121821619922Z/38_66f3fd3a821e116aacb30533/vote.json) |
| 39 | B / C / C | C | A | 否 | 否 | 125,054 | [原始记录](runs/voting3_20261221T121821619922Z/39_66f40c5e821e116aacb30ad2/vote.json) |
| 40 | D / D / D | D | D | 是 | 否 | 546,578 | [原始记录](runs/voting3_20261221T121821619922Z/40_66fa3843bb02136c067c655d/vote.json) |
| 41 | A / B / B | B | A | 否 | 否 | 55,652 | [原始记录](runs/voting3_20261221T121821619922Z/41_66fa542bbb02136c067c686d/vote.json) |
| 42 | B / B / D | B | B | 是 | 否 | 78,173 | [原始记录](runs/voting3_20261221T121821619922Z/42_66fa5fbcbb02136c067c6959/vote.json) |
| 43 | B / A / A | A | B | 否 | 否 | 53,997 | [原始记录](runs/voting3_20261221T121821619922Z/43_66fa6702bb02136c067c6abb/vote.json) |
| 44 | C / C / C | C | B | 否 | 否 | 36,406 | [原始记录](runs/voting3_20261221T121821619922Z/44_66fa7269bb02136c067c6c73/vote.json) |
| 45 | A / D / D | D | D | 是 | 否 | 67,903 | [原始记录](runs/voting3_20261221T121821619922Z/45_66fcf36fbb02136c067c919e/vote.json) |
| 46 | B / C / A | B | B | 是 | 是 | 444,128 | [原始记录](runs/voting3_20261221T121821619922Z/46_66fcf80dbb02136c067c928e/vote.json) |
| 47 | A / D / D | D | D | 是 | 否 | 54,867 | [原始记录](runs/voting3_20261221T121821619922Z/47_66fcfb5fbb02136c067c93ae/vote.json) |
| 48 | D / A / D | D | D | 是 | 否 | 114,989 | [原始记录](runs/voting3_20261221T121821619922Z/48_6700eb6ebb02136c067cb152/vote.json) |
| 49 | C / C / A | C | C | 是 | 否 | 87,155 | [原始记录](runs/voting3_20261221T121821619922Z/49_6708ae87bb02136c067d1847/vote.json) |
| 50 | C / C / A | C | C | 是 | 否 | 58,986 | [原始记录](runs/voting3_20261221T121821619922Z/50_670cb73fbb02136c067d2502/vote.json) |
