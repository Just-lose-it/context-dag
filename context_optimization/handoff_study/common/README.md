# Shared experiment support

- `paths.py`: independent canonical roots for reusable data, adapter source and experiments.
- `prompts.py`: shared dataset-specific task templates and prompt adaptations.
- `experiments.py`: per-run code snapshots and source hashes.
- `client.py`, `config.json`: provider transport and shared model configuration.
- `io.py`: JSON/hash helpers and controller stop signal.
- `legacy_dag.py`: historical milestone adapter used for comparisons.

General DAG algorithm and memory prompts: `../../general_dag/runtime.py`.
