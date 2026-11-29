"""Freeze a new shared-report grouping test on MuSiQue 3hop2 questions."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
ROOT = HERE.parent
used = set()
for path in (ROOT / "musique").glob("selection*.json"):
    used.update(sum(json.loads(path.read_text(encoding="utf-8"))["ids"].values(), []))
ranked = []
for line in (ROOT / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8"):
    item = json.loads(line)
    if (item["id"].startswith("3hop2__") and item["id"] not in used and item["answerable"]
            and len(item["paragraphs"]) == 20 and item["question_decomposition"]):
        digest = hashlib.sha256(("context-dag-shared-pairs-branch-v1:" + item["id"]).encode()).hexdigest()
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
    raise RuntimeError(f"only {len(ids)} unique 3hop2 pairs available")

selection = {
    "method": "Hash-ranked unused answerable MuSiQue 3hop2 dev items with 20 paragraphs. Four reports and eight questions per batch, eight held-out batches. This structural family was excluded from prior shared-pair experiments. Frozen before model calls.",
    "diagnostic_batches": 0,
    "ids": ids,
}
(HERE / "selection_shared_pairs_branch.json").write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("reports", len(ids), "tasks", len(ids) * 2)
