"""Freeze unseen BrowseComp-Plus offsets before retrieval-feasibility screening."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
prior = set()
for name in ("selection.json", "selection_v2.json"):
    selection = json.loads((HERE / name).read_text(encoding="utf-8"))
    prior.update(selection["diagnostic_offsets"] + selection["evaluation_offsets"])

ranked = sorted((offset for offset in range(830) if offset not in prior),
                key=lambda offset: hashlib.sha256(
                    f"context-dag-browsecomp-full-screen-v1:{offset}".encode()).hexdigest())
selection = {
    "dataset": "Tevatron/browsecomp-plus",
    "revision": "144cff8e35b5eaef7e526346aa60774a9deb941f",
    "corpus_dataset": "Tevatron/browsecomp-plus-corpus",
    "corpus_revision": "b27b02bc3e45511b8b82a13e6f90ce761df726f6",
    "split": "test",
    "method": "First 64 hash-ranked unused offsets before query content, retrieval labels, or new model outputs were inspected. These are a screening pool, not an evaluation sample. Eligibility will require a question-only initial lead plan to retrieve some, but not all, labeled evidence from the pinned full corpus; that criterion is recorded before policy evaluation.",
    "diagnostic_offsets": ranked[:64],
    "evaluation_offsets": [],
}
(HERE / "selection_full_screen.json").write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("screening_offsets", len(selection["diagnostic_offsets"]))
