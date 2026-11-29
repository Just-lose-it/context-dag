"""Fresh replication after strengthening the disjoint-report single-node baseline."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
used = set(json.loads((HERE / "selection_disjoint_reports.json").read_text(encoding="utf-8"))["ids"])
for path in (ROOT / "musique").glob("selection*.json"):
    used.update(sum(json.loads(path.read_text(encoding="utf-8"))["ids"].values(), []))
for path in HERE.glob("*.json"):
    content = json.loads(path.read_text(encoding="utf-8"))
    used.update(content.get("shared_ids", []))

ranked = []
for line in (ROOT / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8"):
    item = json.loads(line)
    if (item["id"] not in used and item["answerable"] and len(item["paragraphs"]) == 20
            and item["id"].startswith(("4hop1__", "4hop3__"))):
        digest = hashlib.sha256(("context-dag-disjoint-replication-v1:" + item["id"]).encode()).hexdigest()
        ranked.append((digest, item))

ids, questions = [], set()
for _, item in sorted(ranked):
    if item["question"] in questions:
        continue
    ids.append(item["id"])
    questions.add(item["question"])
    if len(ids) == 64:
        break
if len(ids) != 64:
    raise RuntimeError(f"only {len(ids)} distinct questions available")

selection = {
    "method": "Hash-ranked unused four-hop MuSiQue dev questions, excluding all prior selections and the first disjoint-report study. Eight batches of eight, all held out. Fixed before comparing parallel two-question batches, parallel isolated calls, and one eight-question call.",
    "diagnostic_batches": 0,
    "ids": ids,
}
(HERE / "selection_disjoint_replication.json").write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("tasks", len(ids))
