# Single loop 待审阅改动

按用户最新澄清：提示词恢复旧版内容；调用方式继续统一使用content/actions JSON Schema。原生tool calling的改动已撤回。

## 当前候选

- 提示词从60%实验冻结system.txt恢复完整内容。检索示例、证据要求、追查说明完整保留；只将示例的Bash搜索替换成REPL搜索context，并将末尾工具说明替换成REPL说明。
- 调用方式保留此前统一的content/actions JSON Schema，包括结构响应解码、截断及不合格响应的恢复；不切换原生tool calling。
- 数字0–3答案、最终格式纠正及关闭工具后的收尾保持不变。50题task哈希与此前两批相同。
- 配置与此前已确认版本逐项相同：temperature=0、thinking disabled、DeepSeek-V4.1-Flash、3072输出上限、100次模型/100次环境调用上限、REPL及其输出限制。未设置top_p。
- 控制器保留非法工具参数反馈和历史保留处理；结构响应的恢复仍通过统一适配层执行。未新增委派、摘要或强制最低读取次数。

## 审阅文件

- [提示词相对60%原版的diff](prompt_vs_original60.diff)：只有两处REPL描述替换。
- [相对此前46%版本的代码diff](changes_vs_previous.diff)。
- [离线核验](verification.json)。

10项离线检查通过，其中请求测试通过mock核验实际发送content/actions JSON Schema。未调用API，未运行实验或启动Docker。当前修改没有新准确率。此前46%结果和所有原始快照保留。
