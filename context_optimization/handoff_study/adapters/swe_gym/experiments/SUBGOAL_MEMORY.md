# Subgoal memory DAG

`../../../../general_dag/runtime.py` is the current General DAG implementation.
The shared runtime keeps each active
node's complete interaction, archives ended nodes as subgoal/observation summaries,
and provides `read_trajectory` to expand an archived interaction. This is inspired
by HiAgent memory organization; DAG scheduling and explicit control tools are local
extensions, not a reproduction of the original HiAgent implementation.

After an initial observation batch, a node must declare one objective using
`set_subgoal`. After environment execution, `check_subgoal` evaluates the original
completion condition. Once complete, only `spawn` or `yield` is allowed. Invalid
state actions are rejected without execution and consume the existing turn budget.
The runtime does not automatically verify the semantic scope or truth of a model's
completion decision.

Ending a node automatically requests a structured summary using its trajectory.
These calls share the global request budget and are separately counted. Observation
references are validated, but citation existence does not establish factual accuracy.
Sequential children may select their own next objective; branch assignments use
bounded scopes. `sources` contains existing node IDs, not document/block IDs or
future siblings. The finalizer sees archived summaries. Nodes run serially with a
stage barrier; no parallel speedup is claimed.

## Entries

- `supervised_run.py`: Pydantic or MONAI, with review files gating every response.
- `musique_run.py`: the fixed development 4hop3 item, local paragraph tools and
  existing answer/support EM scoring. No gold labels are supplied to the model.
- `oolong_subgoal_run.py`: the previously saved RLM OOLONG example, eight block reads.
- `musique_original_run.py`: original nested MuSiQue policy for comparison; transport
  only is adapted to the configured provider.

Existing native/diagnostic scripts are retained as earlier experiment variants.
`../../general_dag/prompt_versions/` preserves requested prompt snapshots; current source is authoritative.
Prepared inputs, frozen releases, Docker images, datasets and raw results remain
local and are not included in this commit. Refer to the original README for the
legacy preparation/scoring workflow; its original offline-only description does
not apply to the newer live entries. Live entries read credentials from process
environment or hidden input and make paid requests only when explicitly launched.

## Offline checks

Run `tests/test_subgoal_memory.py`, `tests/test_handoff_native_adapter.py`,
`tests/test_musique_score.py`, and the original General DAG runtime tests.

Pydantic and MONAI previously completed under protocol-assisted delegation and
passed their independent scorers. This is not evidence of prompt-only spontaneous
branch discovery. MuSiQue runs were stopped during broad root assignments; OOLONG
proposed a split but used invalid source IDs and was stopped before child creation.
These are diagnostic runs, not held-out estimates of generalization or efficiency.
