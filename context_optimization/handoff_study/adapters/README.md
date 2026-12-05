# Shared dataset adapters

Dataset-specific preparation, execution and scoring modules live here, with one
package per dataset. Reusable inputs are in `../../datasets/`; experiment outputs
default to `../../_local/runs/handoff_study/<dataset>/<experiment-name>/`.
Historical outputs are preserved under `../../_local/archive/20261206/handoff_experiments/`.

Current entries: `swe_gym.run`, `musique.run`, `oolong.run`, `browsecomp.run` under
`context_optimization.handoff_study.adapters`. Shared dataset prompts are in
`../common/prompts.py`. Shared DAG behavior is in `../../general_dag/runtime.py`.
