"""Freeze fresh paired-report tasks after strengthening single-call baselines."""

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
    used.update(content.get("ids", []))

ranked = []
for line in (ROOT / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8"):
    item = json.loads(line)
    if (item["id"] not in used and item["answerable"] and len(item["paragraphs"]) == 20
            and item["id"].startswith(("4hop1__", "4hop3__"))
            and item["question_decomposition"]):
        digest = hashlib.sha256(("context-dag-shared-pairs-replication-v1:" + item["id"]).encode()).hexdigest()
        ranked.append((digest, item))

ids, questions = [], set()
for _, item in sorted(ranked):
    own = (item["question"].strip().casefold(),
           item["question_decomposition"][0]["question"].strip().casefold())
    if any(question in questions for question in own) or own[0] == own[1]:
        continue
    ids.append(item["id"])
    questions.update(own)
    if len(ids) == 32:
        break
if len(ids) != 32:
    raise RuntimeError(f"only {len(ids)} distinct report pairs available")

selection = {
    "method": "Hash-ranked unused MuSiQue four-hop dev items, excluding all prior selections including the first shared-pair experiment. Four reports and eight tasks per batch, eight entirely held-out batches. Prespecified monolith, grouped-order monolith, report-aware pairs, crossed pairs, and isolated calls.",
    "diagnostic_batches": 0,
    "ids": ids,
}
(HERE / "selection_shared_pairs_replication.json").write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("reports", len(ids), "tasks", len(ids) * 2)
