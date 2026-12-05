> 2026-12-06整理：唯一正式集合为results/（30题、60次运行）。历次runs与诊断重跑已移入../../_local/archive/20261206/codeqa_runs/；扩容/重跑/合并脚本位于同级codeqa_source/，不是当前入口。第20/22题重跑不替换原正式结果。最新交付物为report/codeqa_report_pdf_style.docx。下文pilot路径保留为历史来源，不表示原路径仍存在。当前新实验入口为experiment.py；见[目录维护手册](../../ORGANIZATION.md)。

# CodeQA: General DAG vs classic loop

The consolidated formal results are in [`results/index.html`](results/index.html):
30 unique CodeQA tasks, one general DAG and one ordinary loop run per task (60
runs total). `results/cases/` contains the records by task, and
`results/trajectories/` contains all 30 complete paired trajectory pages. Diagnostic
reruns and abandoned/replaced attempts are not included in this result set.

Data remain in `../../datasets/codeqa/` (30 prepared tasks), and the generic loop
implementation lives in `../../ordinary_loop/`. `results/results.json` and
`results/summary.json` are the single formal result and aggregate tables;
`results/protocol.json`, `results/prompts/`, and `results/source_snapshot/` preserve
one shared copy of settings, prompts, and execution sources.

## Prompts

The current `../../general_dag/runtime.py` is imported directly. Prompt v1 used its
worker, root, summary and finalizer unchanged; that is the version used by pilot_02.
At the user's subsequent request, v2 replaces only the DAG worker's generic example
with a concrete toy CodeQA delegation example. All DAG text outside the example,
root/summary/finalizer prompts and runtime logic remain unchanged. There is no
adapter prefix or suffix. `prompts/dag_*.txt` are exact current snapshots;
`prompt.lock.json` records string and source hashes. A mismatch aborts execution.

`../../ordinary_loop/worker_prompt.txt` is the specifically requested control:
DAG-specific node assignment, handoff, spawn/yield, archive and retrieval language
is replaced with continuous investigation by one agent. In v2 the loop is not
required to declare a subgoal, choose a bounded phase, state a completion condition
or perform per-batch phase checks. Its concrete example investigates the same toy
optimizer question using ordinary search/read/answer interaction in one context.
Shared evidence and verification requirements are retained or adapted. Its final-answer
requirement mirrors the DAG finalizer. `prompt_comparison.diff` shows every change.
The loop has no summary callback, compaction, sub-model calls or DAG tools.

`prompt_versions/v1/` preserves the previous prompts and lock. The two
`*_v1_to_v2.diff` files show the authorized edits. `pilot_03` is the first paired
run with v2. The lock's zero-run metadata describes the moment v2 was prepared;
the lock itself is retained unchanged for source-hash reproducibility.
Data-side `request_previews/` are v1; `request_previews_v2/` are the refreshed
first requests for both prepared tasks. Existing pilot outputs and source snapshots
are unchanged and must not be interpreted as v2 results.

Both arms receive exactly the same original task string, including original question,
four choices, read-only input paths and final answer JSON format. This task description
is not added to either system prompt. Both have exactly the same execute_bash and
str_replace_editor schemas. Source context is kept as its original concatenated text.

## Isolation and budgets

Each arm starts a new offline non-root container from the same immutable Python
image. Only the selected task's public input folder and the shared editor script are
mounted read-only; no host workspace, evaluator, credential or provider log is mounted.
Scratch files in /testbed are ephemeral. Input bytes are checked inside each container.

`config.json`: DeepSeek-V4.1-Flash, specified Paratera endpoint, temperature 0,
thinking disabled, output cap 3072, global 64 model requests / 80 environment
operations, DAG at most 12 nodes / 32 turns per node, serial execution. DAG summaries
and finalizer count in its global budget. Loop retains its entire conversation.
The seeded arm order is frozen before execution. Policy budgets are not extended.
The checkpoint adapter retries transient transport failures at the pending request,
without replaying completed model calls or repeating effects in the same container.
The narrowly defined short-tool-call/length-flag provider anomaly follows the same
retry rule for both arms. Other policy, turn-budget, and output-limit failures remain
outcomes. See `results/protocol.json` for the exact transport policy.

## Commands (repository root)

```powershell
& D:/a/python.exe context_optimization/dag_loop_comparison/codeqa/experiment.py check
& D:/a/python.exe context_optimization/dag_loop_comparison/codeqa/experiment.py preflight

# PARATERA_API_KEY must be set in this terminal process; never put it in files.
& D:/a/python.exe context_optimization/dag_loop_comparison/codeqa/experiment.py run --cases 01_66f57379821e116aacb33b7a --output context_optimization/dag_loop_comparison/codeqa/runs/pilot_01
```

