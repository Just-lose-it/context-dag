"""Concise report text and page layout; experimental prompts remain unchanged."""

PREAMBLE = r'''\documentclass[10pt,a4paper,twocolumn]{article}
\usepackage[margin=18mm,columnsep=7mm]{geometry}
\usepackage[T1]{fontenc}\usepackage[utf8]{inputenc}
\usepackage{newtxtext,newtxmath,microtype,booktabs,tabularx,array,enumitem,xcolor}
\usepackage{listings,needspace}
\usepackage[hidelinks,breaklinks]{hyperref}
\usepackage{fancyhdr}
\pagestyle{fancy}\fancyhf{}\fancyhead[L]{\scriptsize GENERAL DAG VERSUS CONTINUOUS LOOP}
\fancyhead[R]{\scriptsize CODEQA / 30 PAIRED TASKS}\fancyfoot[C]{\thepage}
\setlength{\headheight}{13pt}\setlength{\parindent}{1em}\setlength{\parskip}{2pt}
\setlist[itemize]{leftmargin=*,topsep=3pt,itemsep=2pt,parsep=0pt}
\raggedbottom\emergencystretch=2em
\lstset{basicstyle=\ttfamily\footnotesize,breaklines=true,breakatwhitespace=false,columns=fullflexible,keepspaces=true,showstringspaces=false,frame=single,aboveskip=5pt,belowskip=5pt,rulecolor=\color{black!20}}
\hypersetup{pdftitle={General DAG versus a Continuous ReAct Loop: CodeQA Analysis},pdfsubject={Thirty paired tasks; concise analysis and single-column appendices}}
\title{General DAG versus a Continuous ReAct Loop:\\A CodeQA Analysis}
\author{}\date{}
\begin{document}\maketitle
\begin{abstract}
Across 30 paired CodeQA tasks, both systems answer 19 correctly. General DAG uses 53\% more tokens, with four exclusive successes per method. Trajectory analysis locates weaknesses in evidence interpretation, task boundaries, control overhead and final synthesis. Archived-trajectory retrieval is never used. We identify optimization targets along the execution flow while separating answer correctness from reasoning quality.
\end{abstract}
'''

