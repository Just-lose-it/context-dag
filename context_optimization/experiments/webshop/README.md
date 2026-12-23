# WebShop · 连续30题对比实验

[怎么运行](HOW_TO_RUN.md)

同一组30道购物指令，五种方法各完成30题；ReAct每题独立运行5次，共270次物理运行。所有题按第01—30题连续展示，不按批次、补跑或重跑来源拆开。

[逐题总表](index.html) · [逐题结果](results.json) · [汇总](summary.json) · [实际设置与选择依据](selection.json) · [原始文件哈希](original_files.json) · [完整性核验](verification.json)

| 方法 | 平均得分（百分制） | 满分数 | 满分率 | 已报告tokens |
|---|---:|---:|---:|---:|
| ReAct | 67.50 | 15/30 | 50.00% | 5,123,190 |
| Voting | 55.56 | 13/30 | 43.33% | 5,910,299 |
| Compiler | 80.56 | 21/30 | 70.00% | 11,235,065 |
| DAG | 84.17 | 21/30 | 70.00% | 7,673,399 |
| RLM | 57.78 | 14/30 | 46.67% | 4,070,698 |
| ReAct Voting@5 | 75.83 | 17/30 | 56.67% | 19,880,439 |

模型为DeepSeek-V4.1-Flash，关闭思考，单次输出3072 tokens；每条轨迹100次模型、50次真实动作、100次真实＋探索＋回放总步数上限。RLM和Compiler的REPL代码执行上限100次。各方法保留自身的原生轮次和节点限制，实际配置见config.json与逐题记录。原生Voting每步采样5个候选；ReAct Voting@5为五条完整轨迹的购买投票，两者不同。Voting@5的费用统计包含全部五条轨迹，单次ReAct复用固定第一条，不重复执行。

本地10k商品环境、随机种子233，样本依据见[数据选择](../../datasets/webshop/selection.json)，不是论文的官方500题评测。得分直接采用真实WebShop反馈；满分率为score=1的比例，平均分为原生奖励乘100。

本组按用户要求沿用既有ReAct、Voting及已核验的Compiler、DAG记录，RLM使用修正后整题单次原生completion的30条新轨迹；旧RLM成绩不计入。早期11题ReAct及Voting的提示词未包含后来补充的可见商品链接说明，实际版本逐字保留，不追写旧请求。不把这组记录描述成完全同版本、一次同步冷启动的实验。

接口无响应的合格重试固定替换失败尝试，失败原件保留；预算耗尽、部分得分和未购买按实际结果保留，不按成功择优。扩容时两次缺少原作者依赖的启动失败没有模型调用，不计成绩，原日志留在_local。格式纠正使用同一上下文并计入原预算。

每题cases/<题号_session>/records.zip无损保存9条选定运行：ReAct的sample_01—05，以及Voting、Compiler、DAG、RLM各一条。包括全部轮次提示词、原始响应、真实与私有探索轨迹、实际配置及适配源码；内部字节与原路径不改写。source/保留固定原作者源码与来源元数据。当前维护入口为adapted/run.py和dag_adapted/run.py，环境源码在datasets/webshop/environment.py；只迁移导入、路径和输出位置，不修改方法机制。源码版本来源只作为元数据，不拆成多个结果批次。

离线验证：从仓库根目录执行`python context_optimization/experiments/webshop/verify.py`。验证不调用模型或WebShop，不依赖_local中的原目录。

运行入口：[ReAct／Voting／RLM／Compiler](adapted/run.py) · [DAG](dag_adapted/run.py) · [迁移核验](migration_verification.json)。新运行统一写入忽略的runs/，source/adapter与cases/records.zip继续作为冻结证据，不修改。
