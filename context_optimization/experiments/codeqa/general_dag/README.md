# General DAG · CodeQA 50题

当前选项正确 **37/50（74%）**，正常结束49题，第16题预算耗尽。按用户要求，使用最近重跑中答对的第7、10、14、22题完整结果替换原错误结果；替换前33/50（66%）。这是包含定向重跑选择的汇总，不是一次全新独立50题运行。

| 内容 | 入口 |
| --- | --- |
| 当前50题与逐题轨迹 | [index.html](index.html) |
| 原30题与当前完成机制对比 | [mechanism_comparison.md](mechanism_comparison.md) |
| 错题与稳定性分析 | [analysis.md](analysis.md)、[17题新旧对照](stability.json) |
| 当前结果与统计 | [results.json](results.json)、[summary.json](summary.json) |
| 设置与提示词 | [config.json](config.json)、prompts/、[protocol.json](protocol.json) |
| 每题实际源码和原始记录 | cases/下每题provenance.json、source_snapshot/、provider/及trajectory.json |
| 选择及替换依据 | [selection.json](selection.json)、[替换前33/50](selection_before_rerun.json)、[替换审计](selection_update.json) |
| 本次未入选的重跑 | reruns/；被替换的4份旧错误记录在previous_incorrect/ |
| 原30题完整实验 | [historical30/](historical30/README.md)，19/30（63.3%） |
| 文件核验 | [verification.json](verification.json)、[artifact_hashes.json](artifact_hashes.json) |

模型为DeepSeek-V4.1-Flash，关闭思考、temperature=0，单次输出上限3072 tokens；全局64次模型调用，环境调用不设次数上限，普通节点30轮，finalizer常规总轮次32，节点上限12。摘要、补查和收尾同样计入全局预算。实际恢复行为和源码以每次尝试的快照为准：当前50条是历史复用与用户指定替换的混合记录，不能把根目录配置当作每题运行时源码完全相同的证明。

主分数沿用本次General DAG汇总的完整、无冲突最终JSON选项提取；原接口格式评分为13/50，单独保留。另外用相邻common_loop与rlm的同一明确选项提取器交叉检查，50题预测完全一致，仍为37/50，见[评分交叉核验](scoring_crosscheck.json)。方法间的重跑选择协议仍不同。

选中50条逻辑轨迹合计1,088次模型调用、11,712,007 tokens；不包含未入选的错误重跑、被替换记录和其他历史开销。原始请求、响应、评分、路径与哈希均按原字节保存，没有为整理而改写日志。完整旧30题仍位于本方法目录内。整理过程未发起新模型请求。
