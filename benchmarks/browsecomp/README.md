# BrowseComp-Plus candidate-pool pilot

This is a small controlled test of evidence-conditioned DAG expansion. The official [BrowseComp-Plus dataset](https://huggingface.co/datasets/Tevatron/browsecomp-plus) has a fixed corpus of about 100,000 documents and human-labeled evidence. We initially use each selected query's evidence, gold, and hard-negative documents as a local candidate pool. **This is not the official full-corpus retrieval setting**; constructing the pool with benchmark labels makes retrieval easier. The labels are withheld from the agent and used only for evaluation.

`selection.json` freezes eight hash-selected row offsets at the listed dataset revision before reading query content. Two offsets are diagnostic; six are held out. `download.py` fetches the obfuscated rows from the official Hugging Face dataset server and decrypts them locally using the method in the [dataset card](https://huggingface.co/datasets/Tevatron/browsecomp-plus/blob/main/README.md). Decrypted data, model predictions, and traces are ignored by Git and must not be pasted into public reports, following the benchmark's anti-leakage guidance.

The comparisons share `deepseek-flash`, the same deterministic BM25 index over 200-word overlapping chunks, candidate documents, JSON answer format, a 900-output-token per-call cap, and a 32,000-token observed-usage cap per query. The first two diagnostic queries used a 16,000-token cap; most policies exceeded it before answering, so the cap was raised before touching the held-out queries. The policies are one iterative single context, an initial flat two-lead DAG, and a DAG that checks each first-level finding for a specific unsupported factual question before adding up to two grandchildren. Flat and dynamic reuse the same initial model-generated plan per query; its tokens count once in each arm. The root and children can search chunks and read their full text. The gap check uses the child's finding and cited document IDs, not gold labels.

We report strict normalized answer exact match, evidence and gold-document retrieval recall, actual token use, search/read calls, and whether a new branch retrieved a labeled evidence document absent from the flat DAG's reads. Strict exact match is a local pilot measure, not the benchmark's official LLM judge score. A positive result must improve more than the number of spawned nodes; the controller's extra calls and errors count against it. The current scheduler runs nodes sequentially, so this does not test parallel speedup.

```powershell
python benchmarks/browsecomp/download.py
python benchmarks/browsecomp/run.py --split diagnostic
python benchmarks/browsecomp/run.py --split evaluation
python benchmarks/browsecomp/audit.py
```

## Held-out candidate-pool pilot

The six frozen evaluation queries were run once with the 32,000-token cap. These are local strict exact-match results, **not official BrowseComp-Plus scores**:

| Policy | Exact match | Completed | Total observed tokens | Model calls | Searches | Reads | Child expansions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single context | 4/6 | 5/6 | 67,936 | 34 | 16 | 12 | 0 |
| Flat two-lead DAG | 4/6 | 5/6 | 151,743 | 82 | 32 | 26 | 0 |
| Evidence-gap dynamic DAG | 0/6 | 0/6 | 202,684 | 119 | 46 | 31 | 9 |

The single context had one JSON parse error; the flat DAG had one token-budget error. Every dynamic run exceeded the token budget before producing a final answer. The observed total can pass 32,000 because the client checks usage after each model response, not before it. The dynamic grandchildren read a labeled gold document absent from the flat DAG's reads on two of six questions, but neither run completed. Thus the current controller demonstrates occasional new evidence discovery, not a net answer-quality benefit. A flat DAG answered one question correctly that the single context missed, while the single context answered one that the flat DAG failed on; aggregate exact match was tied and the flat DAG cost more than twice as many tokens.

The diagnostic queries are excluded from this table. At the initial 16,000-token cap most policies failed before answering; increasing the cap to 32,000 was the only protocol change before the six evaluation queries. This small, curated candidate-pool pilot cannot establish statistical superiority or performance on the official full corpus. `audit.py` reports numeric summaries without printing decrypted benchmark content.

## New held-out sample: guarded expansion

`selection_v2.json` freezes eight previously unused offsets by a new SHA-256 ranking before their content was downloaded: two diagnostics and six new evaluation questions. The guarded policy retains the same two-lead plan and evidence-gap check, but permits at most one grandchild per question. It checks observed token usage before expanding and stops unfinished workers when fewer than 9,000 tokens remain, reserving capacity for the finalizer. A diagnostic run confirmed that it could expand and still finish both questions; no thresholds were changed before the six new evaluation questions.

| Policy | Strict exact match | Completed | Total observed tokens | Model calls | Child expansions |
| --- | ---: | ---: | ---: | ---: | ---: |
| Single context | 3/6 | 5/6 | 82,018 | 36 | 0 |
| Flat two-lead DAG | 3/6 | 5/6 | 154,327 | 80 | 0 |
| Guarded dynamic DAG | 3/6 | 6/6 | 151,344 | 85 | 2 |

The guarded policy avoids the six budget failures of the earlier unconstrained dynamic policy on a **different** six-question sample. Its two expansions did not improve exact match over either baseline. On one question, a grandchild read a labeled gold document not read by the flat DAG, but both policies answered that question correctly. The guarded policy forced eight worker stops to preserve finalizer capacity, so its complete-answer rate must not be mistaken for complete evidence collection. The single context again used substantially fewer tokens. The flat policy had one budget failure and the single context one JSON parse error. Because the old and new samples differ, the two tables are not a paired estimate of the guard's effect; the new paired comparison is flat versus guarded within this table.

```powershell
python benchmarks/browsecomp/download.py --selection benchmarks/browsecomp/selection_v2.json
python benchmarks/browsecomp/run.py --split diagnostic --selection benchmarks/browsecomp/selection_v2.json --policies single flat guarded
python benchmarks/browsecomp/run.py --split evaluation --selection benchmarks/browsecomp/selection_v2.json --policies single flat guarded
python benchmarks/browsecomp/audit.py --selection benchmarks/browsecomp/selection_v2.json --policies single flat guarded
```

## Full-corpus conditional mechanism test (in progress)

The full-corpus experiment indexes all 100,195 documents from the pinned official
[corpus](https://huggingface.co/datasets/Tevatron/browsecomp-plus-corpus). It does not put
evidence or hard-negative documents into a query-specific candidate pool. A SQLite FTS5
search returns five documents at most; a read returns a query-focused 200-word window.
Individual searches time out after 20 seconds and ask the agent to use more specific
terms. Searches and reads are capped at eight per policy. All policies share the same
question-only two-lead plan and its token cost, the same `deepseek-flash` model, and
a 64,000-token observed-usage cap. The cap can be exceeded by one response because
usage is known only after the API returns. The single context can search iteratively;
the flat DAG starts two leads; the guarded DAG can add one grandchild when a lead
reports a concrete missing fact. The finalizer receives bounded excerpts of documents
actually read by the workers. Nodes run sequentially, so latency is not a measure of
parallel execution.

`selection_full_screen.json` froze 64 unseen hash-ranked query offsets before content
inspection. A question-only lead plan and three top-five searches (original question
plus two leads) found at least one but not all labeled evidence documents on 13 of
them. `selection_full_eval.json` freezes the first two eligible tasks for diagnostics
and the other 11 for evaluation. Labels were used to select this partial-retrieval
stratum and to score results; they were never supplied to agents. This selection
makes the experiment a **conditional mechanism test**, not an official or representative
BrowseComp-Plus score. Strict normalized exact match is our local answer metric.
Decrypted queries, labels, model traces, and predictions remain in ignored local files.

The two diagnostic tasks confirmed that guarded expansion can create a grandchild and
complete within the 64,000-token cap after repairing occasional malformed model JSON.
All three policies answered both diagnostic tasks incorrectly. An initial held-out run
was interrupted on its fifth task by a slow search; a 20-second per-search bound was
then added, and the 11 tasks were restarted from the beginning under one protocol.
The restarted run completed two paired tasks (each policy 1/2 exact match), then
stopped on the third when the API returned HTTP 402. **No 11-task result is available
yet.** The incomplete third task and the earlier partial run must not be pooled with
the final paired analysis. When API access is restored, the command below resumes and
retries the interrupted task; the audit includes only complete paired records.

```powershell
python benchmarks/browsecomp/build_full_index.py
python benchmarks/browsecomp/run.py --split evaluation --selection benchmarks/browsecomp/selection_full_eval.json --index-mode full --screen-plan-path benchmarks/browsecomp/data/full_screen_plans.jsonl --policies single flat guarded --budget 64000 --output benchmarks/browsecomp/results/evaluation_selection_full_eval_full_b64000_bounded.jsonl
python benchmarks/browsecomp/audit_full.py
```

## Paratera GLM-4-Plus full-corpus replication

The original `deepseek-flash` alias was unavailable at the user-provided Paratera
endpoint, so this is a **separate model run**. The account's model list included
`DeepSeek-V3-250324`, but its chat endpoint reported no active deployment;
`GLM-4-Plus` answered a JSON compatibility probe. The key is read at runtime from
an external file and is never stored in this repository. The same 64 frozen screen
offsets were planned again with GLM-4-Plus. Of 64, ten met the partial-evidence
retrieval criterion and three had planning or search errors. Their order was frozen
in `selection_full_eval_glm4plus.json`: two diagnostics and eight held-out tasks.
This is still a label-conditioned mechanism sample, not a representative or official
benchmark score. Plans were produced by GLM-4-Plus and their observed token counts
were charged equally to all three policies.

The GLM diagnostics exposed early worker termination before any tool use. The final
protocol requires each worker to search and read the returned top-five windows
before yielding; the same minimum grounding rule applies to the single context.
Both diagnostic tasks then completed with nonzero labeled-evidence retrieval in
at least one policy, but no correct answers. This protocol was committed before
running the eight held-out tasks.

One held-out task received Paratera HTTP 400 `invalid_request_error` in all three
policies after their first document read. The following paired table uses the seven
tasks with complete answers. Counting the common API failure as incorrect gives
strict exact match 0/8, 2/8, and 1/8 respectively.

| Policy | Strict exact match | Observed tokens | Mean labeled-evidence recall | Searches | Reads | Grandchild expansions |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Single context | 0/7 | 34,818 | 0.064 | 7 | 7 | 0 |
| Flat two-lead DAG | 2/7 | 112,140 | 0.152 | 18 | 16 | 0 |
| Guarded dynamic DAG | 1/7 | 164,400 | 0.152 | 21 | 21 | 7 |

Flat and guarded both answered one task that single missed; flat alone answered
another. Guarded expanded on every completed task. Its grandchildren read 35
distinct document IDs across the seven tasks, including 13 absent from flat DAG
reads, but **none of those 13 were labeled evidence**. Thus the current gap detector
adds cost without a demonstrated evidence or answer gain in this sample. Flat used
3.22 times the single-context tokens; guarded used 1.47 times flat. The seven-task
sample and one common API failure are too small for a general performance claim.
Do not pool this table with the `deepseek-flash` run because the models, plans, and
selected tasks differ.

```powershell
python benchmarks/browsecomp/screen_full_corpus.py --model GLM-4-Plus --base-url https://llmapi.paratera.com/v1 --api-key-file PATH_TO_KEY --output benchmarks/browsecomp/data/full_screen_plans_glm4plus.jsonl
python benchmarks/browsecomp/freeze_full_eval.py --plans benchmarks/browsecomp/data/full_screen_plans_glm4plus.jsonl --output benchmarks/browsecomp/selection_full_eval_glm4plus.json --model GLM-4-Plus
python benchmarks/browsecomp/run.py --split evaluation --selection benchmarks/browsecomp/selection_full_eval_glm4plus.json --index-mode full --screen-plan-path benchmarks/browsecomp/data/full_screen_plans_glm4plus.jsonl --policies single flat guarded --budget 64000 --model GLM-4-Plus --base-url https://llmapi.paratera.com/v1 --api-key-file PATH_TO_KEY
python benchmarks/browsecomp/audit_full.py --selection benchmarks/browsecomp/selection_full_eval_glm4plus.json --results benchmarks/browsecomp/results/evaluation_selection_full_eval_glm4plus_full_b64000_GLM_4_Plus.jsonl
```

## Fresh selective-expansion evaluation

`selection_selective_screen.json` froze 128 SHA-256-ranked offsets before their
encrypted rows were extracted. It excluded all earlier pilot and full-corpus screen
offsets and locally extracted rows. A new GLM-4-Plus question-only plan and three
top-five full-corpus searches selected 31 tasks with some but not all labeled
evidence initially retrievable; five screen calls failed. The first two eligible
tasks were diagnostics and the remaining 29 were frozen in
`selection_selective_eval.json` **before any policy evaluation**. Gold labels were
used for eligibility and scoring only. The result estimates behavior on this
conditional partial-retrieval stratum, not the official BrowseComp-Plus test set.

The new `selective` policy checks a worker's proposed evidence gap against the
snippets it actually read. A proposed missing question gets one budget-counted
five-document probe search. Documents already read by any worker are removed, and
a candidate must contain at least two terms from the missing question (or all
available terms if fewer than two). A model then classifies the new snippets as
`none`, `direct`, or `bridge`: `none` stops; `direct` reads useful documents in the
current worker; `bridge` may create one grandchild to follow a named entity. The
same global eight-search/eight-read and 64,000 observed-token caps apply to all
policies. The original guarded policy remains unchanged. All nodes execute
sequentially, so this experiment measures answer and token outcomes, not
parallel speedup.

All 29 held-out tasks completed in all four preregistered policy arms:

| Policy | Strict answer match | Total observed tokens | Mean labeled-evidence recall | Grandchild expansions |
| --- | ---: | ---: | ---: | ---: |
| Early-stopping single context | 1/29 | 170,305 | 0.195 | 0 |
| Flat two-lead DAG | 8/29 | 383,591 | 0.260 | 0 |
| Guarded dynamic DAG | 10/29 | 696,996 | 0.357 | 28 |
| Selective controller | 9/29 | 575,438 | 0.332 | 2 |

Guarded answered two tasks that flat missed and lost none that flat answered;
selective answered one that flat missed and lost none. Selective used 17.4% fewer
tokens than guarded but answered one fewer task. It made 53 probe searches, stopped
46 gaps, continued in the current worker on nine, and spawned on two. Its extra
probe searches raised total searches to 113 versus guarded's 86, while its reads
fell to 69 versus 86. Guarded found 14 labeled evidence documents absent from
flat reads across eight tasks. Selective found 11 across seven tasks; only two
of its 11 came from grandchildren, while the other nine came from continued
first-level workers. Both selective grandchild runs answered incorrectly.

One task gives a concrete mechanism example: flat missed, while guarded and
selective answered correctly with two labeled evidence citations and full
labeled-evidence retrieval. Guarded's grandchild retrieved three evidence
documents absent from flat reads. Selective obtained the needed evidence by
continuing in the current worker without spawning and used 21,660 versus
guarded's 23,847 tokens. Guarded's other answer win over flat had no new labeled
evidence from its grandchild and no labeled evidence citation, so that win does
not independently establish the proposed retrieval mechanism.

The early-stopping single context used much less than its allowed budget, so it
is a weak comparator. A **post-hoc** stronger single-context baseline was added
after seeing the 29-task policy results: it reads both initial leads in one
context, can continue searching, and forces an evidence-based answer after five
searches or when less than 22,000 tokens remain. An evidence-answer fallback was
added for invalid empty-query actions; the four previously failed tasks were
rerun and all four remained wrong.
This stronger baseline answered **8/29** with 797,874 tokens. It tied flat on
aggregate answer count, with one answer win and one loss against flat. Guarded
won two and lost none against it; selective won two and lost one. Because the
baseline and fallback were designed after inspecting evaluation behavior, these
comparisons are exploratory and require a fresh frozen sample for confirmation.
Answer differences of one or two questions on 29 label-selected tasks do not
establish general superiority.

```powershell
python benchmarks/browsecomp/extract_pinned_rows.py --selection benchmarks/browsecomp/selection_selective_screen.json
python benchmarks/browsecomp/screen_full_corpus.py --selection benchmarks/browsecomp/selection_selective_screen.json --model GLM-4-Plus --base-url https://llmapi.paratera.com/v1 --api-key-file PATH_TO_KEY --output benchmarks/browsecomp/data/full_screen_plans_selective_glm4plus.jsonl
python benchmarks/browsecomp/freeze_full_eval.py --screen-selection benchmarks/browsecomp/selection_selective_screen.json --plans benchmarks/browsecomp/data/full_screen_plans_selective_glm4plus.jsonl --output benchmarks/browsecomp/selection_selective_eval.json --model GLM-4-Plus
python benchmarks/browsecomp/run.py --split evaluation --selection benchmarks/browsecomp/selection_selective_eval.json --index-mode full --screen-plan-path benchmarks/browsecomp/data/full_screen_plans_selective_glm4plus.jsonl --policies single flat guarded selective --budget 64000 --model GLM-4-Plus --base-url https://llmapi.paratera.com/v1 --api-key-file PATH_TO_KEY --output benchmarks/browsecomp/results/evaluation_selective_v1.jsonl
python benchmarks/browsecomp/audit_selective.py
```