MAIN = r'''
\section{Dataset and Experimental Design}
\subsection{CodeQA}
CodeQA is the code-repository understanding subset of LongBench v2. Each item supplies a long repository-text context, a question and four choices. Tasks range from locating an API default to tracing a multi-file workflow. The context is a text corpus, not necessarily a runnable project; correct preparation therefore does not guarantee that every requested implementation is present.

We evaluate 30 distinct items from 50 candidates: 16 hard and 14 easy; 18 long, 5 medium and 7 short by source labels. Contexts contain 0.11--16.18 million characters (median 1.94 million). IDs were selected without replacement, excluding a known diagnostic item, without filtering by length, answer or performance. The sample expanded after early exploration, so it is not an independent, preregistered test set.

\begin{center}
\fcolorbox{black!30}{blue!3}{\begin{minipage}{.91\columnwidth}\small
\textbf{CodeQA example: Case 26}\\[3pt]
\textbf{Context excerpt:}\\
\texttt{fig.canvas.draw\_idle()}\\
\texttt{\# Need this if transparent=True, to reset colors.}\\[3pt]
\textbf{Question:} Which function resets colors after saving with \texttt{transparent=True}?\\
\textbf{Choices:} A remove(); B draw\_idle();\\
C reset\_colors(); D clear\_all().\\
\textbf{Key: B.} Both methods locate the explicit call.
\end{minipage}}
\end{center}

\subsection{Shared settings and scoring}
Both arms use DeepSeek-V4.1-Flash, temperature 0, thinking disabled and a 3,072-token output cap. They receive the same unchanged question/context through an isolated Linux environment with network disabled. The answer key is hidden. Shared tools are \texttt{execute\_bash} and \texttt{str\_replace\_editor}; input is read-only and scratch work is permitted.

Each run has a global cap of 64 model calls and 80 environment calls. DAG additionally allows at most 12 nodes and 32 worker turns per node; its summaries and finalizer consume the same global model budget. These equal global caps do not provide equal investigative opportunity.

The primary score uses the final explicit answer letter; strict JSON compliance is reported separately. We retain each canonical run, exclude diagnostic reruns and replaced infrastructure failures, and keep the original DAG budget failure in Case 22. Tokens include retained provider-reported input and output, including repeated context; they are not billing costs.

\subsection{Architectures and primitives}
\textbf{Loop:} One continuous conversation alternates between reasoning and tools until a text-only answer. All previous messages remain available. There are no explicit subgoals, summaries or separate finalizer.

\textbf{General DAG:} A worker declares one subgoal, investigates, then ends through spawn or yield. A separate summarizer archives its findings. Children run in the next stage; when no nodes remain, a finalizer answers using summaries. The active node retains its full interaction; later nodes receive previous-stage summaries. This is HiAgent-inspired memory organization with a custom DAG controller.

\begin{itemize}
\item \textbf{set\_subgoal:} objective, reason and completion condition; one goal per node.
\item \textbf{check\_subgoal:} mandatory after an execution batch; complete=true permits only spawn/yield. It is self-assessment, not an independent judge.
\item \textbf{spawn / yield:} create follow-up nodes / end without children. The ended node never resumes.
\item \textbf{read\_dag():} all nodes' scopes, dependencies and status. \textbf{verbose=true} additionally returns sources-selected summaries, not full trajectories.
\item \textbf{read\_trajectory(id):} one previous-stage node's recorded interaction, appended when requested.
\end{itemize}

Siblings execute serially, using a frozen archive snapshot. A just-finished sibling is not yet retrievable. All prior-stage summaries are injected into each worker, even if not named in sources. The finalizer has no tools and cannot reopen an investigation.

\subsection{Prompts}
Both workers share an illustrative optimizer-selection question. The loop traces configuration parsing and the optimizer factory in one conversation; DAG delegates the two unresolved code paths, then combines them. The example illustrates different workflows without prescribing graph size.

DAG explicitly encourages delegation and bounded subgoals. Loop follows ordinary investigation and does not declare subgoals. Summaries record status, findings, unresolved work and evidence IDs; the finalizer is instructed to answer from them. The canonical requests use one worker-prompt version per arm. Prompts are unchanged; their full texts appear in Appendix B.

\section{Overall Results}
\begin{table}[htbp]\centering\small
\caption{Canonical outcomes and resource use.}\label{tab:overall}
\begin{tabularx}{\columnwidth}{@{}Xrr@{}}\toprule
Metric & DAG & Loop\\\midrule
Choice accuracy & 19/30 & 19/30\\
Concluded runs & 29/30 & 30/30\\
Strict JSON compliance & 29/30 & 2/30\\
Model calls & 593 & 269\\
Environment calls & 332 & 378\\
Input tokens & 4,454,960 & 2,927,153\\
Output tokens & 132,231 & 71,555\\
Total tokens & 4,587,191 & 2,998,708\\
Median tokens / task & 97,762 & 48,345\\\bottomrule
\end{tabularx}\end{table}

The systems are jointly correct on 15 items, jointly incorrect on 7, and each alone correct on 4. Equal 63.3\% accuracy conceals eight divergent outcomes. Loop usually supplies prose or fenced JSON, explaining its low strict compliance; its content accuracy must not be confused with strict-format accuracy.

DAG uses 53.0\% more tokens and 2.20 times as many model calls, despite 12.2\% fewer environment calls. Its token shares are 85.4\% worker, 13.2\% summarizer and 1.4\% finalizer. Worker tokens alone exceed the entire loop by 30.7\%: summaries are only part of the overhead. Repeated inputs dominate both arms (over 97\%).

Nineteen DAG runs spawn 44 children. Every child depends only on root A; none spawns again. The realized graphs are shallow stars or one-child continuations. Split tasks score 13/19 versus 6/11 unsplit, but self-selected splitting prevents causal attribution.

\section{Why the Answers Differ}
\subsection{Both incorrect: seven cases}
The dominant shared weakness is evaluating a claim by related keywords or partial support instead of its exact logical content.
\begin{itemize}
\item \textbf{Relations misread (02, 11):} attention is conflated with geometric alignment; spatial/temporal modifiers are swapped but treated as matching.
\item \textbf{Compound claims weakened (06, 12):} finding email sending substitutes for proving database provenance; missing classification support is dismissed.
\item \textbf{Global constraints lost (24):} DAG checks local configuration existence rather than LoRA-to-vLLM compatibility.
\item \textbf{Ambiguous items (01, 24, 25):} an alternative choice has source support, or the premise is version-dependent. Official scores remain unchanged.
\end{itemize}

These errors often occur after relevant evidence is visible. More retrieval alone would not fix the comparison rule. Case 25 also shows both methods rewriting an option's container-port variable into the host-port variable to make it fit.

\subsection{DAG incorrect, loop correct: four cases}
\begin{itemize}
\item \textbf{13---comparison and synthesis:} PiSSA/DoRA branches use different scaling criteria. A negative LoftQ summary becomes positive in the final answer. Loop compares adjacent implementations consistently.
\item \textbf{16---missing implementation:} DAG ignores incomplete-status warnings. Loop matches the key through wording and remembered behavior, not direct source evidence; this is not a clean retrieval win.
\item \textbf{20---premature closure:} an unsplit DAG wrongly rejects \texttt{.counts.first()} and stops. Loop distinguishes counts-only grouping from the extra columns retained by DataFrame grouping.
\item \textbf{22---effective budget:} DAG exhausts 32 node turns with 16 environment calls and 14 checks. Loop completes with 41 model and 40 environment calls.
\end{itemize}

The mechanisms differ: branch inconsistency, ignored uncertainty, an early local error, and controller-induced budget loss. They should not all be labeled summary information loss.

\subsection{DAG correct, loop incorrect: four cases}
\begin{itemize}
\item \textbf{04---focused contribution:} DAG preserves the narrower source claim; loop prefers a broader architectural description. Root already favors the right answer before spawning.
\item \textbf{10---discriminating subquestion:} focused pose-error versus heterogeneity analysis helps DAG, although its child also makes incorrect absence claims.
\item \textbf{14---source over memory:} DAG retains PMETIS evidence; loop overrides it with an unverified version narrative.
\item \textbf{29---scope ambiguity:} DAG matches the key for one test fixture, but its global claim that K15 is absent is false. Loop chooses another scope without justification.
\end{itemize}

Correct choices do not guarantee sound explanations. Jointly correct Cases 03 and 17 likewise contain workflow or source-coverage caveats. Appendix A separates scored outcomes from rationale quality for every pair.

\section{Orientation and Subgoal Selection}
The controller requires a goal after one initial observation batch, even if that batch only inspects the graph. It enforces early commitment without checking evidence relevance. Nevertheless, a worker can declare a bounded exploration goal and inspect files before deciding its split.
\begin{itemize}
\item \textbf{Evidence:} ten verbose root calls return no source summaries; Case 11 adopts an answer-biased goal; Case 20 closes after one broad execution batch.
\item \textbf{Direction:} distinguish orientation from substantive evidence; use completion conditions that test alternatives rather than confirm a favored answer.
\end{itemize}

\section{Decomposition, Checks, and Budget}
Independent scopes do not ensure comparable predicates or complete coverage. Option-wise branches can overlook shared constraints. Meanwhile, frequent checks consume calls without independently testing truth.
\begin{itemize}
\item \textbf{Coverage:} scaling criteria drift in 13; the global LoRA condition is missed in 24. Define common predicates and invariants before splitting.
\item \textbf{Control cost:} 128 checks and 13 rejected batches across 11 cases. Test milestone checks and clearer permitted actions under matched budgets.
\item \textbf{Continuation:} Case 22 reaches the local cap without handing off. Make remaining budget visible and evaluate timely continuation.
\item \textbf{Graph utility:} 44 root-only children and no grandchildren. Assess useful evidence gained, not spawn count; simple lookups may not need decomposition.
\end{itemize}

Spawn/yield can also end a declared goal without a prior complete=true when no check is pending. Protocol compliance therefore does not certify semantic completion. Serial stages offer no parallel speedup and delay sibling-summary visibility.

\section{Memory and Recovery}
The intended contract---active interaction fully retained, old nodes summarized---is implemented, but recovery remains unused. Full current context is automatic; verbose does not expand old trajectories.
\begin{itemize}
\item \textbf{Redundant access:} 16 graph reads, all at node initialization; five child verbose reads return a summary already injected.
\item \textbf{Unused recovery:} zero read\_trajectory calls. Test explicit triggers for decisive missing evidence or contradictory summaries.
\item \textbf{Memory cost:} all old summaries are injected regardless of sources. Compare source-selected history with the current all-history policy.
\item \textbf{Faithfulness versus use:} 12/16 retain warnings; 13 retains a negative finding; 20 faithfully summarizes an error. Separate compression fidelity from downstream interpretation.
\end{itemize}

Summary validation checks JSON and evidence IDs, not factual correctness. Future memory should preserve claim scope, counterevidence and unresolved conditions, with retrievable source support.

\section{Finalizer and Decision Quality}
The finalizer receives summaries only and cannot investigate conflicts. Incomplete status does not automatically trigger follow-up work. Its small 1.4\% token share still controls every concluded DAG answer.
\begin{itemize}
\item \textbf{13:} reverses the LoftQ finding---a synthesis error, not missing summary information.
\item \textbf{12 and 16:} ignores preserved counterevidence or incompleteness.
\item \textbf{20:} repeats a worker error; no independent verification occurs.
\item \textbf{Direction:} require consistent claim-level support, retain negative evidence, and test bounded escalation when decisive gaps remain.
\end{itemize}

Loop has the complementary risk of replacing evidence with a plausible story or remembered version. Continuous context enables revision but does not guarantee it. Any added verifier or escalation must be charged to the same resource accounting.

\section{Limits and Optimization Priorities}
This study compares complete systems, not decomposition alone: prompts, checks, memory and finalization differ together. Thirty adaptively collected pairs, one trial per arm and a single model cannot establish general superiority or reproducibility. Several items have ambiguous scope or incomplete source coverage. No prompt-example ablation was run, so example overfitting remains unproven.

Priority should follow the diagnosed failures: \textbf{(1)} evidence-based goal boundaries and shared branch criteria; \textbf{(2)} budget-efficient checks and continuation; \textbf{(3)} active recovery and source-selected memory; \textbf{(4)} contradiction-aware finalization. Test these separately on a fixed unseen set, with repeated trials and matched budgets. Report choice accuracy, format compliance, rationale support and failure type separately. The present result is equal scored accuracy at higher DAG cost, with concrete opportunities to improve control and evidence use.
'''

