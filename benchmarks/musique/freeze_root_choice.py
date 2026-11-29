"""Freeze unused MuSiQue chain/branch IDs before testing root spawn decisions."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
prior = json.loads((HERE / "selection_multilevel.json").read_text(encoding="utf-8"))["ids"]
used = set(sum(prior.values(), []))
used.update(json.loads((HERE / "selection.json").read_text(encoding="utf-8"))["ids"]["4hop"])
used.update(json.loads((HERE.parent / "routing/live_sample.json").read_text(encoding="utf-8"))["shared_ids"])
groups = {"chain_4hop1": [], "branch_4hop3": []}
for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8"):
    item = json.loads(line)
    group = "chain_4hop1" if item["id"].startswith("4hop1__") else (
        "branch_4hop3" if item["id"].startswith("4hop3__") else None)
    if group and item["id"] not in used and item["answerable"] and len(item["paragraphs"]) == 20:
        digest = hashlib.sha256(("context-dag-root-choice-v1:" + item["id"]).encode()).hexdigest()
        groups[group].append((digest, item["id"]))

def distinct_ids(rows):
    selected, components = [], set()
    for _, item_id in sorted(rows):
        parts = set(item_id.split("__", 1)[1].split("_"))
        if not parts & components:
            selected.append(item_id)
            components.update(parts)
        if len(selected) == 8:
            break
    return selected

selection = {
    "method": "First eight hash-ranked unused answerable dev IDs with 20 paragraphs per MuSiQue 4hop1/4hop3 group, without repeated component IDs within a group. First two are diagnostic; final six are evaluation. Labels never enter the model prompt.",
    "ids": {group: distinct_ids(rows) for group, rows in groups.items()},
}
(HERE / "selection_root_choice.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print({group: len(ids) for group, ids in selection["ids"].items()})
