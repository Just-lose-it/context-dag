"""Build an evidence-based English two-column report; no model calls or run edits."""
from pathlib import Path
import collections
import hashlib
import json
import math
import re
import statistics
import textwrap

HERE = Path(__file__).resolve().parent
RESULTS = HERE.parent / 'results'
DATA = HERE.parents[2] / 'datasets' / 'codeqa'

def read(p):
    return json.loads(p.read_text(encoding='utf-8'))

def tex(s):
    s = str(s).translate(str.maketrans({'’': "'", '‘': "'", '“': '"', '”': '"', '–': '--', '—': '---', '→': ' -> ', '≤': '<=', '≥': '>=', '\u00a0': ' '}))
    replacements = {'\\': r'\textbackslash{}', '&': r'\&', '%': r'\%', '$': r'\$', '#': r'\#', '_': r'\_\allowbreak{}', '{': r'\{', '}': r'\}', '~': r'\textasciitilde{}', '^': r'\textasciicircum{}'}
    return ''.join(replacements.get(c, c) for c in s)

rows = read(RESULTS / 'results.json')
summary = read(RESULTS / 'summary.json')
metrics = read(RESULTS / 'analysis/metrics.json')
manifest = read(RESULTS / 'dataset_manifest.json')
decomp = read(RESULTS / 'analysis/dag_decomposition.json')
pairs = {int(r['case'][:2]): {} for r in rows}
for r in rows:
    pairs[int(r['case'][:2])][r['arm']] = r

TOPICS = ['ggplot2 application scenarios', 'CoBEVT collaborative perception', 'Scanpy single-cell workflow', 'MACP contributions', 'BLIP attention internals', 'Website functionality and provenance', 'Molecular-dynamics accuracy', 'Portrait-to-narrative pipeline', 'Transformers dynamic imports', 'V2X-ViT real-world factors', 'STAR spatial/temporal operations', 'V2V4Real claims and benchmarks', 'PiSSA / DoRA / LoftQ scaling', 'METIS initial partitioning', 'Conda Channel.urls defaults', 'SymPy monotonic-sign behavior', 'Vue API URL prefix', 'numpy.ma apply_along_axis', 'Replica allocation simulation', 'pandas count-matrix construction', 'AndroidWorld index-zero handling', 'MFEM BoomerAMG example counting', 'BlockMask defaults and enum', 'LoRA training and vLLM deployment', 'Android host-port conflict', 'savefig color restoration', 'pip Factory helper behavior', 'Differentiation keyword arguments', 'Complete-graph test scope', 'HYPRE matrix creation and assembly']

