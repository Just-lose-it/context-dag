# General DAG

`runtime.py` is the current implementation, including the worker prompt,
`set_subgoal`, `check_subgoal`, automatic end-of-node summaries, archived
trajectories and `read_dag`. `demo.py` uses this implementation directly.
There is no separate active implementation in the handoff experiment directory.

`build(environment_tools, execute)` binds task tools and returns a configured
runtime. `run(task, complete, evidence=...)` is the generic evidence-reading entry.
The injected model callback handles worker, summary and finalizer requests; all
three must be counted toward the caller's request budget.

The initial observation batch precedes declaration of one bounded subgoal. Every
execution batch is followed by a completion decision. Once complete, the node can
only spawn successors or yield. Invalid-state tool calls receive an error without
execution. Summaries are generated automatically from the recorded trajectory;
their observation IDs are checked, but factual correctness and semantic scope are
not automatically established. Coding/research adapters can supervise these.

Ended nodes publish compact subgoal summaries. Active nodes retain full interaction
and may expand previous-stage trajectories. Nodes execute serially behind stage
barriers; independent scopes do not imply actual parallel execution. `sources`
contains existing node IDs, never evidence IDs or future sibling IDs.

`spawn` children contain only `assigned_scope` and `sources`; the runtime assigns
IDs in creation order (`A` is the root, followed by `B` ... `Z`, `AA`, ...).
Worker and finalizer spawns share the same sequence. Read the returned `created`
IDs and `nodes` metadata instead of predicting labels. The complete batch is
validated before any nodes or labels are allocated; rejected requests consume no
labels. Model-selected child `id` fields are rejected. Spawn trace events retain
the original `request_arguments` and the assigned IDs in `arguments.nodes`.

`read_dag()` returns graph metadata and every available archived summary.
`read_dag(node_ids=[...])` selects archived nodes and returns their summaries and
own recorded interactions. `read_dag(verbose=True)` expands all available archives;
combining both arguments expands only the selected nodes. Workers can retrieve
only previous-stage archives, including nodes outside their `sources` list.

When an expanded node previously retrieved another node through `read_dag`,
that historical tool result keeps its summaries, metadata and observation ID,
but replaces nested `trajectories` with `trajectory_refs` (node IDs). For example,
expanding B after B read A returns B's interactions with a reference to A;
`read_dag(node_ids=["A"])` still retrieves A's own recorded interactions.
Raw archives are preserved. This applies to workers and the finalizer and does
not prevent explicitly reading the same node again across calls.

The finalizer starts with all archived summaries and can use `read_dag` or
`spawn`. Focused follow-up nodes investigate unresolved evidence or corrections;
a new finalizer round then receives updated summaries and prior follow-up
requests. The finalizer cannot execute environment tools directly. Its normal
turn limit (`max_turns`, default 32) is shared across review rounds.

The runtime enforces one task-wide model-call budget (`max_model_calls`, default
64) covering workers, summaries, reviews, recovery and closing calls. Ordinary
nodes have at most `worker_turn_limit` normal turns (default 30), additionally
bounded by `max_turns`. At a local turn limit, one no-tool closing call is
attempted within the remaining global budget. A worker is then summarized and
archived; a finalizer closing answer ends the task. Exhausting the global budget
can still prevent an answer.

Malformed tool calls and execution errors return JSON feedback without replaying
invalid control actions. Empty argument strings are accepted only for tools whose
schemas declare no parameters. Invalid summaries receive validation feedback.
Callbacks may mark a length-limited message with `_truncated=True`: incomplete
JSON calls are not executed, incomplete final text is continued, and a complete
unambiguous answer/evidence JSON object may finish. `response_utils.py` provides
that extraction without reference answers. No transport retries are added here.

`legacy_runtime.py` preserves the pre-memory General DAG for historical comparisons
and frozen adapters. `test_legacy_runtime.py` covers its original semantics.
`test_runtime.py` covers the current memory implementation. Historical prompt snapshots are archived under
`../_local/archive/20261206/general_dag_prompt_versions/`; `runtime.py` is authoritative.

HiAgent inspired the subgoal memory organization. Explicit DAG node boundaries,
control tools, completion gates and automatic JSON summaries are local extensions.

Dataset inputs, environment tools and independent scoring belong to `../datasets/`.
Method comparisons, budgets and controllers belong to `../experiments/`; run
outputs belong to local experiment directories. This implementation directory
does not contain experiment outputs.

Offline check from repository root:

```text
python -m unittest discover -s context_optimization/general_dag -p "test_*.py" -v
```

Early cases and traces are archived at `../_local/archive/20261206/general_dag_cases/`.
The selected six-case handoff study is `../_local/summary_handoff/`, separate from this online memory runtime.
