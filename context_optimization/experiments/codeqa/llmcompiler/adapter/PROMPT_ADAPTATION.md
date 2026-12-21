# 分次读取说明的精准适配

对应用户要求修复PROMPT_AUDIT.md中的遗漏；仅修改维护中的提示词数据和工具描述，保留原版算法、调度和历史运行。

- Planner：在工具使用区、任务要求及示例之前，说明可分批调用REPL；当前计划以原生join结束，Joinner看到实际观察后可请求Replan，后续计划根据Previous Plan继续读取。不强制每题重规划，也不指定固定调查轮数。
- Joinner：在任务要求及示例之前，增加同一20000字符观察上限、截断不代表内容不存在，以及可通过Replan申请进一步读取的说明；不加入Python执行手册。
- 示例：沿用同一optimizer配置题及已有成功示例。在Joinner示例区补充“只有build_optimizer签名、证据不足→Replan”，随后展示原成功示例；与既有Replanner的Previous Plan/Current Plan示例对应。所有示例仍在任务要求之后、共同证据和作答要求之前。
- 工具描述：精确替换共同工具描述中不适用的“节点内持久”表述，明确每调用一个新节点进程；保留context、print及无模型helper的说明。没有改变REPL执行代码或工具参数。

19项离线检查通过，包括示例位置、实际用示例走通原版Replan主循环、原版通用规划指令完整保留。validation/prompt_only_change.json记录REPL执行方法AST与上一批完全一致；上游57个文件按provenance哈希核验。生成的planner/replanner/joinner提示词见prompt_preview/。
