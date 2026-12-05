# SWE-Gym execution variants

Shared execution and scoring adapters; each run's code snapshot and trajectory
belong in `../../../experiments/swe_gym/<experiment-name>/`.
Reusable inputs live in `../../../../datasets/swe_gym/`.
Current algorithm: `../../../../general_dag/runtime.py`.
Current entries: `driver`, `subgoal_run`, `supervised_run`; other runners retain
historical comparison variants. Prepare new releases after source changes.
