"""Summarize frozen root-choice evaluation without printing benchmark content."""

import json
import argparse
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--scale", action="store_true")
    args = parser.parse_args()
    for group in ("chain_4hop1", "branch_4hop3"):
        suffix = "_scale" if args.scale else ""
        path = HERE / "results" / f"root_choice_{group}_evaluation{suffix}.jsonl"
        rows = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
        expected = 20 if args.scale else 6
        assert len(rows) == expected and len({row["id"] for row in rows}) == expected
        print(group, "decisions", dict(Counter(
            str(row["root_choice"].get("spawn_decision")) for row in rows)))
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


if __name__ == "__main__":
    main()
