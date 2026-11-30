"""Freeze all eligible full-corpus tasks in their preregistered screen order."""

import argparse
import json
from pathlib import Path

HERE = Path(__file__).parent
parser = argparse.ArgumentParser()
parser.add_argument("--screen-selection", type=Path, default=HERE / "selection_full_screen.json")
parser.add_argument("--plans", type=Path, default=HERE / "data/full_screen_plans.jsonl")
parser.add_argument("--output", type=Path, default=HERE / "selection_full_eval.json")
parser.add_argument("--model", default="deepseek-flash")
args = parser.parse_args()
pool = json.loads(args.screen_selection.read_text(encoding="utf-8"))
screen = {record["offset"]: record for line in
          args.plans.open(encoding="utf-8")
          if (record := json.loads(line))}
ordered = pool["diagnostic_offsets"]
if set(screen) != set(ordered):
    raise RuntimeError("screening results must cover all frozen offsets")
eligible = [offset for offset in ordered if screen[offset].get("partial_evidence") is True]
if len(eligible) < 4:
    raise RuntimeError(f"only {len(eligible)} eligible offsets from the fixed screen")
selection = {
    "dataset": pool["dataset"],
    "revision": pool["revision"],
    "corpus_dataset": pool["corpus_dataset"],
    "corpus_revision": pool["corpus_revision"],
    "split": pool["split"],
    "method": f"All eligible offsets among the {len(ordered)} preregistered unseen offsets where a question-only two-lead plan plus original-question search retrieved at least one but not all labeled evidence documents in the top five of each search against the complete 100195-document corpus. Gold labels were used only to filter tasks after retrieval, never shown to the model. First two eligible offsets are diagnostic; the rest are held out. This is a conditional mechanism test, not an official benchmark score.",
    "planner_model": args.model,
    "diagnostic_offsets": eligible[:2],
    "evaluation_offsets": eligible[2:],
    "screened_count": len(ordered),
    "eligible_count": len(eligible),
    "screen_errors": sum(bool(record.get("error")) for record in screen.values()),
}
args.output.write_text(
    json.dumps(selection, indent=2) + "\n", encoding="utf-8")
print("diagnostic", len(selection["diagnostic_offsets"]),
      "evaluation", len(selection["evaluation_offsets"]))
