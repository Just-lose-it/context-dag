# Voting@3 / Voting@5 · CodeQA 50题

同一冻结50题：**Voting@3与Voting@5均为31/50（62%）**。Voting@5原样复用前三次的150条轨迹，仅新增每题两条。第07题一次超时按用户明确要求重跑替换，原始失败保留；不采用替换时Voting@5为30/50（60%）。普通答错题未重跑。

| 方法 | 正确率 | 输入tokens | 输出tokens | 选定轨迹总tokens |
|---|---:|---:|---:|---:|
| Voting@3 | 31/50（62%） | 6,299,869 | 90,886 | 6,390,755 |
| Voting@5 | 31/50（62%） | 9,754,864 | 152,173 | 9,907,037 |

Voting@5本次实际新增3,531,510 tokens；连同原有三组的全部实际报告用量为9,922,265 tokens，均包含被替换超时的15,228 tokens。接口报告token不等于费用账单。

## 结果与入口

| 设置 | 完整报告 | 逐题页面 | 结果 | 核验 | 配置与选择 |
|---|---|---|---|---|---|
| Voting@3 | [REPORT.md](REPORT.md) | [index.html](index.html) | [results.json](results.json) | [verification.json](verification.json) | [config.json](config.json) / [selection.json](selection.json) |
| Voting@5 | [REPORT5.md](REPORT5.md) | [index5.html](index5.html) | [results5.json](results5.json) | [verification5.json](verification5.json) | [config5.json](config5.json) / [selection5.json](selection5.json) |

完整题目清单及公开输入哈希见[samples.json](samples.json)。

## 方法与设置

复用ordinary_loop的27/50（54%）实验版本及其完整提示词、题目包装、REPL和纯数字格式纠正。DeepSeek-V4.1-Flash，关闭思考，temperature=1.0、top_p=0.9，单次输出最多3072 tokens；每条轨迹最多100次模型和100次环境调用。

Voting@3每题3个独立进程、容器和REPL并行，题目按清单顺序执行。Voting@5保留前三条，每题再并行运行第4、5条；各轨迹不交流。只对最后选项计票，无效答案弃权、全无效计错；并列最高票按预先固定的sample编号选择最早出现的选项。Voting@3有7题平票，其中4题正确；Voting@5有6题平票，其中5题正确。

计票不读取标准答案，评分在轨迹结束后进行；标准答案不挂载给模型。原150条候选保持原样，新增100条的初始模型请求与对应原样本完全一致。

## 第07题替换及成本口径

Voting@5原sample_05生成低效逐字符搜索，触发原90秒REPL超时。用户明确要求只重跑这条并替换选定结果。重跑答案C，最终5票C2/B2/A1，按原平票规则选C，答对。原超时保存在sample_05，重跑保存在r5，未覆盖原件。

[替换记录](runs/voting5_20261221T124452184444Z/REPLACEMENT.json) · [原始失败](runs/voting5_20261221T124452184444Z/07_66f2e874821e116aacb2c0af/sample_05/result.json) · [重跑](runs/voting5_20261221T124452184444Z/07_66f2e874821e116aacb2c0af/r5/result.json)

最终250条选定轨迹均正常结束；实际有251条模型执行轨迹，其中1条原超时未进入最终投票但计入实际用量。另一次源码归档遇到Windows长路径限制，模型请求为0，记录保留。恢复前后controller源码、暂停、确认及替换依据均在原批次中保存。

## 原始批次与核验

| 题号 | 设置 | 正确 | 原始记录 |
|---|---|---|---|
| 01–03 | Voting@3 | 1/3 | [批次](runs/voting3_20261221T120300612330Z/summary.json) |
| 04–13 | Voting@3 | 7/10 | [批次](runs/voting3_20261221T121230661934Z/summary.json) |
| 14–50 | Voting@3 | 23/37 | [批次](runs/voting3_20261221T121821619922Z/summary.json) |
| 01–50 | 补至Voting@5 | 31/50 | [批次](runs/voting5_20261221T124452184444Z/summary.json) |

Voting@3核验1007次请求及8349个原始文件哈希；Voting@5核验选定新增653次请求、原超时5次请求及5561个原始文件哈希，全部通过。核验同时检查候选复用、初始输入、模型身份、采样参数、选项与token求和。核验不调用模型或Docker。

在仓库根目录运行：

```powershell
python -m context_optimization.experiments.codeqa.voting.verify context_optimization/experiments/codeqa/voting/runs/voting3_20261221T120300612330Z
python -m context_optimization.experiments.codeqa.voting.verify_extend context_optimization/experiments/codeqa/voting/runs/voting5_20261221T124452184444Z
```

第一条用于三个Voting@3批次，可替换为上表其他批次的实际目录。全部当前文件清单见[artifact_hashes.json](artifact_hashes.json)；[artifact_hashes_voting3.json](artifact_hashes_voting3.json)对应原Voting@3提交c8f9ff1，聚合README等后续已更新，应在该历史提交核对。冻结记录中的旧路径保持原义。

## 对照结果与限制

| 方法 | 同组50题 |
|---|---|
| 当前提问交接DAG | 39/50（78%） |
| RLM | 37/50（74%） |
| 旧General DAG（定向成功重跑选择汇总） | 37/50（74%） |
| Voting@3 | 31/50（62%） |
| Voting@5（含用户指定超时替换） | 31/50（62%） |
| 同温度Single@1，固定sample_01 | 28/50（56%） |
| 当前Single loop，temperature=0 | 27/50（54%） |

Voting@5相对@3有4题由错变对、4题由对变错，整体准确率相同。前5题已参与调试；各方法预算、温度、工具协议不同，旧General DAG还含成功重跑选择。以上是固定开发集描述性比较，不单独归因协作机制或宣称显著性。

## 维护入口

运行命令见[HOW_TO_RUN](../HOW_TO_RUN.md#6-voting3和补至voting5)。`loop/`逐字复制本实验原始轨迹中的loop及提示词，避免外层loop后来新增的提示词触发原有一致性校验；只调整依赖定位，采样、独立轨迹、投票和校验机制保留。来源和逐文件哈希见[migration.json](migration.json)，原始记录不变。
