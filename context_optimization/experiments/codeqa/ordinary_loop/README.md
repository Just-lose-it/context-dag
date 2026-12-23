# Ordinary loop · CodeQA 50题

当前 single loop + REPL：**27/50（54%）**，最终数字格式50/50，无执行失败。按冻结final50顺序分三批执行：前5题1/5、第6–15题5/10、第16–50题21/35；三批代码、提示词和模型配置一致，没有择优替换。

[逐题总表](index.html) · [完整结果](results.json) · [配置](config.json) · [样本与来源](selection.json) · [核验](verification.json)

DeepSeek-V4.1-Flash，temperature=0，关闭思考，单次输出3072 tokens。每题最多100次模型调用、100次环境调用；结构响应恢复及最终数字格式纠正计入原预算，不使用标准答案。使用统一content/actions JSON Schema，单段完整历史、一个持久REPL，没有委派或摘要。REPL结果正文上限20000字符。

50题共454次模型调用、364次REPL调用、39次最终格式纠正，reported tokens **4,111,337**（输入4,064,957，输出46,380）。不是新增费用账单；本次整理没有模型调用。

前5题曾用于多轮调试，不能视为未参与开发的保留集。该结果独立于历史[Common loop 30/50（60%）](../common_loop/README.md)，旧结果与原始哈希保持原样。

## 批次结果与 token 用量

以下为本次同一版本的三批运行；输入包含多轮历史重放，token 为接口报告用量，不等同于实际扣费金额。

| 批次 | 题号 | 正确数 | 输入 tokens | 输出 tokens | 总 tokens |
|---|---|---|---:|---:|---:|
| [第1批](batch_metadata/review-five-20261221T111711720184Z/protocol.json) | 01–05 | 1/5 | 293,229 | 4,384 | 297,613 |
| [第2批](batch_metadata/review-ten-20261221T112258416816Z/protocol.json) | 06–15 | 5/10 | 903,394 | 6,556 | 909,950 |
| [第3批](batch_metadata/review-last35-20261221T113306621099Z/protocol.json) | 16–50 | 21/35 | 2,868,334 | 35,440 | 2,903,774 |
| **合计** | **01–50** | **27/50（54%）** | **4,064,957** | **46,380** | **4,111,337** |

## 逐题结果与 token 用量

每行对应一次题目运行，包含该题的全部模型调用、结构响应恢复和最终格式纠正用量。

