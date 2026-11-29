"""Freeze 20 new chain and 20 new branch questions for scale-up."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
used = set()
for name in ("selection_multilevel.json", "selection_root_choice.json"):
    used.update(sum(json.loads((HERE / name).read_text(encoding="utf-8"))["ids"].values(), []))
used.update(json.loads((HERE / "selection.json").read_text(encoding="utf-8"))["ids"]["4hop"])
used.update(json.loads((HERE.parent / "routing/live_sample.json").read_text(encoding="utf-8"))["shared_ids"])
groups = {"chain_4hop1": [], "branch_4hop3": []}
for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8"):
    item = json.loads(line)
    group = "chain_4hop1" if item["id"].startswith("4hop1__") else (
        "branch_4hop3" if item["id"].startswith("4hop3__") else None)
    if group and item["id"] not in used and item["answerable"] and len(item["paragraphs"]) == 20:
        digest = hashlib.sha256(("context-dag-root-choice-scale-v1:" + item["id"]).encode()).hexdigest()
        groups[group].append((digest, item["id"]))

def distinct_ids(rows):
    selected, components = [], set()
    ordered = [item_id for _, item_id in sorted(rows)]
    for item_id in ordered:
        parts = set(item_id.split("__", 1)[1].split("_"))
        if not parts & components:
            selected.append(item_id)
            components.update(parts)
        if len(selected) == 20:
            break
    for item_id in ordered:
        if len(selected) == 20:
            break
        if item_id not in selected:
            selected.append(item_id)
    if len(selected) != 20:
        raise RuntimeError("not enough unused questions")
    return selected

selection = {
    "method": "Hash-ranked unused answerable dev IDs with 20 paragraphs per MuSiQue 4hop1/4hop3 group. Select up to 20 with distinct component IDs, then fill to 20 in hash order; branch group may reuse components and must be reported as correlated. All are evaluation; no prompt changes. Labels are never passed to the model.",
    "diagnostic_count": 0,
    "ids": {group: distinct_ids(rows) for group, rows in groups.items()},
}
(HERE / "selection_root_choice_scale.json").write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print({group: len(ids) for group, ids in selection["ids"].items()})
