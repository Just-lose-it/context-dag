"""Summarize frozen root-choice evaluation without printing benchmark content."""

import json
import argparse
import csv
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", action="store_true")
    parser.add_argument("--export-csv", type=Path)
    args = parser.parse_args()
    exported = []
    for group in ("chain_4hop1", "branch_4hop3"):
        suffix = "_scale" if args.scale else ""
        path = HERE / "results" / f"root_choice_{group}_evaluation{suffix}.jsonl"
        rows = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
        expected = 20 if args.scale else 6
        assert len(rows) == expected and len({row["id"] for row in rows}) == expected
        print(group, "decisions", dict(Counter(
            str(row["root_choice"].get("spawn_decision")) for row in rows)))
        for row in rows:
            for policy in ("single", "fixed", "root_choice"):
                record = row[policy]
                exported.append({
                    "group": group, "question_id": row["id"], "policy": policy,
                    "answer_em": record.get("answer_em", 0),
                    "support_em": record.get("support_em", 0),
                    "joint_em": record.get("joint_em", 0),
                    "support_recall": record.get("support_recall", ""),
                    "spawn_decision": record.get("spawn_decision", ""),
                    "error": record.get("error", ""),
                    "calls": record.get("calls", 0), "tokens": record.get("tokens", 0),
                })
        for policy in ("single", "fixed", "root_choice"):
            records = [row[policy] for row in rows]
            print(policy, {"joint": sum(record.get("joint_em", 0) for record in records),
                           "answer": sum(record.get("answer_em", 0) for record in records),
                           "support": sum(record.get("support_em", 0) for record in records),
                           "errors": sum(bool(record.get("error")) for record in records),
                           "calls": sum(record.get("calls", 0) for record in records),
                           "tokens": sum(record.get("tokens", 0) for record in records)})
        if args.scale:
            for policy in ("fixed", "root_choice"):
                print("paired_vs_single", policy, {
                    "wins": sum(row[policy].get("joint_em", 0) > row["single"].get("joint_em", 0) for row in rows),
                    "losses": sum(row[policy].get("joint_em", 0) < row["single"].get("joint_em", 0) for row in rows),
                })
            if group == "branch_4hop3":
                print("branch_distinct_prefix", len(rows[:11]), {
                    p: sum(row[p].get("joint_em", 0) for row in rows[:11])
                    for p in ("single", "fixed", "root_choice")})
    if args.export_csv:
        args.export_csv.parent.mkdir(parents=True, exist_ok=True)
        with args.export_csv.open("w", encoding="utf-8", newline="") as handle:
            writer = csv.DictWriter(handle, fieldnames=list(exported[0]))
            writer.writeheader()
            writer.writerows(exported)
        print("exported", args.export_csv, "rows", len(exported))


if __name__ == "__main__":
    main()
