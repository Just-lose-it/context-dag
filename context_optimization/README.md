# Context optimization

Current implementation: [general_dag](general_dag/README.md).
`general_dag/runtime.py` contains the General DAG, its prompt, subgoal lifecycle,
automatic summaries and archived-trajectory retrieval. `legacy_runtime.py` retains
the earlier implementation for comparisons.

Experiment inputs, adapters and results: [handoff_study/datasets](handoff_study/datasets/README.md).
Organized by SWE-Gym, MuSiQue, OOLONG and BrowseComp-Plus. Raw data/results remain
local. `handoff_study/general_dag_experiment` holds shared evaluation infrastructure
and historical entry aliases; its `subgoal_runtime.py` is only an import alias.

`swe-gym-selected-20/` contains the previously selected 20 trajectory materials.
