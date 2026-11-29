"""Summarize non-oracle routing without printing questions or predictions."""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def main():
    rows = [json.loads(line) for line in (HERE / "results/on_demand_evaluation.jsonl").open(encoding="utf-8")]
    assert len(rows) == 32 and len({(r["batch"], r["policy"]) for r in rows}) == 32
    by_batch = {(row["batch"], row["policy"]): row for row in rows}
    for policy in ("broadcast", "oracle_targeted", "on_demand", "monolith"):
        selected = [row for row in rows if row["policy"] == policy]
        tasks = [task for row in selected for task in row["tasks"]]
        print(policy, {"correct": sum(t["correct"] for t in tasks),
                       "shared_correct": sum(t["correct"] for t in tasks if t["needs_shared"]),
                       "local_correct": sum(t["correct"] for t in tasks if not t["needs_shared"]),
                       "errors": sum(bool(t.get("error")) for t in tasks),
                       "tokens": sum(row["tokens"] if "tokens" in row else sum(t["tokens"] for t in row["tasks"])
                                     for row in selected),
                       "calls": sum(row["calls"] if "calls" in row else sum(t["calls"] for t in row["tasks"])
                                    for row in selected)})
    decisions = Counter((task["needs_shared"], task["read_decision"])
                        for row in rows if row["policy"] == "on_demand" for task in row["tasks"])
    print("read_decisions", dict(decisions))
    for opponent in ("broadcast", "oracle_targeted", "monolith"):
        wins = losses = 0
        for batch in range(2, 10):
            adaptive = by_batch[batch, "on_demand"]
            other = by_batch[batch, opponent]
            a = {t["task_id"]: t["correct"] for t in adaptive["tasks"]}
            b = {t["task_id"]: t["correct"] for t in other["tasks"]}
            wins += sum(a[k] > b[k] for k in a)
            losses += sum(a[k] < b[k] for k in a)
        print("paired_on_demand_vs", opponent, {"wins": wins, "losses": losses})


if __name__ == "__main__":
    main()
