# RLM · CodeQA 50题

明确选项准确率 **37/50（74%）**。

采用论文公开提示词与固定版本RLM实现，depth=1，主循环30轮及官方收尾，REPL输出上限20,000字符，总模型调用保护为64次。模型与采样使用本实验指定设置，不等同于原论文的模型设置。

两种方法使用同一份明确选项提取程序；允许裸选项、唯一JSON answer字段、FINAL标签及明确答案句式，拒绝冲突或未完成分析中的猜测。

纯数字精确匹配为35/50（70%），纯数字格式输出47/50；明确选项指标为37/50（74%）。

| 文件 | 内容 |
| --- | --- |
| [index.html](index.html) | 50题结果与逐题轨迹入口 |
| [config.json](config.json) | 模型、采样、预算、控制器与评分设置 |
| [samples.json](samples.json) | 样本ID与原始context哈希 |
| [results.json](results.json) | 统一口径汇总和逐题结果 |
| cases/ | 每题最终输出、原始模型和工具记录 |
| source/ | 实际运行组件源码快照及共同评分程序 |
| [verification.json](verification.json) | 数据、分数和记录完整性校验 |
| [artifact_hashes.json](artifact_hashes.json) | 文件SHA-256清单 |

原始输入统一位于 [datasets/codeqa/final50](../../../datasets/codeqa/final50/README.md)，标准答案与public输入分离。源码快照用于核查实际组件；可直接运行的维护入口为[adapter/run.py](adapter/run.py)，使用同一组原始输入和冻结提示词。原始模型请求、响应与执行日志按原字节保存。

模型：DeepSeek-V4.1-Flash，关闭思考，temperature=0，max_tokens=3072。tokens为逻辑轨迹用量，不等同于新增费用。

实际子模型使用：**49/50题（98%）**，根模型209次、子模型540次（成功536次、失败4次）。仅第19题没有子模型调用。每题次数见 [submodel_calls.json](submodel_calls.json) 与 [结果总表](index.html)。

[运行方法](../HOW_TO_RUN.md#7-rlm) · [迁移核验](adapter/verification.json)。原生RLM循环、64次模型调用保护和原始50题记录保留，新增运行写入runs/。
