"""Check whether nonzero citation indices change the scale-up conclusion."""

import json
from collections import Counter
from pathlib import Path

HERE = Path(__file__).parent


def relaxed_support(prediction, item):
    titles = {}
    for paragraph in item["paragraphs"]:
        titles.setdefault(paragraph["title"], []).append(paragraph["idx"])
    predicted = set()
    for fact in prediction.get("sp", []):
        if not isinstance(fact, list) or len(fact) != 2:
            continue
        title = str(fact[0])
        prefix = title.split(" ", 1)[0]
        if prefix.startswith("P") and prefix[1:].isdigit():
            predicted.add(int(prefix[1:]))
        elif len(titles.get(title, [])) == 1:
            predicted.add(titles[title][0])
    gold = {p["idx"] for p in item["paragraphs"] if p["is_supporting"]}
    return int(predicted == gold)


def main():
    rows = [json.loads(line) for group in ("chain_4hop1", "branch_4hop3")
            for line in (HERE / "results" / f"root_choice_{group}_evaluation_scale.jsonl").open(encoding="utf-8")]
    ids = {row["id"] for row in rows}
    lookup = {item["id"]: item for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    counts = Counter()
    for row in rows:
        for policy in ("single", "fixed", "root_choice"):
            record = row[policy]
            relaxed = relaxed_support(record.get("prediction", {}), lookup[row["id"]]) if "prediction" in record else 0
            key = row["group"], policy
            counts[key + ("strict_support",)] += record.get("support_em", 0)
            counts[key + ("relaxed_support",)] += relaxed
            counts[key + ("strict_joint",)] += record.get("joint_em", 0)
            counts[key + ("relaxed_joint",)] += relaxed * record.get("answer_em", 0)
    for group in ("chain_4hop1", "branch_4hop3"):
        for policy in ("single", "fixed", "root_choice"):
            print(group, policy, {metric: counts[group, policy, metric] for metric in
                                  ("strict_support", "relaxed_support", "strict_joint", "relaxed_joint")})


if __name__ == "__main__":
    main()