| 题号 | 输出／标准答案 | 结果 | 输入 tokens | 输出 tokens | 总 tokens | 原始记录 |
|---|---|---|---:|---:|---:|---|
| 01 | B／D | 错 | 93,763 | 1,566 | 95,329 | [记录](cases/01_66f57379821e116aacb33b7a/result.json) |
| 02 | C／D | 错 | 5,212 | 103 | 5,315 | [记录](cases/02_66fa788abb02136c067c6d75/result.json) |
| 03 | D／A | 错 | 173,757 | 2,190 | 175,947 | [记录](cases/03_66faa0f5bb02136c067c722c/result.json) |
| 04 | B／D | 错 | 12,339 | 302 | 12,641 | [记录](cases/04_66fa69a4bb02136c067c6b75/result.json) |
| 05 | C／C | 对 | 8,158 | 223 | 8,381 | [记录](cases/05_66ed3e90821e116aacb1f82f/result.json) |
| 06 | D／C | 错 | 36,424 | 586 | 37,010 | [记录](cases/06_66ecf139821e116aacb1e0e1/result.json) |
| 07 | C／C | 对 | 87,405 | 653 | 88,058 | [记录](cases/07_66f2e874821e116aacb2c0af/result.json) |
| 08 | C／C | 对 | 33,065 | 349 | 33,414 | [记录](cases/08_66f530ce821e116aacb32f09/result.json) |
| 09 | A／B | 错 | 18,032 | 202 | 18,234 | [记录](cases/09_67066b87bb02136c067cfaa3/result.json) |
| 10 | B／B | 对 | 26,636 | 474 | 27,110 | [记录](cases/10_66fa50acbb02136c067c6827/result.json) |
| 11 | D／B | 错 | 3,340 | 42 | 3,382 | [记录](cases/11_66fa7c81bb02136c067c6e09/result.json) |
| 12 | A／C | 错 | 20,243 | 578 | 20,821 | [记录](cases/12_66fa700bbb02136c067c6c06/result.json) |
| 13 | D／A | 错 | 621,221 | 1,639 | 622,860 | [记录](cases/13_66f2cb0f821e116aacb2ba6d/result.json) |
| 14 | C／C | 对 | 44,891 | 1,284 | 46,175 | [记录](cases/14_66f51ab2821e116aacb325fb/result.json) |
| 15 | A／A | 对 | 12,137 | 749 | 12,886 | [记录](cases/15_66fa2734bb02136c067c627a/result.json) |
| 16 | A／C | 错 | 75,434 | 1,308 | 76,742 | [记录](cases/16_66fb75adbb02136c067c7d73/result.json) |
| 17 | A／A | 对 | 39,888 | 754 | 40,642 | [记录](cases/17_66ece545821e116aacb1dd77/result.json) |
| 18 | C／C | 对 | 6,290 | 396 | 6,686 | [记录](cases/18_66fb77e7bb02136c067c7db1/result.json) |
| 19 | D／D | 对 | 30,723 | 880 | 31,603 | [记录](cases/19_6708a096bb02136c067d1789/result.json) |
| 20 | C／C | 对 | 17,282 | 636 | 17,918 | [记录](cases/20_6707f349bb02136c067d13b9/result.json) |
| 21 | A／A | 对 | 59,253 | 1,125 | 60,378 | [记录](cases/21_66f908e3bb02136c067c4992/result.json) |
| 22 | C／B | 错 | 818,275 | 8,113 | 826,388 | [记录](cases/22_66f3e318821e116aacb2f9d1/result.json) |
| 23 | A／A | 对 | 9,442 | 244 | 9,686 | [记录](cases/23_66f1dac1821e116aacb27df1/result.json) |
| 24 | A／D | 错 | 264,903 | 1,316 | 266,219 | [记录](cases/24_66ebdd1c5a08c7b9b35e113b/result.json) |
| 25 | B／C | 错 | 24,812 | 569 | 25,381 | [记录](cases/25_66f3c219821e116aacb2eb4e/result.json) |
| 26 | A／B | 错 | 8,799 | 141 | 8,940 | [记录](cases/26_66fa1b54bb02136c067c5df7/result.json) |
| 27 | A／A | 对 | 16,301 | 478 | 16,779 | [记录](cases/27_66fa1e4cbb02136c067c5edf/result.json) |
| 28 | B／B | 对 | 18,952 | 337 | 19,289 | [记录](cases/28_66fa208bbb02136c067c5fc1/result.json) |
| 29 | C／C | 对 | 10,147 | 273 | 10,420 | [记录](cases/29_66fa36c9bb02136c067c6517/result.json) |
| 30 | A／A | 对 | 36,980 | 368 | 37,348 | [记录](cases/30_66f3df1e821e116aacb2f7be/result.json) |
| 31 | C／A | 错 | 21,347 | 318 | 21,665 | [记录](cases/31_66ebd3ba5a08c7b9b35e0446/result.json) |
| 32 | D／D | 对 | 121,593 | 1,248 | 122,841 | [记录](cases/32_66ec3644821e116aacb1c312/result.json) |
| 33 | C／C | 对 | 44,802 | 704 | 45,506 | [记录](cases/33_66ec56dd821e116aacb1cd0e/result.json) |
| 34 | D／D | 对 | 118,500 | 1,574 | 120,074 | [记录](cases/34_66ed5be2821e116aacb1fb57/result.json) |
| 35 | D／B | 错 | 10,623 | 185 | 10,808 | [记录](cases/35_66f39ac5821e116aacb2da81/result.json) |
| 36 | A／C | 错 | 120,680 | 1,114 | 121,794 | [记录](cases/36_66f3ad93821e116aacb2e29f/result.json) |
| 37 | B／D | 错 | 90,362 | 983 | 91,345 | [记录](cases/37_66f3cb88821e116aacb2eeb9/result.json) |
| 38 | B／B | 对 | 21,765 | 329 | 22,094 | [记录](cases/38_66f3fd3a821e116aacb30533/result.json) |
| 39 | B／A | 错 | 265,227 | 3,072 | 268,299 | [记录](cases/39_66f40c5e821e116aacb30ad2/result.json) |
| 40 | D／D | 对 | 113,959 | 990 | 114,949 | [记录](cases/40_66fa3843bb02136c067c655d/result.json) |
| 41 | B／A | 错 | 19,224 | 3,530 | 22,754 | [记录](cases/41_66fa542bbb02136c067c686d/result.json) |
| 42 | B／B | 对 | 13,134 | 410 | 13,544 | [记录](cases/42_66fa5fbcbb02136c067c6959/result.json) |
| 43 | A／B | 错 | 13,862 | 314 | 14,176 | [记录](cases/43_66fa6702bb02136c067c6abb/result.json) |
| 44 | C／B | 错 | 15,905 | 307 | 16,212 | [记录](cases/44_66fa7269bb02136c067c6c73/result.json) |
| 45 | D／D | 对 | 13,690 | 350 | 14,040 | [记录](cases/45_66fcf36fbb02136c067c919e/result.json) |
| 46 | B／B | 对 | 300,126 | 1,287 | 301,413 | [记录](cases/46_66fcf80dbb02136c067c928e/result.json) |
| 47 | D／D | 对 | 17,975 | 369 | 18,344 | [记录](cases/47_66fcfb5fbb02136c067c93ae/result.json) |
| 48 | A／D | 错 | 79,734 | 536 | 80,270 | [记录](cases/48_6700eb6ebb02136c067cb152/result.json) |
| 49 | C／C | 对 | 7,575 | 182 | 7,757 | [记录](cases/49_6708ae87bb02136c067d1847/result.json) |
| 50 | C／C | 对 | 20,770 | 700 | 21,470 | [记录](cases/50_670cb73fbb02136c067d2502/result.json) |


