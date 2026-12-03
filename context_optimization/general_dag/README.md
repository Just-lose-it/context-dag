# General DAG

`runtime.py` is the current implementation, including the worker prompt,
`set_subgoal`, `check_subgoal`, automatic end-of-node summaries, archived
trajectories and `read_trajectory`. `demo.py` uses this implementation directly.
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

`legacy_runtime.py` preserves the pre-memory General DAG for historical comparisons
and frozen adapters. `test_legacy_runtime.py` covers its original semantics.
`test_runtime.py` covers the current memory implementation. `prompt_versions/`
contains historical prompt snapshots; `runtime.py` is authoritative.

HiAgent inspired the subgoal memory organization. Explicit DAG node boundaries,
control tools, completion gates and automatic JSON summaries are local extensions.

Dataset inputs, live-run entries, scoring and results belong to
`../handoff_study/datasets/`, not this implementation directory.

Offline check from repository root:

```text
python -m unittest discover -s context_optimization/general_dag -p "test_*.py" -v
```
