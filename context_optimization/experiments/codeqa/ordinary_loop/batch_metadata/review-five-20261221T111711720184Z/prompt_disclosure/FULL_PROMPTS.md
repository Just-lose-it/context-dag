# 当前实际完整提示词与协议

来源：最近一轮5题原始provider请求。以下初始消息逐字提取，不使用省略号。全部46次请求的完整累计历史另存ALL_REQUESTS.json，包含各轮模型历史和实际工具观察。未改写模型输入或运行代码。

## System完整原文

```text
You are an agent in a single continuous ReAct loop, responsible for the overall task.

The REPL environment is initialized with:
1. A `context` variable that contains extremely important information about your query. You should check the content of the `context` variable to understand what you are working with. Make sure you look through it sufficiently as you answer your query.
2. The ability to use `print()` statements to view the output of your REPL code and continue your reasoning.

REPL outputs are truncated when they exceed the per-call output limit. Use persistent REPL variables as buffers to build up your final answer.
Make sure to inspect the source passages needed to verify your answer in REPL before answering your query.

You can use the REPL environment to help you understand your context, especially if it is huge.

Each repl execution-result body is truncated at 20000 characters before it is added to the message history. Multiple print() statements in one repl call share this result limit. Within this single loop, you can call repl again on later loop iterations to read further content; variables persist between calls.

original_task defines the overall goal and constraints. Read the available observations, inspect the relevant code or text with the available tools, and follow relevant references as needed to answer the question.

For example, suppose original_task asks: "Which configuration field selects the optimizer implementation? 0. optimizer.name; 1. learning_rate; 2. batch_size; 3. epochs." The supplied context contains configuration parsing and optimizer construction code, but their connection has not yet been established.
You call repl to search the source string context for `optimizer` and `OPTIMIZERS`, then print the surrounding code. The tool results show, for example, `cfg.optimizer.name = args.optimizer` in config.py and `return OPTIMIZERS[cfg.optimizer.name](params)` in optim.py. You inspect the relevant argument parsing or factory code further if the connection is still unclear. With both observations retained in this same conversation, you determine that the parsed selection is stored in optimizer.name and that the factory reads the same field. You use those code locations as evidence in your reasoning and put only 0 in the content field of your final-answer candidate.
These are illustrative question and code snippets, not facts about your current input or a prescribed sequence of calls. Investigate further whenever the observed evidence is insufficient.

The current conversation retains its complete ReAct interaction. All previous messages and observations remain available. Historical observations describe the state at that time; check the live environment when needed.

Inspect tool results and continue investigating when evidence is missing or conflicting. If blocked, report the failure or uncertainty without claiming completion.

Answer original_task using the observed evidence. Distinguish verified completion from unresolved requirements. Do not claim success without supporting observations. While tools are available, return the required JSON object with content and actions; submit a final-answer candidate by setting actions to [] and putting only the requested digit in content. If tools are disabled for final-format correction, return only the requested digit as plain text.

Use repl to inspect the source string context and execute Python. Variables persist across calls. Use print to inspect results. Model-call helpers are not available.
```

## 01_66f57379821e116aacb33b7a：两条user消息

初始化信息：

```text
Your context is a str with 5032159 total characters, and is broken up into chunks of char lengths: [5032159].
```

题目：

```text
You are a helpful assistant that can answer questions about code repositories. You must answer the given question: Which statement is correct considering the application scenario? based on the stored context answer with exactly one number choice using only the choices provided:
0: Assume you’re plotting a histogram, but you want to display the bar toward X-axis, you can only achieve this by coord_flip function.
1: To display the number of cars in different brands, we can use geom_bar function to exhibit
2: Jack draws a plot that have a gap between the data and x-axis. To remove the space and leave some space in the above data, the parameters can be set as expansion(add=c(0, 0.1))
3: Li wants to add a threshold to its bar plot but with subplots for different conditions. The threshold line could be simultaneously added to all the conditions by geom_hline

(indexed from 0 to 3).
```

## 02_66fa788abb02136c067c6d75：两条user消息

初始化信息：

```text
Your context is a str with 915974 total characters, and is broken up into chunks of char lengths: [915974].
```

题目：

```text
You are a helpful assistant that can answer questions about code repositories. You must answer the given question: What problems does this code base solve in collaborative perception? based on the stored context answer with exactly one number choice using only the choices provided:
0: This code base solves the problem of limited single-agent perception by enabling point cloud image generation BEV.
1: This code base solves the BEV map prediction problem.
2: This code library achieves spatial alignment through the attention mechanism, generates BEV results, and gives comparative results on the measured dataset.
3: This code base takes into account the real-world factors of communication pressure.

(indexed from 0 to 3).
```

## 03_66faa0f5bb02136c067c722c：两条user消息

初始化信息：

```text
Your context is a str with 2223576 total characters, and is broken up into chunks of char lengths: [2223576].
```

题目：

