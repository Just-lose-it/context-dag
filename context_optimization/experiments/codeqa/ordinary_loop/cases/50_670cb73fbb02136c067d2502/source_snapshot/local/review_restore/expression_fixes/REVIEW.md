# 逐句替换审阅

仅使用精确字符串定位替换，每处检查唯一命中；未使用补丁工具，未重新编写整份提示词。可用replacements.json重放全部替换，验证未发生额外改动。

题目叙述方式沿用DAG：全部50题正文、选项与引导措辞逐字相同，仅将末尾`(indexed from 0 to 3).`前的空格换成空行。DAG共用代码未修改。single loop通过本地包装处理，所有本地启动入口引用同一包装。

配置保持不变：temperature=0、关闭思考、统一content/actions调用、100/100预算、最终格式纠正均保留。未调用模型、未运行实验。

## 1. 提示词替换

**原文**

1. A ‘context‘ variable that contains extremely important information about your query. You should check the content of the ‘context‘ variable to understand what you are working with. Make sure you look through it sufficiently as you answer your query.

**替换为**

1. A `context` variable that contains extremely important information about your query. You should check the content of the `context` variable to understand what you are working with. Make sure you look through it sufficiently as you answer your query.

## 2. 提示词替换

**原文**

‘print()‘

**替换为**

`print()`

## 3. 提示词替换

**原文**

You will only be able to see truncated outputs from the REPL environment.

**替换为**

REPL outputs are truncated when they exceed the per-call output limit.

## 4. 提示词替换

**原文**

Use these variables as buffers to build up your final answer.

**替换为**

Use persistent REPL variables as buffers to build up your final answer.

## 5. 提示词替换

**原文**

Make sure to explicitly look through the entire context in REPL before answering your query.

**替换为**

Make sure to inspect the source passages needed to verify your answer in REPL before answering your query.

## 6. 提示词替换

**原文**

Within the same node,

**替换为**

Within this single loop,

## 7. 提示词替换

**原文**

A. optimizer.name; B. learning_rate; C. batch_size; D. epochs.

**替换为**

0. optimizer.name; 1. learning_rate; 2. batch_size; 3. epochs.

## 8. 提示词替换

**原文**

You return the requested final answer A, citing those code locations.

**替换为**

You use those code locations as evidence in your reasoning and put only 0 in the content field of your final-answer candidate.

## 9. 提示词替换

**原文**

A text-only final response ends the task.

**替换为**

While tools are available, return the required JSON object with content and actions; submit a final-answer candidate by setting actions to [] and putting only the requested digit in content. If tools are disabled for final-format correction, return only the requested digit as plain text.

## 题目末尾说明分段

原文：

```text
3: <最后一个选项> (indexed from 0 to 3).
```

修改后：

```text
3: <最后一个选项>

(indexed from 0 to 3).
```

只有空白分段改变，不重新写题干、选项或编号说明。

[完整精确替换清单](replacements.json) · [代码差异](changes.diff) · [离线核验](verification.json)
