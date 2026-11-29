"""Freeze disjoint routing tasks before evaluating the fused read policy."""

import hashlib
import json
import re
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
used = set()
for name in ("live_sample.json", "selection_on_demand.json"):
    selection = json.loads((HERE / name).read_text(encoding="utf-8"))
    used.update(selection["shared_ids"] + selection["local_ids"])
for name in ("selection.json", "selection_multilevel.json", "selection_root_choice.json",
             "selection_root_choice_scale.json"):
    selection = json.loads((ROOT / "musique" / name).read_text(encoding="utf-8"))
    used.update(sum(selection["ids"].values(), []))

shared, local = [], []
data = ROOT / "musique/data/musique_ans_v1.0_dev.jsonl"
for line in data.open(encoding="utf-8"):
    item = json.loads(line)
    if item["id"] in used or not item["answerable"] or len(item["paragraphs"]) != 20:
        continue
    if item["id"].startswith(("4hop1__", "4hop3__")):
        shared.append(item)
    elif item["id"].startswith("2hop__") and item["question_decomposition"]:
        local.append(item)

def rank(item, salt):
    return hashlib.sha256((salt + item["id"]).encode()).hexdigest()

def unique_questions(items, count, salt, question):
    selected, seen = [], set()
    for item in sorted(items, key=lambda row: rank(row, salt)):
        normalized = re.sub(r"\s+", " ", question(item).strip().casefold())
        if normalized in seen:
            continue
        selected.append(item["id"])
        seen.add(normalized)
        if len(selected) == count:
            return selected
    raise RuntimeError(f"only {len(selected)} distinct questions available; need {count}")

selection = {
    "method": "Hash-ranked unused MuSiQue dev items, excluding all prior routing and MuSiQue selections. Twenty distinct four-hop shared questions and 140 distinct two-hop first decomposition questions, without filtering on model results. First two batches diagnostic; 18 held out. One shared reader randomly positioned among eight consumers. Frozen before model calls.",
    "diagnostic_batches": 2,
    "shared_ids": unique_questions(shared, 20, "context-dag-fused-shared-v1:", lambda row: row["question"]),
    "local_ids": unique_questions(local, 140, "context-dag-fused-local-v1:",
                                  lambda row: row["question_decomposition"][0]["question"]),
}
(HERE / "selection_fused.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("batches", len(selection["shared_ids"]), "local tasks", len(selection["local_ids"]))
