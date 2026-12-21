# Ordinary loop

当前实现为CodeQA 27/50实验使用的single loop + REPL。`runtime.run(task, complete, execute, limit, history=None, context_metadata=...)`保留完整单段消息历史并返回`(answer, messages)`。它调用同一个持久REPL，不包含摘要、委派或子模型。

`worker_prompt.txt`与实际执行提示词逐字相同；`tools.py`保存相同REPL定义；`request_contract.py`保留统一content/actions结构响应的恢复逻辑。数字最终答案不合格时使用相同纠正提示、关闭工具，并继续在原模型预算内请求。

CodeQA客户端、预算、题目适配、运行入口和记录位于[experiments/codeqa/ordinary_loop](../experiments/codeqa/ordinary_loop/README.md)。循环、客户端和提示词通过全部50题离线记录回放验证，不是重新运行模型。

原ordinary_loop已归档至`../_local/archive/ordinary_loop_before_repl_20261221/`；历史60%实验仍在common_loop中。晋升依据及仅用于导入/路径的调整见[promotion.json](promotion.json)。
