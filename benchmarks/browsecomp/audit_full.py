"""Aggregate complete paired full-corpus runs without exposing benchmark text."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).parent
POLICIES = ("single", "flat", "guarded")


def paired_records(path, expected):
    latest = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["offset"] in expected:
            latest[record["offset"]] = record
    complete = [latest[offset] for offset in expected if offset in latest and
                all("answer_em" in latest[offset].get(policy, {}) for policy in POLICIES)]
    return complete, len(latest)


def summarize(records):
    print("complete_paired", len(records))
    for policy in POLICIES:
        arm = [record[policy] for record in records]
        n = len(arm)
        print(policy, "answer_em", f"{sum(row['answer_em'] for row in arm)}/{n}",
              "tokens", sum(row["tokens"] for row in arm),
              "searches", sum(row["tool_calls"]["search"] for row in arm),
              "reads", sum(row["tool_calls"]["read"] for row in arm),
              "timeouts", sum(row["tool_calls"].get("search_timeouts", 0) for row in arm),
              "spawns", sum(row["tool_calls"]["spawn"] for row in arm),
              "mean_evidence_recall", round(sum(row["evidence_recall"] for row in arm) / n, 3) if n else 0,
              "mean_gold_recall", round(sum(row["gold_recall"] for row in arm) / n, 3) if n else 0)
    if records:
        print("guarded_only_correct", sum(record["guarded"]["answer_em"] and
                                          not record["single"]["answer_em"] and
                                          not record["flat"]["answer_em"] for record in records))
        print("guarded_recall_gt_flat", sum(record["guarded"]["evidence_recall"] >
                                            record["flat"]["evidence_recall"] for record in records))
        gap_docs = new_docs = new_evidence = 0
        for record in records:
            label_path = HERE / "data" / f"row_{record['offset']}.json"
            if not label_path.exists():
                continue
            labels = json.loads(label_path.read_text(encoding="utf-8"))
            evidence = {item["docid"] for item in labels["evidence_docs"]}
            flat_docs = {docid for docids in record["flat"]["tool_calls"]["read_by_node"].values()
                         for docid in docids}
            gap = {docid for node, docids in record["guarded"]["tool_calls"]["read_by_node"].items()
                   if "gap" in node for docid in docids}
            gap_docs += len(gap)
            new_docs += len(gap - flat_docs)
            new_evidence += len((gap - flat_docs) & evidence)
        print("gap_unique_docs", gap_docs, "gap_docs_absent_from_flat", new_docs,
              "gap_new_labeled_evidence", new_evidence)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, default=HERE / "selection_full_eval.json")
    parser.add_argument("--results", type=Path, default=HERE / "results/evaluation_selection_full_eval_full_b64000_bounded.jsonl")
    args = parser.parse_args()
    expected = json.loads(args.selection.read_text(encoding="utf-8"))["evaluation_offsets"]
    records, attempted = paired_records(args.results, expected)
    print("selected", len(expected), "attempted", attempted)
    summarize(records)


if __name__ == "__main__":
    main()
