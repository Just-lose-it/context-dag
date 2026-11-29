# Artifact fan-out microbenchmark

`python benchmarks/routing/run.py` exercises the existing fixed `ContextDAG` with a source and several successors. A consumer returns the full artifact only if its task needs it. `push` places the full artifact in every successor inbox; `store` writes it once and only consumers that need it call `read`. All required consumers receive identical content.

| Successors | Actual readers | Artifact chars | `push` consumer exposure | `store` consumer exposure | Store reads |
| ---: | ---: | ---: | ---: | ---: | ---: |
| 8 | 1 | 8,192 | 65,536 | 8,192 | 1 |
| 8 | 4 | 8,192 | 65,536 | 32,768 | 4 |
| 8 | 8 | 8,192 | 65,536 | 65,536 | 8 |
| 2 | 1 | 2,048 | 4,096 | 2,048 | 1 |
| 2 | 2 | 2,048 | 4,096 | 4,096 | 2 |

Exposure is the sum of payload characters in successor inboxes and store read responses. The saved copy in storage, short key references, model tokenization, retrieval latency, and response quality are outside this measure. The result follows the simple relation `push = successors × payload` and `store = actual readers × payload`; it is a mechanism check, not an empirical LLM gain. A store read also adds an action, so when every successor needs the artifact, direct handoff is preferable on this measure.

The fixed executor's plain `push` routes an artifact to *all* outgoing successors. `RoutingDecision("push", targets=...)` now limits direct delivery to named successors. The live experiment below uses both forms.

## Live routing experiment protocol

`live_sample.json` freezes three previously unused answerable MuSiQue four-hop questions as shared-report tasks, plus 21 disjoint first-step questions from previously unused two-hop items as local tasks. Each of three batches has eight consumers: one needs the 20-paragraph shared report, and seven have their own task-specific paragraph. All policies use the same question, report, local passages, `deepseek-flash`, temperature 0, JSON answer format, and 300 output-token cap per consumer. The sample was fixed before model calls.

`python benchmarks/routing/live.py` compares:

- `broadcast`: put the shared report in all eight inboxes.
- `targeted`: directly put it only in the known reader's inbox using `RoutingDecision`.
- `store`: write it to `SharedStore`; the known reader calls `read` once.

The script records each consumer's actual API prompt tokens, total tokens, wall time, exact-match answer score, errors, and store reads. A task's need for the shared report is supplied by the benchmark, so `targeted` and `store` have an oracle reader set. In a deployed workflow the controller would have to infer that set. The store is in process memory and its read does not incur a network or model call. This experiment can measure how avoiding irrelevant context affects actual model usage and answers under these assumptions; it does not establish a general routing policy.

### Frozen 3-batch result

Aggregate with `python benchmarks/routing/summarize_live.py`. There are 24 distinct tasks per policy: three four-hop shared-report questions and 21 local first-step questions. Each report has 7,930–12,808 characters. Each policy made one `deepseek-flash` call per task; there were no API or parsing errors.

| Policy | Correct / 24 | Shared tasks correct / 3 | Prompt tokens | Total tokens | Sequential wall time | Store reads |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Broadcast `push` | 13 | 2 | 58,104 | 58,354 | 12.88 s | 0 |
| Targeted `push` | 13 | 2 | 11,232 | 11,463 | 11.52 s | 0 |
| `store` + read | 12 | 1 | 11,232 | 11,454 | 12.68 s | 3 |

Targeted handoff and shared read both reduced measured prompt tokens by **80.7%** versus broadcast while retaining all task material for the one consumer that needed the report. Their prompt-token totals match exactly. The one-answer score difference between targeted and store occurred on a shared task whose prompt was identical under both policies; repeated `temperature=0` calls can still return different answers. This sample is too small to establish an accuracy or latency difference. Since the reader was known in advance and the store was local memory, targeted handoff used the same model context with no read action. The experiment supports eliminating irrelevant broadcast, while leaving the harder research question—predicting readers when need is uncertain—open.