## 实现与原始证据

当前算法和提示词已接入[ordinary_loop](../../../ordinary_loop/README.md)。客户端、题目包装、配置及运行控制保存在本目录。算法循环、客户端、结构响应恢复和题目函数均从实际执行版本提取；只调整模块导入、提示词路径、源码归档位置、启动入口，并移除未使用的DAG分支。

`cases/<id>/`完整保存每题原始模型请求/响应、工具观察、轨迹、REPL输出、配置、题目和实际源码快照。`batch_metadata/`保存三个来源批次的原始protocol/summary/audit等，`original_aggregate/`保留本地原汇总。原始文件中的旧绝对路径保持原义，不批量改写。

`original_files.json`覆盖迁入的4528个原始文件；`artifact_hashes.json`覆盖整个方法目录。`results.json`与本页是迁移后的可导航索引。`source/`保存实际执行版本，维护源码的拆分与路径调整见[晋升记录](../../../ordinary_loop/promotion.json)。

50题离线回放逐一比较了454次实际请求、364次工具调用和最终答案，全部与原始记录一致；回放通过mock返回已记录响应，不访问API或Docker。

## 离线验证及新入口

在context-dag根目录执行：

```powershell
D:/a/python.exe -m context_optimization.experiments.codeqa.ordinary_loop.verify
D:/a/python.exe -m pytest -q context_optimization/experiments/codeqa/ordinary_loop/test_promotion.py --import-mode=importlib
D:/a/python.exe -m context_optimization.experiments.codeqa.ordinary_loop.runner --case 01_66f57379821e116aacb33b7a --preflight
```

新运行必须显式调用runner并提供凭证，输出到独立runs目录；本次迁移未运行模型。

运行入口直接使用本目录`loop/`中原实验代码与提示词，避免外层loop后续提示词更新影响复现。只调整导入和源码快照路径，见[entry_migration.json](entry_migration.json)。