# Each diagnosis distinguishes directly observed behavior from an interpretation.
NOTES = {
1: ('Both agents select B, whereas the key is D. The DAG partitions the four options and its count branch finds direct documentation that geom_bar uses stat_count. The loop obtains comparable evidence and prefers B as the more explicit statement.', 'The official mismatch is not sufficient to establish a clean reasoning failure: B has affirmative support. Both agents also infer too much from an example using mult rather than add. The appropriate diagnosis is unresolved option uniqueness and overconfident elimination, not an inability to understand counting bars.'),
2: ('Both select C instead of D after finding FAX attention, BEV prediction and dataset results. The relevant implementation uses STTF, spatial_correction_matrix and warp_affine for geometric alignment; compression is also explicitly implemented.', 'The agents combine nearby concepts into an unsupported causal claim that attention performs spatial alignment. They discount compression as optional or not the main contribution, adding a stronger condition than option D states. More retrieval alone would not repair this predicate error.'),
3: ('Both select the keyed A. The DAG splits loading, doublet handling and downstream clustering; the loop evaluates the workflow in one conversation. Both cite the need to load data first and to construct neighbors before clustering/visualization.', 'This is relative elimination rather than proof that A is an executable recipe: harmony_integrate expects PCA-derived input but A places it before PCA. The loop explicitly recognizes this issue. The keyed success should therefore be separated from full workflow validity.'),
4: ('DAG selects the keyed D; loop selects B. Root A already favors D before delegating contribution-text and implementation checks. The loop reads the contribution text but regards the more elaborate communication description as preferable.', 'DAG preserves the narrower contribution interpretation, whereas the loop overextends component evidence to a broader architectural claim. Since A favored D before spawn, the trajectory does not establish that decomposition caused the win. Some distributed/decentralized wording remains interpretive.'),
5: ('Both select C and locate BertSelfAttention.forward, including Q/K/V projection, attention scores, scaling, softmax and the value multiplication. They distinguish it from the wrapper BertAttention and the feed-forward BertIntermediate.', 'A localized implementation question is answered with direct, discriminating code evidence. DAG does not split; its declaration, checks, summary and finalizer add overhead without an observed accuracy benefit on this item.'),
6: ('Both select D, key C. The DAG separates frontend, authentication/files, reset-email behavior and deployment. Its email branch treats sendMail as sufficient support for C; the loop makes a similar judgment.', 'The compound claim concerns data provenance: the database query returns uuid/password, while the recipient username comes from the request. Function existence does not establish that email was fetched from the database. Port mapping alone also cannot settle public-ingress requirements without deployment assumptions.'),
7: ('Both select the keyed C. DAG separates neighbor/cutoff/skin behavior from timestep behavior. Both inspect neighbor_skin, force_cutoff and integration parameters.', 'The selected letter agrees, but rationale quality is uneven: the DAG final answer also describes B as not improving accuracy while choosing C alone, and the loop asserts that increasing skin reduces accuracy more strongly than the local evidence warrants. Agreement is not a full mechanistic validation.'),
8: ('Both select C. DAG divides extraction, image generation and stylization; loop connects the pipeline within one context. The records identify face segmentation, Joy_caption, Flux generating four images, ReActor and a later SDXL/ControlNet style path.', 'Stage-based investigation fits the question, but DAG consumes much more context and its final explanation emphasizes the early stages more than the loop explanation does. The successful letter is supported by a recognizable pipeline; not every narrative phrase is independently validated.'),
9: ('Both select B. They inspect get_cached_module_file and distinguish check_imports/get_relative_imports from the separately named get_relative_import_files helper.', 'The decisive feature is the exact call site rather than the generic fact that relative dependencies are handled. Both methods preserve this distinction. This is a useful control against the relation-confusion failures in Cases 02 and 11.'),
10: ('DAG selects keyed B; loop selects C. A delegates the pose-error versus sensor-heterogeneity distinction to B. The loop has already observed loc_err_flag and add_loc_noise but continues to interpret infra as sensor heterogeneity.', 'A focused discriminating question plausibly helps the DAG avoid that conflation. However, its child incorrectly claims an absence of wild_setting or explicit noise injection. The correct letter is stronger evidence than the child rationale; the case does not demonstrate uniformly better retrieval.'),
11: ('Both select D, key B. Their first observations include the abstract describing spatial sub-sampling and temporal mixing. D reverses the modifiers, yet both claim a match; the abstract also explicitly motivates a task-agnostic module.', 'Keyword overlap substitutes for relational checking. DAG frames the goal around validating D and its self-check confirms that framing. The failure occurs before summarization and is shared by both architectures.'),
12: ('Both select A, key C. A DAG branch reports no separate classification benchmark and notes tracking limitations. These qualifications survive in the summary, but the finalizer endorses A. The loop also acknowledges missing classification support.', 'Both weaken a conjunctive claim until it fits; the loop additionally treats max_cav=5 as the number of collection vehicles. Missing map-novelty evidence for C warrants dataset review. The observed finalizer problem is disregarded counterevidence, not necessarily compression loss.'),
13: ('DAG selects C, loop keyed A. DAG splits PiSSA, DoRA and LoftQ. PiSSA is judged by dedicated scaling support, DoRA by shared scaling support, and PiSSA code is incompletely inspected. The loop reads adjacent initialization functions and finds Sr /= self.scaling and scaling passed to DoRA.', 'Separate branches apply inconsistent predicates. In addition, the LoftQ summary at call 28 says unsupported, whereas finalizer call 29 reverses it to supported. The negative information was present: this is synthesis inconsistency, not demonstrated summary omission.'),
14: ('DAG selects keyed C, loop A. DAG investigates candidate groups and retains missing-name findings. The loop observes the PMETIS initial-partitioning comment but then invokes an assumed METIS 4.x interpretation from memory.', 'The loop allows unverified version memory to override current evidence. DAG retains useful exclusions, although its interpretation still mixes a driver/file label with a literal function name. Official success is not proof that every naming claim is exact.'),
15: ('Both select A after reading Channel.urls. The actual default is context.subdirs, with platform/noarch behavior, rather than the claimed ./ default. DAG extracts the source in A and delegates option comparison to B.', 'The sequential handoff carries a small, useful source excerpt and the option comparison remains consistent. The loop reaches the same result directly. This illustrates a valid handoff pattern but does not show a token advantage.'),
16: ('DAG selects A, loop keyed C. The preserved source and prepared context match; monotonic_sign occurs zero times. DAG searches repeatedly, then delegates with an unverified behavioral premise. Summaries mark incomplete and a weak explanation, but finalization still gives A.', 'Neither method grounds the requested behavior in its implementation. The loop eventually matches the key using wording and remembered behavior. This is not a clean retrieval win for loop; it exposes missing evidence and the failure to make uncertainty affect control flow.'),
17: ('Both select A from README/manifests and general proxy knowledge. DAG passes from evidence collection to an answer branch; the first summary records missing .env/proxy/router implementation. The loop also states that direct configuration files are absent.', 'The letter matches, but the package dependency and URL shape are indirect evidence. Standard proxy behavior cannot establish an unseen deployment configuration. This jointly correct case is a necessary counterexample to equating official correctness with source-grounded verification.'),
18: ('Both select C after locating the numpy.ma apply_along_axis implementation. The function uses a while loop and manual index incrementing rather than recursion. DAG extracts the function and delegates the option comparison.', 'The disputed mechanism is directly visible. This supports the selected letter under both architectures and shows that an extraction-to-comparison handoff can preserve the decisive implementation detail.'),
19: ('Both select D. DAG separates algorithm extraction from allocation simulation. The loop explains the same two-copy process: first pi1(800), pi2(100), then pi2(600), pi3(300) after the scheduler fallback.', 'A numerical continuation is a reasonable bounded child task. The loop answer describes the exclusion/fallback state more explicitly than the DAG final explanation. Matching arithmetic is evidence for this instance, not a general verification of the scheduler.'),
20: ('DAG selects B, loop keyed C. DAG does not spawn and closes after one broad execution batch; its final account wrongly treats .counts.first() as invalid. Loop inspects pivot, selection and reshape behavior and distinguishes DataFrameGroupBy from the counts-selected path.', 'Premature closure and API semantics drive the DAG error. The summary faithfully preserves the wrong claim. A post hoc minimal pandas check supports the column-shape distinction; that check was not part of either recorded trial. This is not a multi-branch information-loss case.'),
21: ('Both select A. The scroll branch tests if action.index, so zero is falsy and it falls back to a full-screen operation. Click uses an explicit is-not-None test.', 'A short local contrast gives a strong answer. The issue is behavior on an element with index zero, rather than a guarantee that an exception is raised. DAG correctly avoids spawning, but still incurs control and summarization costs.'),
22: ('DAG returns no answer after its fixed 32-turn node limit; loop selects keyed B and lists 22 examples. DAG keeps all counting in A, with 16 environment calls and 14 checks. Its last attempted read is rejected because a check is due. Loop uses 41 model and 40 environment calls.', 'The effective investigative budgets are unequal despite the same global 64-call cap. Counting concatenated examples requires repairing boundaries and deduplication; DAG neither splits nor hands off in time. This is a retained design/budget failure, not a removed transport anomaly. No diagnostic rerun is substituted.'),
23: ('Both select A: BlockMask.from_kv_blocks defaults to _DEFAULT_SPARSE_BLOCK_SIZE and the score enum is _ModificationType.SCORE_MOD. DAG creates separate default-value and enum branches.', 'These are independent facts, so the split is semantically appropriate. The loop retrieves both with fewer calls. A correct decomposition can still be economically unnecessary for a small question.'),
24: ('DAG selects C, loop A, key D. Four DAG branches check data, template, SFT and vLLM options. The deployment branch verifies command/field presence without tracking the LoRA adapter; the SFT branch interprets input/output wording too literally.', 'Local existence checks fail to establish end-to-end applicability under the shared LoRA constraint. The source ties vLLM LoRA use to adapter_name_or_path, supporting a problem with D. It also rejects ranking data in the stated SFT setting, giving loop choice A a substantive basis. Uniqueness requires review.'),
25: ('Both select B, key C. They observe find_free_ports and the host:container mapping. B names docker_port on the container side; DAG paraphrases it as docker_local_port, and loop notices the distinction but still chooses B.', 'The answer option is repaired in reasoning rather than evaluated verbatim. Moreover, the source already searches for an unoccupied host port starting near 6060, so the premise may be version-dependent. The gold remains unchanged, but this is an ambiguous diagnostic of port-fixing ability.'),
26: ('Both select B from the explicit savefig comment that fig.canvas.draw_idle() is needed to reset colors when transparent=True.', 'A precise comment and call provide a low-ambiguity local discriminator. No decomposition is observed; the extra DAG stages do not improve the selected answer here.'),
27: ('Both select A. DAG allocates four helper-method investigations; the loop follows the failed-build cache path directly. Failed links return None with a do-not-retry comment, and the claimed _max_time_retries mechanism is absent.', 'The composite option contains a true two-cache clause and a false retry clause. Both keep the false clause decisive, unlike the conjunction failures in Cases 06 and 12. DAG success does not imply that four branches were required.'),
28: ('Both select B from diff(ctx, f, x, n=1, **options) and its option handling. h, method and direction are recognized, while distractors include positional arguments or option values.', 'The agents distinguish parameter names from values with direct documentation/implementation support. DAG remains a single node; declaration/check overhead is visible even without decomposition.'),
29: ('DAG selects keyed C, loop D. The corpus contains at least three relevant scopes: tests with K5/K10/K15/K20, a fixture with K5/K10/K20, and another test with K5/K10/K15.', 'DAG incorrectly generalizes the fixture to the whole corpus and says K15 is absent; loop chooses another scope as canonical without a question-grounded reason. The task scope is underspecified. This is not a clean DAG success in source-grounded reasoning.'),
30: ('Both select A. DAG splits creation inputs and setup finalization. Both identify HYPRE_SStructMatrixCreate with MPI communicator and SStructGraph, and Assemble as the finalizing collective call.', 'The independent facts survive the handoff and support the same option. Value-setting operations and grid/stencil construction are correctly distinguished from matrix creation/assembly. The loop answers with a substantially smaller interaction.'),
}


