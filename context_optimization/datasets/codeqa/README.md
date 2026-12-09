当前50题输入见 [final50/](final50/README.md)，结果见 [CodeQA实验](../../experiments/codeqa/README.md)。下文记录原30题数据准备过程，保留作来源说明。

> 当前职责：prepare/sample脚本与sampling保存准备和抽样；data.py校验正文；evaluation.py评分；environment.py/editor.py/tools.json定义只读输入环境。DAG/loop控制在../../experiments/codeqa/。

> 2026-12-06现状：manifest.json已经注册30题；下文2题/4题描述属于早期准备历史。30题正文、评分材料、抽样记录和校验值全部保留。当前结果见../../experiments/codeqa/，旧运行已归档，不再按批次展示。

# CodeQA: original tasks and frozen random supplements

Source: `zai-org/LongBench-v2`, Code Repository Understanding / Code repo QA.
The existing local source has all 50 CodeQA records. `manifest.json` records its
SHA-256 and previously recorded upstream revision. Exactly two tasks were selected
by SHA256(`20261205-codeqa-v1:` + id), excluding the one known prior RLM example.
No length, answer, model performance or environment-success filter was used.

| Case | Original ID | Characters | Source length label |
| --- | --- | ---: | --- |
| 01 | 66f57379821e116aacb33b7a | 5,032,159 | long |
| 02 | 66fa788abb02136c067c6d75 | 915,974 | medium |

## Additional random sample: round_02

At the user's request, two further unused tasks were sampled uniformly without
replacement from 47 remaining CodeQA IDs. The previous two tasks and one known RLM
diagnostic were excluded. `sampling/round_02.json` froze the full eligible pool,
selected IDs and random seed 7456807360895285308 before task preparation or model
execution. There was no length, difficulty, answer or outcome filtering.

| Case | Original ID | Characters | Source difficulty / length |
| --- | --- | ---: | --- |
| 03 | 66faa0f5bb02136c067c722c | 2,223,576 | easy / long |
| 04 | 66fa69a4bb02136c067c6b75 | 4,384,240 | hard / long |

`sample_more.py` implements that frozen draw and refuses to repeat it. The original
manifest is retained in `versions/manifest_before_round_02.json`; original task
bytes remain unchanged. `manifest.json` now registers four tasks.
`request_previews_round02/` holds both arms' first requests for cases 03/04.

Each `cases/<case>/public/` contains original `context.txt` and `question.json`
without answers. Context bytes match the UTF-8 encoding of the source field;
there is no truncation, selected excerpt, file reconstruction or pre-summary.
`evaluator_only.json` is outside the mounted public directory and is read only by
the host scorer. The source `answer` uses A/B/C/D without index conversion.

`request_previews/` holds both arms' initial requests with prompt v1;
`request_previews_v2/` holds the refreshed requests after the user-authorized
concrete examples and removal of loop subgoal requirements. Original task data
and existing model run records are unchanged.
`environment_preflight.json` records the immutable Python image and verified
read-only mounts, tools and context hashes. Data preparation makes no model calls.

Preparation: from the context-dag repository root, run
`D:/a/python.exe context_optimization/datasets/codeqa/prepare.py`.
It refuses to overwrite existing tasks. Experiment entry and prompts are in
`../../experiments/codeqa/`; the generic loop is in `../../ordinary_loop/`.
