"""Freeze a new, previously unused full-corpus screen before reading its rows."""

import hashlib
import json
from pathlib import Path

HERE = Path(__file__).parent
used = set()
for name in ("selection.json", "selection_v2.json", "selection_full_screen.json"):
    selection = json.loads((HERE / name).read_text(encoding="utf-8"))
    used.update(selection["diagnostic_offsets"] + selection["evaluation_offsets"])
used.update(int(path.stem.removeprefix("row_")) for path in (HERE / "data").glob("row_*.json"))
ranked = sorted((offset for offset in range(830) if offset not in used),
                key=lambda offset: hashlib.sha256(
                    f"context-dag-browsecomp-selective-screen-v1:{offset}".encode()).hexdigest())
offsets = ranked[:128]
selection = {
    "dataset": "Tevatron/browsecomp-plus",
    "revision": "144cff8e35b5eaef7e526346aa60774a9deb941f",
    "corpus_dataset": "Tevatron/browsecomp-plus-corpus",
    "corpus_revision": "b27b02bc3e45511b8b82a13e6f90ce761df726f6",
    "split": "test",
    "method": "First 128 SHA-256-ranked offsets excluding all previous pilot and full-corpus screen offsets and locally extracted rows, frozen before extraction or new-model screening. Eligibility uses only question-plan retrieval coverage, not policy outcomes.",
    "diagnostic_offsets": offsets,
    "evaluation_offsets": [],
}
output = HERE / "selection_selective_screen.json"
if output.exists():
    raise FileExistsError(output)
output.write_text(json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("frozen", len(offsets), "previously_used", len(used))