from report_content import PREAMBLE, MAIN, SPLITS

def outcome(d,l):
    return 'Both correct' if d['content_correct'] and l['content_correct'] else 'DAG only correct' if d['content_correct'] else 'Loop only correct' if l['content_correct'] else 'Both incorrect'

def build():
    audit={'canonical_pairs':len(pairs),'canonical_runs':len(rows),'new_model_calls':0,'cases':[],'sources':{},'recomputed':{},'worker_prompt_text_hashes':{}}
    chunks=[PREAMBLE,MAIN,r'\par\label{main:end}\clearpage\onecolumn\appendix',r'\section{Paired Case Comparisons}',r'The key and canonical outcomes are unchanged. D/L denote DAG/loop; tokens include input and output. Each case separates the recorded choice from the quality of its supporting reasoning.']
    chunks += [r'\begin{center}\small\begin{tabular}{@{}rllrrrrl@{}}\toprule Case & Key & D / L & D tokens & L tokens & D calls & L calls & Outcome\\\midrule']
    for n,a in pairs.items():
        d,l=a['general_dag'],a['loop']
        chunks.append(f"{n:02d} & {d['expected']} & {d['explicit_answer'] or '--'} / {l['explicit_answer']} & {d['usage']['total_tokens']:,} & {l['usage']['total_tokens']:,} & {d['model_calls']} & {l['model_calls']} & {outcome(d,l)}\\\\")
    chunks.append(r'\bottomrule\end{tabular}\end{center}')
    hashes=collections.defaultdict(set)
    for n,a in pairs.items():
        d,l=a['general_dag'],a['loop'];case=d['case'];q=read(DATA/'cases'/case/'public/question.json');dec=next(x for x in decomp if x['case']==case)
        children=len(dec['nodes'])-1
        chunks += [r'\par\medskip\noindent\begin{minipage}{\textwidth}',r'\subsection{'+f'{n:02d}. {tex(TOPICS[n-1])}'+r'}\label{case:'+f'{n:02d}'+r'}',r'\noindent\textbf{Question.} '+tex(q['question'])]
        for k in 'ABCD':chunks.append(r'\noindent\textbf{'+k+'.} '+tex(q['choice_'+k])+r'\par')
        chunks.append(r'\smallskip\noindent\textbf{Results.} '+tex(f"Key {d['expected']}; DAG {d['explicit_answer'] or 'no answer'}; loop {l['explicit_answer']}. DAG: {d['usage']['total_tokens']:,} tokens, {d['model_calls']} model / {d['environment_calls']} environment calls. Loop: {l['usage']['total_tokens']:,} tokens, {l['model_calls']} model / {l['environment_calls']} environment calls. Token ratio: {d['usage']['total_tokens']/l['usage']['total_tokens']:.2f}."))
        split= 'No spawn; A investigates the task alone.' if n not in SPLITS else 'A delegates to '+str(children)+' child node(s), all sourcing A. '+SPLITS[n]
        chunks.append(r'\noindent\textbf{Decomposition.} '+tex(split))
        chunks.append(r'\noindent\textbf{Observed behavior.} '+tex(NOTES[n][0]))
        chunks.append(r'\noindent\textbf{Assessment.} '+tex(NOTES[n][1]))
        chunks.append(r'\end{minipage}\par\medskip')
        audit['cases'].append({'case':case,'key':d['expected'],'dag_answer':d['explicit_answer'],'loop_answer':l['explicit_answer'],'category':outcome(d,l),'children':children,'decomposition':split})
        for r in (d,l):
            t=read(RESULTS/r['record_directory']/'trajectory.json')
            for req in t['requests']:
                text=req['messages'][0]['content']
                if r['arm']=='loop' or text.startswith('You are a node in a DAG'):hashes[r['arm']].add(hashlib.sha256(text.encode()).hexdigest())
    chunks += [r'\clearpage\section{Original Prompts}',r'The experimental prompt texts are reproduced unchanged. Wrapping below is typographic only.']
    for title,name in [('General DAG worker','dag_worker.txt'),('Continuous-loop worker','loop_worker.txt'),('DAG root task','dag_root.txt'),('Automatic summarizer','dag_summary.txt'),('Finalizer','dag_finalizer.txt')]:
        chunks += [r'\Needspace{8\baselineskip}',r'\subsection{'+title+'}',r'\begin{lstlisting}',(RESULTS/'prompts'/name).read_text(encoding='utf-8'),r'\end{lstlisting}']
    chunks.append(r'\end{document}')
    content='\n\n'.join(chunks)
    assert r'\cite{' not in content and 'thebibliography' not in content
    (HERE/'codeqa_comprehensive_report.tex').write_text(content,encoding='utf-8')
    for arm in ('general_dag','loop'):
        rr=[r for r in rows if r['arm']==arm]
        audit['recomputed'][arm]={'correct':sum(r['content_correct'] for r in rr),'tokens':sum(r['usage']['total_tokens'] for r in rr),'model_calls':sum(r['model_calls'] for r in rr),'environment_calls':sum(r['environment_calls'] for r in rr)}
        assert audit['recomputed'][arm]['correct']==19
        assert audit['recomputed'][arm]['tokens']==summary['aggregate'][arm]['usage']['total_tokens']
    audit['worker_prompt_text_hashes']={k:sorted(v) for k,v in hashes.items()}
    for file in ['results.json','summary.json','protocol.json','dataset_manifest.json','analysis/metrics.json','analysis/error_analysis.json','analysis/dag_decomposition.json']:
        audit['sources'][file]=hashlib.sha256((RESULTS/file).read_bytes()).hexdigest()
    (HERE/'evidence_index.json').write_text(json.dumps(audit,indent=2)+'\n',encoding='utf-8')
    print(json.dumps({'body_words':len(MAIN.split()),'cases':len(pairs),'totals':audit['recomputed']},indent=2))

if __name__=='__main__':build()
