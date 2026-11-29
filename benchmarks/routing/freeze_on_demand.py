"""Freeze ten new batches for non-oracle shared-report routing."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
used = set()
old = json.loads((HERE / "live_sample.json").read_text(encoding="utf-8"))
used.update(old["shared_ids"] + old["local_ids"])
for name in ("selection_multilevel.json", "selection_root_choice.json", "selection_root_choice_scale.json"):
    used.update(sum(json.loads((ROOT / "musique" / name).read_text(encoding="utf-8"))["ids"].values(), []))
used.update(sum(json.loads((ROOT / "musique/selection.json").read_text(encoding="utf-8"))["ids"].values(), []))
shared, local = [], []
for line in (ROOT / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8"):
    item = json.loads(line)
    if item["id"] in used or not item["answerable"] or len(item["paragraphs"]) != 20:
        continue
    if item["id"].startswith(("4hop1__", "4hop3__")):
        shared.append(item["id"])
    elif item["id"].startswith("2hop__") and item["question_decomposition"]:
        local.append(item["id"])

def choose(ids, count, salt):
    ordered = sorted(ids, key=lambda item_id: hashlib.sha256((salt + item_id).encode()).hexdigest())
    if len(ordered) < count:
        raise RuntimeError("not enough unused tasks")
    return ordered[:count]

shared_ids = choose(shared, 10, "context-dag-on-demand-shared-v1:")
local_ids = choose(local, 70, "context-dag-on-demand-local-v1:")
selection = {
    "method": "Hash-ranked unused MuSiQue answerable dev questions, 10 four-hop shared-report tasks and 70 two-hop first-step local tasks. First two batches diagnostic, remaining eight evaluation. One shared reader is shuffled among eight consumers per batch; labels are withheld from decision prompts. Each consumer gets a local paragraph; the shared task receives a non-supporting paragraph.",
    "diagnostic_batches": 2,
    "shared_ids": shared_ids,
    "local_ids": local_ids,
}
(HERE / "selection_on_demand.json").write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("batches", len(shared_ids), "local_tasks", len(local_ids))
