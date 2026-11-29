"""Freeze independent long-report QA batches before model evaluation."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
used = set()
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
        digest = hashlib.sha256(("context-dag-disjoint-reports-v1:" + item["id"]).encode()).hexdigest()
        ranked.append((digest, item))

ids, questions = [], set()
for _, item in sorted(ranked):
    if item["question"] in questions:
        continue
    ids.append(item["id"])
    questions.add(item["question"])
    if len(ids) == 80:
        break
if len(ids) != 80:
    raise RuntimeError(f"only {len(ids)} disjoint questions available")

selection = {
    "method": "Hash-ranked unused answerable MuSiQue four-hop dev items with 20 paragraphs; excluded all previous MuSiQue and routing selections; distinct question strings. Ten independent eight-report batches, first two diagnostic and eight held out. Frozen before model calls.",
    "diagnostic_batches": 2,
    "ids": ids,
}
(HERE / "selection_disjoint_reports.json").write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("tasks", len(ids))
