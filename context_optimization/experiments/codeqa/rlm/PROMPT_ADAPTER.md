# 后续运行的公共 REPL 提示适配

历史50题的cases、source快照、提示词、评分及哈希保持原样。新增`prompt_adapter.py`供后续RLM实验生成system prompt：从已冻结的论文提示词实例恢复模板，只替换context长度元数据，并在原REPL输出说明之后加入`experiment_support/repl_output_guidance.txt`的同一段提醒。

后续RLM调用将`build_system_prompt(context)`的返回值传给原版RLM的`custom_system_prompt`参数；不修改RLM库、递归算法、工具、预算或子模型调用逻辑。当前目录此前仅保存历史运行快照，没有维护中的可直接运行实验启动器；新增入口负责生成提示词，不宣称已经重跑RLM或更新历史37/50得分。

CLI仅生成新文件：`python prompt_adapter.py --context-file <context.txt> --output <new-system-prompt.txt>`。输出文件存在时拒绝覆盖。
