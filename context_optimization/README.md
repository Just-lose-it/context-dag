# Context Sharing Optimization

This directory contains code, configuration, experiment records, and research notes for context sharing optimization.

Working branch: `Context-Optimization`.

Use a separate subdirectory for each experiment as needed to limit its impact on existing workflows.

## General DAG from the design slides

[`general_dag/runtime.py`](general_dag/runtime.py) implements the slide 2 General DAG path. A context that calls `spawn` ends permanently. Each new context has its own prompt and an explicit list of source nodes, independent of its creator. Stages wait for their workers before starting newly created contexts, so a node created by B can declare A, B, and C as its sources and read the finished results of all three.

Workers use a ReAct loop. `read_dag` reads workflow state from `SharedStore`, and `verbose: true` includes the caller's source results. An optional `read_evidence` tool reads from a supplied evidence file. `yield` ends a worker's participation in the current stage. Only new nodes run in the next stage. A worker response without a tool call concludes the task. When no worker concludes and there are no more stages, a separate finalizer answers from the original task and shared results. Optional result fields on `yield` and `spawn` publish the worker's findings. This is a tool-interface convention for passing work through the shared store.

Run from the repository root with the local package available (`$env:PYTHONPATH = 'src'` in PowerShell or `python -m pip install -e .`). The Paratera API key is read from `PARATERA_API_KEY` or prompted for privately. Supply an existing output directory and a new file name to save a trace.

```powershell
python -m context_optimization.general_dag.demo 'Compare the evidence for the two proposals and report the main disagreement.' --evidence evidence.json --trace case-01.json
python -m unittest discover -s context_optimization/general_dag -p 'test_*.py' -v
```

The evidence file maps stable IDs to text. The trace stores the original task, allowed evidence, graph and source snapshot for each node, full model messages and tool schemas, model replies, and tool observations. Match a `handoff` event to that node's `model_call` events to identify the exact context used at the evaluation point. Keep raw traces local if they contain private material.

The [Grand Prix smoke-test evidence](general_dag/cases/hotpotqa_grand_prix_evidence.json) adapts the published HotpotQA example in [Hierarchical Graph Network, Figure 3](https://aclanthology.org/2020.emnlp-main.710.pdf) with additional distractors. It is a local smoke-test case. Use `--trace` with a new path for each capture.
