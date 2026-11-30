"""Screen frozen offsets using question-only lead planning and full-corpus search.

Plans and relevance judgments remain local. This is an eligibility screen, not a
model-policy evaluation or official BrowseComp-Plus score.
"""

import argparse
import json
import sqlite3
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import DeepSeekClient
from benchmarks.browsecomp.run import plan_leads
from benchmarks.browsecomp.search_index import terms

HERE = Path(__file__).parent


def top_docids(db, query, limit):
    tokens = list(dict.fromkeys(terms(query)))[:24]
    if not tokens:
        return []
    expression = " OR ".join(f'"{token}"' for token in tokens)
    return [row[0] for row in db.execute(
        "SELECT d.docid FROM documents_fts JOIN documents d "
        "ON d.rowid=documents_fts.rowid WHERE documents_fts MATCH ? "
        "ORDER BY bm25(documents_fts) LIMIT ?", (expression, limit))]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, default=HERE / "selection_full_screen.json")
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    offsets = selection["diagnostic_offsets"] + selection["evaluation_offsets"]
    output = HERE / "data/full_screen_plans.jsonl"
    prior = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {row["offset"] for row in prior}
    db_path = (HERE / "data/full_corpus.sqlite").resolve()
    db = sqlite3.connect(f"file:{db_path.as_posix()}?mode=ro", uri=True)
    indexed = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    if indexed != 100195:
        raise RuntimeError(f"full corpus incomplete: {indexed}")
    with output.open("a", encoding="utf-8") as handle:
        for offset in offsets:
            if offset in done:
                continue
            path = HERE / "data" / f"row_{offset}.json"
            if not path.exists():
                continue
            row = json.loads(path.read_text(encoding="utf-8"))
            client = DeepSeekClient(max_tokens=300)
            result = {"offset": offset, "query_id": row["query_id"]}
            try:
                leads = plan_leads(row, client)
                queries = [row["query"], *leads]
                hits5 = [top_docids(db, query, 5) for query in queries]
                evidence = {str(doc["docid"]) for doc in row["evidence_docs"]}
                gold = {str(doc["docid"]) for doc in row["gold_docs"]}
                union5 = set().union(*hits5)
                result.update(leads=leads, initial_docids=hits5,
                              evidence_total=len(evidence), gold_total=len(gold),
                              evidence_hits=len(union5 & evidence),
                              gold_hits=len(union5 & gold),
                              partial_evidence=0 < len(union5 & evidence) < len(evidence))
            except Exception as exc:
                result["error"] = type(exc).__name__ + ": " + str(exc)
            result["plan_tokens"] = sum(u.get("total_tokens", 0) for u in client.usages)
            handle.write(json.dumps(result, ensure_ascii=False) + "\n")
            handle.flush()
            print(offset, "partial", result.get("partial_evidence"),
                  "evidence_hits", result.get("evidence_hits"),
                  "error", bool(result.get("error")), flush=True)


if __name__ == "__main__":
    main()
