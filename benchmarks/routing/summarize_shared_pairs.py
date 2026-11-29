"""Reproduce exact-match, token-F1, cost, and paired grouped-context results."""

import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks.hotpotqa.run import normalize

HERE = Path(__file__).parent
DATA = HERE.parent / "musique/data/musique_ans_v1.0_dev.jsonl"
POLICIES = ("monolith_8", "monolith_grouped_order", "crossed_pairs", "shared_pairs", "isolated_8")
SAMPLES = {
    "four_hop_first": "shared_pairs_evaluation.jsonl",
    "four_hop_replication": "shared_pairs_evaluation_selection_shared_pairs_replication.jsonl",
    "three_hop_branch": "shared_pairs_evaluation_selection_shared_pairs_branch.jsonl",
}


def token_f1(prediction, gold):
    left, right = normalize(str(prediction)).split(), normalize(str(gold)).split()
    if not left or not right:
        return float(left == right)
    common = sum((Counter(left) & Counter(right)).values())
    return 2 * common / (len(left) + len(right))


def score(task, lookup):
    item = lookup[task["task_id"].split(":")[0]]
    gold = ([item["answer"], *item["answer_aliases"]] if task["kind"] == "full"
            else [item["question_decomposition"][0]["answer"]])
    return max(token_f1(task["prediction"], answer) for answer in gold)


def summarize(rows, lookup):
    by = {(row["batch"], row["policy"]): row for row in rows}
    batches = sorted({row["batch"] for row in rows})
    for policy in POLICIES:
        chosen = [by[batch, policy] for batch in batches]
        tasks = [task for row in chosen for task in row["tasks"]]
        print(policy, {"answer_em": sum(task["correct"] for task in tasks),
                       "mean_token_f1": round(sum(score(task, lookup) for task in tasks) / len(tasks), 4),
                       "tokens": sum(row["tokens"] for row in chosen),
                       "seconds": round(sum(row["elapsed_seconds"] for row in chosen), 3),
                       "calls": sum(row["calls"] for row in chosen),
                       "errors": sum(bool(task["error"]) for task in tasks)})
    for opponent in ("monolith_8", "monolith_grouped_order", "crossed_pairs", "isolated_8"):
        gains, wins, losses = [], 0, 0
        for batch in batches:
            adaptive = by[batch, "shared_pairs"]["tasks"]
            other = by[batch, opponent]["tasks"]
            gains.append(sum(score(a, lookup) - score(b, lookup)
                             for a, b in zip(adaptive, other)) / len(adaptive))
            wins += sum(a["correct"] > b["correct"] for a, b in zip(adaptive, other))
            losses += sum(a["correct"] < b["correct"] for a, b in zip(adaptive, other))
        print("shared_pairs_vs", opponent, {"strict_em_wins": wins, "strict_em_losses": losses,
              "mean_token_f1_gain": round(sum(gains) / len(gains), 4)})


def bootstrap_chain(rows_by_sample, lookup):
    gains = []
    for name in ("four_hop_first", "four_hop_replication"):
        rows = rows_by_sample[name]
        by = {(row["batch"], row["policy"]): row for row in rows}
        for batch in sorted({row["batch"] for row in rows}):
            a = by[batch, "shared_pairs"]["tasks"]
            b = by[batch, "monolith_grouped_order"]["tasks"]
            gains.append(sum(score(x, lookup) - score(y, lookup)
                             for x, y in zip(a, b)) / 8)
    rng = random.Random(42)
    samples = sorted(sum(rng.choices(gains, k=len(gains))) / len(gains) for _ in range(20_000))
    print("four_hop_pooled_grouped_monolith_batch_bootstrap",
          {"batches": len(gains), "mean_token_f1_gain": round(sum(gains) / len(gains), 4),
           "percentile_95_interval": [round(samples[500], 4), round(samples[19500], 4)]})


def main():
    rows_by_sample = {name: [json.loads(line) for line in (HERE / "results" / filename).open(encoding="utf-8")]
                      for name, filename in SAMPLES.items()}
    ids = {task["task_id"].split(":")[0] for rows in rows_by_sample.values()
           for row in rows for task in row["tasks"]}
    lookup = {item["id"]: item for line in DATA.open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    export = HERE / "shared_pairs_scores.csv"
    with export.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=("sample", "batch", "policy", "answer_em",
                            "mean_token_f1", "tokens", "seconds", "calls", "errors"))
        writer.writeheader()
        for name, rows in rows_by_sample.items():
            for row in rows:
                tasks = row["tasks"]
                writer.writerow({"sample": name, "batch": row["batch"], "policy": row["policy"],
                                 "answer_em": sum(task["correct"] for task in tasks),
                                 "mean_token_f1": f"{sum(score(task, lookup) for task in tasks) / len(tasks):.6f}",
                                 "tokens": row["tokens"], "seconds": row["elapsed_seconds"],
                                 "calls": row["calls"],
                                 "errors": sum(bool(task["error"]) for task in tasks)})
    for name, rows in rows_by_sample.items():
        print(name)
        summarize(rows, lookup)
    bootstrap_chain(rows_by_sample, lookup)


if __name__ == "__main__":
    main()