## Non-oracle on-demand read experiment

`selection_on_demand.json` freezes ten new eight-consumer batches: two diagnostics and eight held-out evaluation batches. Each batch contains one four-hop shared-report question and seven local first-step questions. Every consumer gets a local paragraph; the shared question gets a non-supporting paragraph. The actual shared reader is shuffled among the eight positions. The on-demand policy sees only its question, local paragraph, and shared report titles before deciding whether to read the full report. Four conditions receive the same task contents: broadcast to all consumers, oracle targeted push to the known reader (cost lower bound), non-oracle shared-store read on demand, and one monolithic model call answering all eight tasks with the shared report supplied once. All use `deepseek-flash`; decision and answer calls count in on-demand cost.

| Policy | Correct / 64 | Shared correct / 8 | Local correct / 56 | Calls | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Broadcast | 34 | 5 | 29 | 64 | 161,721 |
| Oracle targeted push | 36 | 5 | 31 | 64 | 31,498 |
| Non-oracle on-demand read | 36 | 5 | 31 | 128 | 54,593 |
| Monolithic eight-task answer | **45** | 4 | **41** | **8** | **28,737** |

On-demand read decisions were correct on all 64 held-out tasks: all eight shared readers read, and all 56 local readers skipped the report. It matched oracle targeted answers exactly and used 66.2% fewer total tokens than broadcast, but decision calls raised its cost 73.3% above the oracle. The monolithic call is the stronger baseline when all eight tasks can be batched at once: it answered nine more tasks correctly than on-demand and used 47.4% fewer tokens. Paired on-demand versus monolith outcomes were two wins and eleven losses. Thus the non-oracle routing mechanism works, but this task setting does **not** establish a system-level advantage over a strong single context. Sequential scheduler timing cannot establish a streaming or parallel-latency claim. The local first-step tasks use benchmark decomposition and one support paragraph to construct the input; this is a controlled workload, not a natural task-arrival distribution.

Reproduce the summary with `python benchmarks/routing/summarize_on_demand.py`. Question text, answers, predictions, and per-task traces stay in Git-ignored result files.

## Fused local answer and read gate: fresh held-out test

`selection_fused.json` freezes 20 further disjoint batches before calls (`4e5291c`): two diagnostics and 18 held-out batches, for 144 held-out tasks. The fused gate asks a consumer to answer from its local passage in one call and to read the shared report only when local evidence is insufficient. A second call answers after a read. The parallel variant executes the same-level consumers concurrently. All six conditions use `deepseek-flash` and the same frozen task content. Reproduce the figures with `python benchmarks/routing/summarize_fused.py`.

| Policy | Correct / 144 | Shared / 18 | Local / 126 | Calls | Total tokens | Sum of batch wall time |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Broadcast to eight consumers | 78 | 4 | 74 | 144 | 397,963 | 89.8 s |
| Oracle targeted push | 84 | 4 | 80 | 144 | 74,343 | 85.3 s |
| Prior non-oracle on-demand | 86 | 4 | 82 | 288 | 145,099 | 161.7 s |
| Fused local answer/read | 99 | 4 | 95 | 181 | 136,074 | 103.3 s |
| Parallel fused | 98 | 4 | 94 | 182 | 137,175 | 25.7 s |
| Strong monolithic eight-task call | **100** | **5** | **95** | **18** | **68,409** | **14.7 s** |

The fused policy read on all 18 shared tasks but also made 19 unnecessary reads on 126 local tasks. It answered 13 more questions than the prior on-demand policy, though this comparison also changes the answer prompt to require a concise entity or phrase and therefore does not isolate the gate. Paired with the monolithic call, fused had six unique wins and seven unique losses. It used almost twice the tokens and more wall time than the monolith. Parallel execution made the fused DAG about four times faster than its sequential version, but did not overtake the monolith. Thus this fresh evaluation does not support a system-level advantage for the fused DAG in a batchable eight-task workload. The large gains over broadcast and oracle targeted are conditional on different prompts and should not be attributed to architecture alone.