The output directory must be new. Omit `--cases` to run all registered tasks
(currently 30) once per arm; specify `--cases` for a smaller run. An API credential is read only from the process environment. Usage,
provider-returned model names, raw requests/responses, tool observations, runtime
events, actual prompts, snapshots and independently scored answers are retained.
No proxy or endpoint substitution is performed by this adapter.

## Verification and interpretation

`test_experiment.py` tests exact DAG-prompt preservation, original task isolation,
loop full history, shared task/tools, global budgets and strict answer parsing.
The existing DAG tests are also run. Dataset preflight tests both actual sandboxes.
`runs/offline_smoke_v1/SMOKE_ONLY.json` covers the full two-controller path with
deterministic fake replies; these are not model experiment results.

Final A/B/C/D is compared with the untouched source answer. Invalid final formats,
runtime errors and budget exhaustion are recorded separately and remain unsuccessful
items in the overall denominator. Any earlier planned investigation is not scored as
a final answer. Task accuracy, cost and actual DAG use are reported separately.
One paired task is a diagnostic only and cannot establish superiority.

## First live attempt

`runs/pilot_01/` contains the requested one-task paired attempt. Each arm's first
request returned HTTP 401 / auth_error, with no successful provider response or
usage report. No retries were made. The original attempt records remain unchanged;
`runs/pilot_01/pilot_report.json` classifies both as authentication failures with
no accuracy score. They are not two wrong model answers. A working authorized
credential is required to obtain the requested real-model comparison.

Current scoring explicitly separates provider/authentication failures (unscored)
from model wrong answers, format errors, protocol errors and budget exhaustion.
All runs retain their original source snapshots; new code does not rewrite the
earlier attempt's protocol or raw artifacts.

## Completed live pilot with corrected credential

`runs/pilot_02/` ran the first prepared task once per arm with the user-supplied
corrected credential. All 29 requests explicitly disabled thinking; all 29 provider
responses reported zero reasoning tokens. The actual provider model name was
DeepSeek-V4.1-Flash. No retries, prompt edits or budget extensions were made.

| Arm | Answer | Source answer | Model requests | Environment operations | Total tokens | Seconds |
| --- | --- | --- | ---: | ---: | ---: | ---: |
| Ordinary loop | B inside fenced JSON; whole response failed strict JSON format | D | 18 | 34 | 190,586 | 60.375 |
| General DAG | C | D | 11 | 7 | 55,254 | 30.375 |

Both failed the task. Loop's explicit embedded choice B is noted only as a
diagnostic; the original strict scoring remains unchanged. DAG used one node,
zero spawn calls, one automatic summary and one finalizer. It treated the whole
question as its subgoal, so this run does not demonstrate decomposition. Its
published completion check and summary claimed an achieved subgoal despite the
independent answer being incorrect. Existing prompt and protocol were preserved.

Prompt tokens include repeated conversation inputs. Loop reported 152,448 cached
prompt tokens versus DAG's 9,472; total-token differences do not by themselves
establish billed cost differences. This is one diagnostic pair, not a quality or
efficiency estimate over the dataset. `paired_report.json` and `audit.json` retain
the measurements and checks. No second task was run.

## Prompt v2 live pilot: pilot_03

The same first CodeQA task was run once per arm with exactly the pilot_02 model,
image, task data, execution order, output limit and global budgets. All 24 requests
disabled thinking and all 24 responses reported zero reasoning tokens. No retries,
budget extensions or prompt edits were made during execution.

| Arm | Outcome | Model calls | Environment calls | Input tokens | Output tokens | Total tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: |
| Ordinary loop | Explicit choice B; strict JSON response format failed; source answer D | 9 | 18 | 57,839 | 2,652 | 60,491 |
| General DAG | No final answer: response 15 had finish_reason=length and triggered existing protection | 15 | 9 | 59,675 | 6,046 | 65,721 |

Root A selected decomposition as its subgoal and spawned B/C/D/E, one per original
option A/B/C/D. B completed its option-A investigation; C investigated option B and
marked its subgoal complete. Provider response 15 visibly contained a yield call,
but the provider reported finish_reason=length and 3072 completion tokens, so the
existing controller rejected it before executing that yield. C was not archived,
D/E were not activated, and the finalizer was not reached. There were two completed
summary calls (A and B). Root plus four created children is five graph nodes; the
result's activated-node list is only A/B/C because execution stopped early.

Current DAG consumption exceeds loop by 5,230 tokens (8.65%) despite being an
incomplete run. It is not the cost of a completed DAG answer. Relative to pilot_02,
loop total tokens fell from 190,586 to 60,491; DAG rose from 55,254 to 65,721, with
the old DAG completing without spawn and the new DAG spawning but aborting.
This single diagnostic pair cannot establish a general or causal performance gain.

