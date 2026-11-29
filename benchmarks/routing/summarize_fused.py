"""Summarize the frozen fused-policy held-out evaluation."""

import json
from collections import Counter
from pathlib import Path

path = Path(__file__).parent / "results/on_demand_evaluation_selection_fused.jsonl"
rows = [json.loads(line) for line in path.open(encoding="utf-8")]
policies = ("broadcast", "oracle_targeted", "on_demand", "fused_on_demand",
            "parallel_fused_on_demand", "monolith")
assert len(rows) == 18 * len(policies)
by_key = {(row["batch"], row["policy"]): row for row in rows}
assert len(by_key) == len(rows)

for policy in policies:
    selected = [by_key[batch, policy] for batch in range(2, 20)]
    tasks = [task for row in selected for task in row["tasks"]]
    counts = Counter((task["needs_shared"], task.get("read_decision")) for task in tasks)
    print(policy, {
        "correct": sum(task["correct"] for task in tasks),
        "shared_correct": sum(task["correct"] for task in tasks if task["needs_shared"]),
        "local_correct": sum(task["correct"] for task in tasks if not task["needs_shared"]),
        "tokens": sum(row.get("tokens", sum(task.get("tokens", 0) for task in row["tasks"]))
                      for row in selected),
        "wall_seconds": round(sum(row["elapsed_seconds"] for row in selected), 3),
        "calls": sum(row.get("calls", sum(task.get("calls", 0) for task in row["tasks"]))
                     for row in selected),
        "reads": sum(row.get("reads", 0) for row in selected),
        "read_confusion": {str(key): value for key, value in counts.items()}
            if "demand" in policy else None,
        "errors": sum(bool(task.get("error")) for task in tasks),
    })

for opponent in ("broadcast", "oracle_targeted", "on_demand", "monolith"):
    wins = losses = 0
    for batch in range(2, 20):
        a = {task["task_id"]: task["correct"] for task in by_key[batch, "fused_on_demand"]["tasks"]}
        b = {task["task_id"]: task["correct"] for task in by_key[batch, opponent]["tasks"]}
        assert a.keys() == b.keys()
        wins += sum(a[key] > b[key] for key in a)
        losses += sum(a[key] < b[key] for key in a)
    print("fused_vs", opponent, {"wins": wins, "losses": losses})
