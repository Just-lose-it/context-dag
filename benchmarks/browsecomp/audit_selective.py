"""Aggregate the frozen selective-controller run without printing protected questions."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).parent
POLICIES = ("single", "flat", "guarded", "selective")


def read_records(path, offsets):
    latest = {}
    for line in path.read_text(encoding="utf-8").splitlines():
        record = json.loads(line)
        if record["offset"] in offsets:
            latest[record["offset"]] = record
    complete = [latest[offset] for offset in offsets if offset in latest and
                all("answer_em" in latest[offset].get(policy, {}) for policy in POLICIES)]
    return complete, latest


def read_single_arm(path, offsets, policy):
    return {record["offset"]: record[policy] for line in path.read_text(encoding="utf-8").splitlines()
            if (record := json.loads(line))["offset"] in offsets}


def documents(result):
    return {docid for docids in result["tool_calls"]["read_by_node"].values() for docid in docids}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, default=HERE / "selection_selective_eval.json")
    parser.add_argument("--results", type=Path, default=HERE / "results/evaluation_selective_v1.jsonl")
    parser.add_argument("--strong-results", type=Path, default=HERE / "results/evaluation_strong_single_posthoc.jsonl")
    parser.add_argument("--strong-recovered", type=Path, default=HERE / "results/evaluation_strong_single_recovered.jsonl")
    args = parser.parse_args()
    offsets = json.loads(args.selection.read_text(encoding="utf-8"))["evaluation_offsets"]
    records, attempted = read_records(args.results, offsets)
    print("selected", len(offsets), "attempted", len(attempted), "complete_paired", len(records))
    if not records:
        return
    for policy in POLICIES:
        arm = [record[policy] for record in records]
        print(policy,
              "answer_em", f"{sum(item['answer_em'] for item in arm)}/{len(arm)}",
              "correct_with_retrieved_evidence", sum(item["answer_em"] and item["evidence_recall"] > 0 for item in arm),
              "correct_with_cited_evidence", sum(item["answer_em"] and item["cited_evidence"] > 0 for item in arm),
              "tokens", sum(item["tokens"] for item in arm),
              "searches", sum(item["tool_calls"]["search"] for item in arm),
              "reads", sum(item["tool_calls"]["read"] for item in arm),
              "spawns", sum(item["tool_calls"]["spawn"] for item in arm),
              "mean_evidence_recall", round(sum(item["evidence_recall"] for item in arm) / len(arm), 3),
              "mean_gold_recall", round(sum(item["gold_recall"] for item in arm) / len(arm), 3))
    if args.strong_results.exists():
        strong = read_single_arm(args.strong_results, offsets, "single_strong")
        if args.strong_recovered.exists():
            strong.update(read_single_arm(args.strong_recovered, offsets, "single_strong"))
        paired = [record for record in records if "answer_em" in strong.get(record["offset"], {})]
        arm = [strong[record["offset"]] for record in paired]
        print("single_strong_posthoc", "complete_paired", len(arm),
              "answer_em", f"{sum(item['answer_em'] for item in arm)}/{len(arm)}",
              "correct_with_retrieved_evidence", sum(item["answer_em"] and item["evidence_recall"] > 0 for item in arm),
              "correct_with_cited_evidence", sum(item["answer_em"] and item["cited_evidence"] > 0 for item in arm),
              "tokens", sum(item["tokens"] for item in arm),
              "searches", sum(item["tool_calls"]["search"] for item in arm),
              "reads", sum(item["tool_calls"]["read"] for item in arm),
              "mean_evidence_recall", round(sum(item["evidence_recall"] for item in arm) / len(arm), 3) if arm else 0)
        for policy in ("flat", "guarded", "selective"):
            print(policy, "wins_vs_strong", sum(record[policy]["answer_em"] > strong[record["offset"]]["answer_em"]
                                                for record in paired),
                  "losses_vs_strong", sum(record[policy]["answer_em"] < strong[record["offset"]]["answer_em"]
                                                  for record in paired))
    for policy in ("guarded", "selective"):
        print(policy, "wins_vs_flat", sum(record[policy]["answer_em"] > record["flat"]["answer_em"] for record in records),
              "losses_vs_flat", sum(record[policy]["answer_em"] < record["flat"]["answer_em"] for record in records))
    print("selective_wins_vs_guarded", sum(record["selective"]["answer_em"] > record["guarded"]["answer_em"] for record in records),
          "selective_losses_vs_guarded", sum(record["selective"]["answer_em"] < record["guarded"]["answer_em"] for record in records))
    print("selective_gate", {key: sum(record["selective"]["tool_calls"].get(key, 0) for record in records)
                             for key in ("probe_searches", "gate_stop", "gate_continue", "gate_spawn")})
    for policy in ("guarded", "selective"):
        new_doc_count = new_evidence_count = new_evidence_tasks = 0
        gap_new_evidence = 0
        for record in records:
            label_path = HERE / "data" / f"row_{record['offset']}.json"
            labels = json.loads(label_path.read_text(encoding="utf-8"))
            evidence = {item["docid"] for item in labels["evidence_docs"]}
            new = documents(record[policy]) - documents(record["flat"])
            new_doc_count += len(new)
            new_evidence_count += len(new & evidence)
            new_evidence_tasks += int(bool(new & evidence))
            gap_docs = {docid for node, docids in record[policy]["tool_calls"]["read_by_node"].items()
                        if "gap" in node for docid in docids}
            gap_new_evidence += len((gap_docs - documents(record["flat"])) & evidence)
        print(policy, "docs_absent_from_flat", new_doc_count,
              "new_labeled_evidence_docs", new_evidence_count,
              "tasks_with_new_labeled_evidence", new_evidence_tasks,
              "new_labeled_evidence_from_grandchildren", gap_new_evidence)
    for record in records:
        if record["guarded"]["answer_em"] and not record["flat"]["answer_em"]:
            labels = json.loads((HERE / "data" / f"row_{record['offset']}.json").read_text(encoding="utf-8"))
            evidence = {item["docid"] for item in labels["evidence_docs"]}
            flat_docs = documents(record["flat"])
            gap_docs = {docid for node, ids in record["guarded"]["tool_calls"]["read_by_node"].items()
                        if "gap" in node for docid in ids}
            print("guarded_answer_win_offset", record["offset"],
                  "selective_correct", record["selective"]["answer_em"],
                  "new_gap_evidence_docs", len((gap_docs - flat_docs) & evidence),
                  "guarded_cited_evidence", record["guarded"]["cited_evidence"])


if __name__ == "__main__":
    main()