`runs/pilot_03/complete_trajectory.html` shows both arms' full wire logs, including
the rejected final response. `comparison_audit.json` records config/input/hash
equality, no-thinking checks, created versus activated nodes and scoring details.
All original results, raw responses and source snapshots remain unchanged.

## Additional user-requested DAG-only repeat: pilot_04_dag_only

After the pilot_03 length abort, the user explicitly requested one additional DAG
run. No prompt, code, model, image, data, output limit (3072) or global budget was
changed. Loop was not rerun; the original paired attempt and failed DAG remain.

This run completed: A spawned B/C/D/E; all four children yielded; five automatic
summaries and one finalizer were executed. All 45 provider responses reported zero
reasoning tokens, and none had finish_reason=length. Final answer B differs from
source answer D. Usage was 309,112 input + 10,920 output = 320,032 total tokens;
33 environment operations and 127.407 seconds. The prior loop's 60,491 tokens is
reference only, not a newly executed paired arm; this completed DAG used 5.29x
that total token count. Cache usage is separately recorded and token ratios are
not billed-cost ratios.

The execution path can complete unchanged, but that does not establish that its
task decomposition or answer quality is reliable. `runs/pilot_04_dag_only/` contains
the full 45-call viewer, raw wire logs, result, source snapshots and `audit.json`.

## Second prepared task: pilot_05_case02

The user requested one execution per arm on 02_66fa788abb02136c067c6d75, with the
same v2 prompts, code, image, model, budgets and thinking disabled. Loop completed
in 5 calls / 5 environment operations, explicitly choosing C, with 20,265 input +
808 output = 21,073 tokens and 12.594 seconds. Its explanatory prefix failed the
unchanged strict JSON parser; the explicit C also differs from source answer D.

The first DAG connection failed with SSL UNEXPECTED_EOF_WHILE_READING before any
provider response or tool operation. This is unscored infrastructure failure, not
a model wrong answer. Its request and failure remain in pilot_05_case02. One
separate connection restart in pilot_05_case02_dag_connection_repeat completed the
DAG run without changing any execution settings; loop was not rerun.

DAG selected C in valid JSON, also differing from source D. It used one active node
A, no spawn, one automatic summary and one finalizer: 9 model calls, 6 environment
operations, 50,863 input + 1,736 output = 52,599 tokens, and 24.265 seconds. The root
declared determining the correct option to be a bounded evidence-gathering subgoal.
The completed DAG consumed 2.50x the loop's total tokens.

All 14 successful responses reported zero reasoning tokens; prompt, source, image,
config and data hashes match the preceding v2 experiment. Each arm has a complete
HTML wire-log viewer, including the first request with no response. The combined
`runs/pilot_05_case02_comparison/index.html` and `comparison.json` retain the
comparison and distinguish the infrastructure restart from model execution.

## Two additional random tasks: pilot_06_random_two

Two new tasks were drawn uniformly without replacement from 47 unused CodeQA IDs
with seed 7456807360895285308. The selection was frozen before model calls; no
answer, difficulty, length or outcome filter was used. Prompt, runtime, model,
image and budgets match the preceding v2 run. All four trials completed with no
connection failure, truncation or retry. All 76 responses reported zero reasoning
tokens and all requests explicitly disabled thinking.

| Task | Arm | Explicit final choice | Source answer | Format valid | Calls | Spawn / children | Total tokens |
| --- | --- | --- | --- | --- | ---: | --- | ---: |
| 03_66faa0f5bb02136c067c722c | loop | A | A | no | 9 | 0 / 0 | 109,212 |
| 03_66faa0f5bb02136c067c722c | DAG | A | A | yes | 30 | 1 / 3 | 246,938 |
| 04_66fa69a4bb02136c067c6b75 | loop | B | D | no | 11 | 0 / 0 | 199,942 |
| 04_66fa69a4bb02136c067c6b75 | DAG | D | D | yes | 26 | 1 / 2 | 337,569 |

By explicit answer letter, DAG matches 2/2 and loop 1/2. Both loop replies have
explanatory prose before fenced JSON; the original strict whole-response parser
rejects that format. Original result.json files and scores are unchanged. A
separate diagnostic extracts a unique fenced answer to distinguish answer choice
from format compliance; the strict original score remains DAG 2/2 and loop 0/2.

Total tokens: DAG 584,507 vs loop 309,154 (1.89x). This is a two-task diagnostic,
not statistical evidence of superiority or a billed-cost comparison. The run's
`comparison.html` and `answer_comparison.json` separate both scoring views;
`complete_trajectory.html` includes all four trials and all 76 wire responses.
