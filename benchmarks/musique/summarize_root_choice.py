"""Summarize frozen root-choice evaluation without printing benchmark content."""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def main():
    for group in ("chain_4hop1", "branch_4hop3"):
        path = HERE / "results" / f"root_choice_{group}_evaluation.jsonl"
        rows = [json.loads(line) for line in path.open(encoding="utf-8") if line.strip()]
        assert len(rows) == 6 and len({row["id"] for row in rows}) == 6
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


if __name__ == "__main__":
    main()
