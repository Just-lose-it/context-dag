# MuSiQue answerable dev pilot

This is a second, more explicitly multi-hop check of the same `deepseek-flash` policies. The [MuSiQue dataset](https://github.com/stonybrooknlp/musique) supplies 20 paragraphs and 2–4-hop question decompositions. We use the answerable dev JSONL mirrored at [Hugging Face](https://huggingface.co/datasets/voidful/MuSiQue/tree/main); data and individual predictions stay local and are ignored by Git.

`selection.json` was committed before model calls. It selects the first eight IDs by SHA-256 hash separately from answerable 2-hop and 4-hop dev questions with 20 paragraphs. The script never reads gold answers or support flags to select items. Run with:

```powershell
python benchmarks/musique/run.py --group 2hop
python benchmarks/musique/run.py --group 4hop
python benchmarks/musique/summarize.py
```

All policies have a 12,000-token observed-usage cap per question and `max_tokens=1200` per model call. The single policy reads all 20 paragraphs once; fixed uses two 10-paragraph evidence workers and a final answer call; adaptive sees titles, reads up to five paragraphs per action, and may spawn evidence workers. All use the same model, temperature 0, and non-thinking mode. The cap is checked after each response, so a final call can overshoot. The policies do **not** have equal numbers of model calls, and this is not an official leaderboard submission.

We report answer exact match against the supplied answer and aliases, exact paragraph-support set match, joint exact match, and support recall. Paragraph references use `P<idx> <title>` and `#0` for the whole paragraph. The model sometimes emits a bare title, which is mapped to a paragraph only when that title is unique in the item. Ambiguous titles and invalid sentence indices receive no support credit. `summarize.py` recomputes these scores from saved predictions; stored JSONL scores from the first run used a stricter ID-only parser. These scores are local pilot metrics, not the [official MuSiQue evaluator](https://github.com/stonybrooknlp/musique/blob/main/evaluate_v1.0.py)'s answer/support F1.

| Group | Policy | Answer EM | Support EM | Joint EM | Errors | Calls | Tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| 2-hop (8) | Single | 4 | 3 | 1 | 0 | 8 | 20,888 |
| 2-hop (8) | Fixed | 5 | 1 | 1 | 0 | 24 | 26,589 |
| 2-hop (8) | Adaptive | 4 | 3 | 2 | 2 | 49 | 49,000 |
| 4-hop (8) | Single | 4 | 2 | 2 | 0 | 8 | 22,301 |
| 4-hop (8) | Fixed | 4 | 0 | 0 | 0 | 24 | 30,060 |
| 4-hop (8) | Adaptive | 2 | 1 | 1 | 2 | 65 | 70,267 |

All four adaptive errors are observed-usage budget overruns. The apparent one-item joint gain for adaptive on 2-hop comes with two failures and more than twice the token use; the 4-hop result favors single. No reliable benefit is established. This result suggests the current action protocol and evidence handoff lose information or spend too many calls. MuSiQue tests multi-hop QA, but it does not directly test the original routing question of whether a long intermediate artifact should be sent to a specific successor or placed in shared storage for multiple consumers.

## Multi-level spawn diagnostic protocol

`selection_multilevel.json` freezes eight unused 4hop1 items (chain proxy) and eight unused 4hop3 items (branch proxy), with no reused component question ID within each group. The first two per group are development diagnostics; the remaining six are held-out evaluation. The decomposition labels and gold answers are used only for selection grouping and scoring, never passed to a policy.

`multilevel.py` compares four conditions on the same 20 paragraphs, `deepseek-flash`, temperature 0, JSON output, `max_tokens=1200` per call, and a 24,000-token observed-usage cap per question: single call with all paragraphs; single context with one review call; flat two-lead DAG; and a two-lead DAG whose child may spawn up to two grandchildren when its lead contains distinct facts. Flat and nested DAGs reuse the same model-generated initial two-lead plan per question; each condition's token accounting includes that plan once. The run records answer/support/joint exact match, calls, tokens, document reads, child spawns, and errors. The current scheduler is sequential, so this pilot tests quality and cost, not parallel speedup.

```powershell
python benchmarks/musique/multilevel.py --group chain_4hop1 --start 0 --limit 2
python benchmarks/musique/multilevel.py --group branch_4hop3 --start 0 --limit 2
```

After diagnostics, run `--start 2 --limit 6` for held-out evaluation. This is a limited proxy for the PPT's unknown-graph scenario: the main question and document titles may already expose some decomposition, while true deep research discovers new sources during execution. A positive result would require actual child spawns and improved held-out joint correctness at the same budget; merely creating more nodes does not count.

The first diagnostic version allowed optional nested `spawn` but produced zero child spawns on four development items; one branching item exceeded the initial 16,000-token cap. The second diagnostic version gave an explicit conditional-spawn instruction and raised the common cap to 24,000 for all four policies. These development results remain local.

The second diagnostic version also produced zero child spawns on the same four development items. The third version adds an explicit model call at each first-level child to decide whether its lead contains two independent factual unknowns; a positive decision creates two grandchildren. That call is included in the nested policy's token budget. The first two versions remain development diagnostics; held-out items will use only version three.

On the four third-version development items, nested DAG produced child spawns on three items (two chain, one branch), so the multi-level execution path is exercised. It exceeded the 24,000-token cap on the other branch item. Nested had no joint-correct answer, while flat had one; these development items are diagnostic and do not estimate performance. The split decision also fired on chain items, so it does not yet discriminate branching structure well. No further prompt or threshold tuning will be done on the held-out six items per group.

### Held-out result and interruption

The six held-out 4hop3 branch-proxy items completed. `python benchmarks/musique/summarize_multilevel.py` reproduces the aggregate below. Errors count as failures; one model-generated initial plan lacked the required two branches, affecting both DAG conditions.

| Policy | Answer EM | Support EM | Joint EM | Errors | Child spawns | Model calls | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single call | 3/6 | 1/6 | 1/6 | 0 | 0 | 6 | 15,377 |
| Single plus review | 2/6 | 1/6 | 0/6 | 0 | 0 | 12 | 31,183 |
| Flat two-lead DAG | 3/6 | 1/6 | 0/6 | 1 | 0 | 44 | 36,898 |
| Conditional nested DAG | 4/6 | 2/6 | 2/6 | 1 | 8 | 91 | 83,649 |

The nested policy gained one joint-correct item over the single call, but spent 5.4 times as many tokens and made 91 versus 6 model calls. This six-item result cannot establish a reliable benefit. In the two items where nested was jointly correct, the flat DAG had already read all four gold supporting paragraphs. Nested generated more complete final evidence and, on one item, corrected the answer; the trace therefore does **not** show that a new branch discovered an otherwise unread gold document. The split controller also spawned on both chain development items. Current evidence points to evidence integration and extra sampling as possible explanations, not a demonstrated task-structure-aware expansion rule.

The chain-proxy held-out run was initially interrupted by the DeepSeek API returning `HTTP 402 Payment Required`. After the account state changed, all six items were rerun under the locked policy; the summarizer keeps the latest complete row per ID and excludes the old payment-blocked attempts. The chain-proxy results are:

| Policy | Answer EM | Support EM | Joint EM | Errors | Child spawns | Model calls | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: | ---: |
| Single call | 3/6 | 0/6 | 0/6 | 0 | 0 | 6 | 16,585 |
| Single plus review | 3/6 | 0/6 | 0/6 | 0 | 0 | 12 | 33,534 |
| Flat two-lead DAG | 3/6 | 0/6 | 0/6 | 0 | 0 | 50 | 41,825 |
| Conditional nested DAG | 2/6 | 0/6 | 0/6 | 1 | 7 | 85 | 69,609 |

The one nested error was an observed-usage budget overrun, not a payment failure. The split controller generated grandchildren seven times on chain items yet improved neither joint correctness nor answer EM. Across these 12 held-out items the pattern is consistent with possible benefit on some branching questions and wasted work on chain questions, but the sample is too small and the gain is too expensive to establish a useful task-structure-aware policy.

### Trace audit: did grandchildren find new required evidence?

`python benchmarks/musique/audit_multilevel.py` recomputes document-read coverage from saved `read_docs` events. It ignores requests that the document tool rejected (over five titles or unknown titles). Five of the six branch-proxy evaluation items have completed, paired flat and nested traces; the sixth failed in their shared initial planner.

| Measure across five paired items | Flat DAG | Nested DAG |
| --- | ---: | ---: |
| Gold supporting paragraphs read, out of 20 | 18 | 18 |
| Gold supporting paragraphs cited in final answer, out of 20 | 12 | 17 |
| Joint exact match | 0/5 | 2/5 |

Grandchildren read all 18 gold paragraphs reached by the nested policy; 11 of these were not read by their own first-level parent. **None** was new relative to the flat policy's reads. The nested policy therefore redistributed and repeated evidence work rather than discovering a required document missed by flat DAG. More complete final citation may reflect separate contexts, repeated sampling, different finalizer inputs, or model variability; this audit cannot distinguish those causes. Extra or incorrect final citations still count against support exact match. The high token and call costs in the table above remain part of the result.

## Root spawn decision experiment (prepared; model evaluation pending)

`selection_root_choice.json` freezes eight new, previously unused chain-proxy and eight branch-proxy IDs. The first two in each group are diagnostics; the remaining six are held out. `root_choice.py` compares one-call single, always-spawn fixed DAG, and a root-choice DAG. Fixed and root-choice share the same initial two-lead model plan, counted in both arms. The root-choice node sees the question, document titles, and proposed leads, then returns a boolean `spawn` decision. If false, the root reads all paragraphs and concludes; if true, it spawns the same two workers as fixed DAG. All arms use `deepseek-flash`, a 24,000 observed-token cap, and the same 20 paragraphs. This isolates the initial root decision; grandchildren are disabled.

```powershell
python benchmarks/musique/root_choice.py --group chain_4hop1 --split diagnostic
python benchmarks/musique/root_choice.py --group branch_4hop3 --split diagnostic
python benchmarks/musique/root_choice.py --group chain_4hop1 --split evaluation
python benchmarks/musique/root_choice.py --group branch_4hop3 --split evaluation
```

The first two diagnostic attempts failed before any model response with `SSL: UNEXPECTED_EOF_WHILE_READING`; they were connection failures, not benchmark results. The runner kept those IDs retryable. Local tests verify both root actions. A useful root policy would avoid unnecessary spawns on chain questions while retaining or improving correctness on branch questions; a high spawn rate alone is not a benefit.

### Completed root-decision evaluation

The initial root decision prompt chose `spawn=false` on all four diagnostic items. A revised prompt, which explicitly distinguished independently investigable facts from sequential dependencies, chose `spawn=true` on all four diagnostic items. The second prompt was frozen before the 12 held-out items. A Python TLS handshake issue was resolved with a Windows curl fallback; failed connection attempts produced no model responses and are excluded from scores. The first two diagnostics remained development items.

| Group (6 each) | Policy | Joint EM | Answer EM | Support EM | Errors | Calls | Observed tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Chain proxy | Single | 1 | 4 | 1 | 0 | 6 | 14,707 |
| Chain proxy | Always spawn fixed DAG | 1 | 3 | 2 | 0 | 50 | 40,779 |
| Chain proxy | Root choice | 0 | 2 | 1 | 0 | 59 | 45,629 |
| Branch proxy | Single | 1 | 1 | 1 | 0 | 6 | 16,439 |
| Branch proxy | Always spawn fixed DAG | 0 | 2 | 0 | 1 | 57 | 59,799 |
| Branch proxy | Root choice | 0 | 3 | 0 | 0 | 64 | 66,022 |

The root chose `spawn=true` on **all 12 held-out questions**, including every chain proxy. Thus the policy effectively behaved like always-spawn plus one decision call; output differences between those arms do not demonstrate adaptive routing. It did not improve joint exact match, and it cost more tokens than the fixed DAG in both groups. The one branch fixed error was a token-budget overrun. The decision prompt's reversal from all-false to all-true on diagnostics shows that question-and-title-only classification is prompt-sensitive. The current evidence does not support root-level spawn choice as a successful controller; future work should test a decision after a bounded initial evidence read and compare it with a same-budget single-context continuation.

Run `python benchmarks/musique/summarize_root_choice.py` to reproduce these numeric summaries without exposing question or answer text.

### Scale-up: 20 new questions per group

`selection_root_choice_scale.json` froze 20 additional, previously unused questions per group before model calls. The model, second-version root decision prompt, 24,000-token per-question cap, scoring, and three policies were unchanged. The 20 chain questions have no repeated component question IDs. Only 11 branch questions could be selected without repeated components; the remaining 9 were filled in hash order. Those branch questions are correlated, so 20 rows are not 20 fully independent examples.

| Group (20 each) | Policy | Answer EM | Support EM | Joint EM | Errors | Calls | Observed tokens |
| --- | --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Chain proxy | Single | 10 | 4 | **3** | 0 | 20 | 51,390 |
| Chain proxy | Always spawn fixed DAG | 7 | 4 | 2 | 1 | 158 | 143,103 |
| Chain proxy | Root choice | 7 | 1 | 1 | 0 | 182 | 156,606 |
| Branch proxy | Single | 4 | 4 | **1** | 0 | 20 | 56,261 |
| Branch proxy | Always spawn fixed DAG | 7 | 1 | **1** | 0 | 195 | 219,643 |
| Branch proxy | Root choice | 6 | 2 | 0 | 0 | 206 | 212,943 |

The root chose spawn on 19/20 chain and 19/20 branch questions. It made no distinction between the two groups. On joint correctness relative to the single context, root choice had zero paired wins and two losses in chain, and zero wins and one loss in branch. Fixed DAG had zero wins and one loss in chain, and one win and one loss in branch. In the 11 component-distinct branch questions, joint correctness was single 1, fixed 1, root choice 0. The root decision therefore remains ineffective at this larger pilot scale; answer EM differences in branch questions do not survive the strict support-set requirement. The root-choice strategy used roughly three to four times the single-context token total. This is a negative result for the tested question/title-only policy, not a general impossibility result for adaptive DAGs.

Reproduce numeric summaries with `python benchmarks/musique/summarize_root_choice.py --scale`. Individual questions, answers, and traces remain in Git-ignored results files.

The [per-question numeric score table](root_choice_scale_scores.csv) contains all 40 questions × 3 policies (120 rows): answer EM, exact support-set EM, joint EM, support recall, root spawn decision, error, model calls, and observed tokens. It excludes question text, gold answers, model predictions, and traces. Regenerate it with `python benchmarks/musique/summarize_root_choice.py --scale --export-csv benchmarks/musique/root_choice_scale_scores.csv`.