SPLITS = {
1: 'B: horizontal-bar exclusivity; C: categorical counts; D: expansion parameters; E: facet threshold lines.',
3: 'B: loading/integration order; C: doublet detection; D: preprocessing and clustering order.',
4: 'B: stated contributions; C: ConAda and compression implementation.',
6: 'B: frontend; C: authentication and files; D: reset-email provenance; E: deployment ports.',
7: 'B: cutoff, skin and neighbor lists; C: timestep accuracy.',
8: 'B: subject extraction; C: generation; D: stylization.',
10: 'B: pose error versus sensor heterogeneity.',
12: 'B: dataset facts; C: benchmark/task coverage.',
13: 'B: PiSSA scaling; C: DoRA scaling; D: LoftQ scaling.',
14: 'B: PMETIS; C: refinement candidates; D: initial-partitioning candidates.',
15: 'B: compare options against the source extracted by A.',
16: 'B: judge options after A fails to locate the implementation.',
17: 'B: answer using indirect evidence and A\'s incomplete findings.',
18: 'B: compare options against the extracted function.',
19: 'B: simulate allocation using A\'s extracted algorithm.',
23: 'B: block-size default; C: score-modification enum.',
24: 'B: data; C: templates; D: SFT configuration; E: vLLM deployment.',
27: 'B: candidate caches/retries; C: yanked releases; D: reinstall; E: constraints.',
30: 'B: creation inputs; C: assembly/finalization.',
}
