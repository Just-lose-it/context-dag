"""Audit missing and extra support paragraphs in the 40-question root pilot."""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def predicted_ids(prediction, item):
    title_ids = {}
    for paragraph in item["paragraphs"]:
        title_ids.setdefault(paragraph["title"], []).append(paragraph["idx"])
    predicted = set()
    invalid = 0
    for fact in prediction.get("sp", []):
        if not isinstance(fact, list) or len(fact) != 2 or fact[1] != 0:
            invalid += 1
            continue
        title = str(fact[0])
        prefix = title.split(" ", 1)[0]
        if prefix.startswith("P") and prefix[1:].isdigit():
            predicted.add(int(prefix[1:]))
        elif len(title_ids.get(title, [])) == 1:
            predicted.add(title_ids[title][0])
        else:
            invalid += 1
    return predicted, invalid


def main():
    paths = [HERE / "results" / f"root_choice_{group}_evaluation_scale.jsonl"
             for group in ("chain_4hop1", "branch_4hop3")]
    rows = [json.loads(line) for path in paths for line in path.open(encoding="utf-8") if line.strip()]
    assert len(rows) == 40
    ids = {row["id"] for row in rows}
    lookup = {item["id"]: item for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    for group in ("chain_4hop1", "branch_4hop3"):
        selected = [row for row in rows if row["group"] == group]
        for policy in ("single", "fixed", "root_choice"):
            counts = Counter()
            for row in selected:
                record = row[policy]
                if "prediction" not in record:
                    counts["errors"] += 1
                    continue
                item = lookup[row["id"]]
                gold = {p["idx"] for p in item["paragraphs"] if p["is_supporting"]}
                predicted, invalid = predicted_ids(record["prediction"], item)
                counts["missing"] += len(gold - predicted)
                counts["extra"] += len(predicted - gold)
                counts["invalid_references"] += invalid
                counts["gold"] += len(gold)
                counts["predicted"] += len(predicted)
                counts["answer_correct_missing"] += int(record["answer_em"] and bool(gold - predicted))
                counts["answer_correct_extra"] += int(record["answer_em"] and bool(predicted - gold))
            print(group, policy, dict(counts))


if __name__ == "__main__":
    main()
