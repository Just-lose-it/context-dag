# Handoff experiment datasets

The algorithm and prompt live in `context_optimization/general_dag/runtime.py`.
This directory contains dataset adapters and local inputs/results only.

| Dataset | Entry | Local artifacts |
| --- | --- | --- |
| SWE-Gym | `swe_gym/run.py` | `prepared/`, `environment_readiness/`, `versions/`, `releases/`, `offline_validation/`, `runs/` |
| MuSiQue | `musique/run.py`, `musique/original.py` | `data/`, `runs/` |
| OOLONG (RLM sample) | `oolong/run.py` | `samples/`, `runs/` |
| BrowseComp-Plus | Earlier adapter in `general_dag_experiment/browse_run.py` | `runs/` |

Model requests, responses, provider usage, review decisions and scores stay in each
dataset's `runs/`. Failed and interrupted attempts are retained as diagnostic
records, not silently removed or scored as completed runs. `.review` directories
contain execution approvals/stops. Data, raw runs and frozen local inputs are
ignored by Git; there are no credentials in committed source.

MuSiQue uses the original benchmark selection and score functions; no gold answer,
support flag or decomposition is passed to the model. The current item is a reused
development diagnostic, not a held-out evaluation. Its data download and original
benchmark remain accessible through `benchmarks/musique/data` as a compatibility
junction to `datasets/musique/data`.

OOLONG retains the saved RLM sample as a local input snapshot; the original `rlm/`
reproduction directory is unchanged. Earlier result files remain immutable records
and can contain historical absolute paths.

For frozen SWE-Gym material, the old `handoff_study/{prepared,runs,versions,
environment_readiness}` and experiment `releases/`, `offline_validation/` paths are
compatibility junctions, not duplicate datasets. `migration_manifest.json` records
the moved locations. Do not recursively traverse compatibility junctions when
counting disk use or backing up datasets.

Example module entries (require local inputs; live entries make paid API calls):

```text
python -m context_optimization.handoff_study.datasets.swe_gym.run --case monai --release context_optimization/handoff_study/datasets/swe_gym/releases/20261203-v1-layout --output context_optimization/handoff_study/datasets/swe_gym/runs/NEW_NAME --key-stdin
python -m context_optimization.handoff_study.datasets.musique.run --output context_optimization/handoff_study/datasets/musique/runs/NEW_NAME
python -m context_optimization.handoff_study.datasets.oolong.run
```

Earlier entry module names forward to these adapters where migrated. The remaining
`general_dag_experiment` scripts are evaluation infrastructure or historical
variants; they do not define the current algorithm.

`20261203-v1-layout` preserves the old release inputs and scoring hashes while referencing the relocated legacy baseline. The original release remains unchanged and correctly rejects the newly modified runtime file.