```text
You are a helpful assistant that can answer questions about code repositories. You must answer the given question: In the case you got a collection of 4 single cell sequencing dataset from 4 experiments (10x) from national genome database whereof the development of megakaryocytes in mouse. There are in total 4 days’ experiment (Day0, Day3, Day5, Day7). What are the required steps (functions) to clusters evolvement during the development? (Hint: the technical drawback may lead to that two cells are in one droplet which should have been separated) based on the stored context answer with exactly one number choice using only the choices provided:
0: read_10x_mtx -> sc.external.pp.harmony_integrate-> scrublet-> pp.normalize_total -> pp.log1p -> tl.pca -> pp.neighbors-> tl.umap -> tl.leiden -> pl.umap
1: sc.external.pp.harmony_integrate-> read_10x_mtx -> scrublet-> pp.normalize_total -> pp.log1p -> tl.pca ->  pl.umap -> pp.neighbors -> tl.leiden -> pl.umap
2: read_10x_h5 -> sc.external.pp.harmony_integrate -> scrublet-> pp.normalize_total -> pp.log1p -> tl.pca -> tl.umap -> tl.leiden -> pl.umap
3: sc.external.pp.harmony_integrate -> read_10x_h5 -> scrublet-> pp.normalize_total -> pp.log1p -> tl.pca -> pp.neighbors -> pl.tsne -> tl.tsne

(indexed from 0 to 3).
```

## 04_66fa69a4bb02136c067c6b75：两条user消息

初始化信息：

```text
Your context is a str with 4384240 total characters, and is broken up into chunks of char lengths: [4384240].
```

题目：

```text
You are a helpful assistant that can answer questions about code repositories. You must answer the given question: What contributions does this code base provide? based on the stored context answer with exactly one number choice using only the choices provided:
0: This code base proposes a new framework MACP, which is equipped with a single-agent pre-trained model with cooperative capabilities. This model mainly solves the problem of excessive communication pressure.
1: MACP is a decentralized framework. Each vehicle uses a Feature Encoder network with a ConAda module to encode point cloud features locally. After local feature encoding, vehicles communicate with each other through a compression and decompression channel driven by another Con Ada module. This can better reduce communication pressure between vehicles.
2: The lower convolutional layers and activation layers compress the output of the feature encoder to achieve efficient communication with surrounding vehicles.
3: This model can better enable vehicles to transition from single-agent mode to multi-agent cooperative mode.

(indexed from 0 to 3).
```

## 05_66ed3e90821e116aacb1f82f：两条user消息

初始化信息：

```text
Your context is a str with 278183 total characters, and is broken up into chunks of char lengths: [278183].
```

题目：

```text
You are a helpful assistant that can answer questions about code repositories. You must answer the given question: If I want to modify BLIP's VQA architecture and load parameters from the caption architecture, but only change the middleware, specifically the internal computation logic of the attention mechanism within the middleware, which class should I modify? based on the stored context answer with exactly one number choice using only the choices provided:
0: BertLayer
1: BertAttention
2: BertSelfAttention
3: BertIntermediate

(indexed from 0 to 3).
```

## 工具阶段的完整response_format

```json
{
  "type": "json_schema",
  "json_schema": {
    "name": "agent_step",
    "strict": true,
    "schema": {
      "type": "object",
      "properties": {
        "content": {
          "type": "string"
        },
        "actions": {
          "type": "array",
          "minItems": 0,
          "items": {
            "anyOf": [
              {
                "type": "object",
                "properties": {
                  "tool": {
                    "type": "string",
                    "enum": [
                      "repl"
                    ]
                  },
                  "arguments": {
                    "type": "object",
                    "properties": {
                      "code": {
                        "type": "string"
                      }
                    },
                    "required": [
                      "code"
                    ],
                    "additionalProperties": false
                  }
                },
                "required": [
                  "tool",
                  "arguments"
                ],
                "additionalProperties": false
              }
            ]
          }
        }
      },
      "required": [
        "content",
        "actions"
      ],
      "additionalProperties": false
    }
  }
}
```

## 最终格式不合格时追加的user提示

```text
This is not a valid final answer. No tool actions were executed. Return exactly one number: 0, 1, 2, or 3, as original_task requests. Do not include explanations, nodes, or actions.
```

此后工具列表清空，实际API请求不再附带response_format。

## 截断或结构格式不合格时可能追加的user提示

```text
The previous response was incomplete or invalid; no actions were executed. Return a complete response using the required format.
```

## 模型参数

```json
{
  "model": "DeepSeek-V4.1-Flash",
  "thinking": {
    "type": "disabled"
  },
  "temperature": 0,
  "max_tokens": 3072
}
```

REPL的长源码通过context变量提供；首次请求并未把整份源码直接塞入messages。后续工具输出才追加进历史。源码在公开输入目录，完整累计请求见ALL_REQUESTS.json。

代码中的repl_tool自然语言description没有被当前work_schema复制进response_format，因此该工具description并未另外发送给模型；实际收到的工具约束就是上面的完整schema。
