"""Screen frozen offsets using question-only lead planning and full-corpus search.

Plans and relevance judgments remain local. This is an eligibility screen, not a
model-policy evaluation or official BrowseComp-Plus score.
"""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import DeepSeekClient
from benchmarks.browsecomp.full_index import FullCorpusIndex
from benchmarks.browsecomp.run import plan_leads

HERE = Path(__file__).parent


def top_docids(index, query, limit):
    result = index.search(query, limit)
    if "error" in result:
        raise RuntimeError(result["error"])
    return [hit["docid"] for hit in result["hits"]]


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, default=HERE / "selection_full_screen.json")
    parser.add_argument("--output", type=Path, default=HERE / "data/full_screen_plans.jsonl")
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--base-url", default="https://api.deepseek.com")
    parser.add_argument("--api-key-file", type=Path)
    parser.add_argument("--limit", type=int)
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    offsets = selection["diagnostic_offsets"] + selection["evaluation_offsets"]
    if args.limit:
        offsets = offsets[:args.limit]
    output = args.output
    output.parent.mkdir(parents=True, exist_ok=True)
    prior = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {row["offset"] for row in prior}
    index = FullCorpusIndex()
    client_config = {"model": args.model, "base_url": args.base_url}
    if args.api_key_file:
        client_config["api_key"] = args.api_key_file.read_text(encoding="utf-8-sig").strip()
        if not client_config["api_key"]:
            parser.error("API key file is empty")
    with output.open("a", encoding="utf-8") as handle:
        for offset in offsets:
            if offset in done:
                continue
            path = HERE / "data" / f"row_{offset}.json"
            if not path.exists():
                continue
            row = json.loads(path.read_text(encoding="utf-8"))
            client = DeepSeekClient(max_tokens=300, **client_config)
            result = {"offset": offset, "query_id": row["query_id"], "model": args.model}
            try:
                leads = plan_leads(row, client)
                queries = [row["query"], *leads]
                hits5 = [top_docids(index, query, 5) for query in queries]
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
    index.close()


if __name__ == "__main__":
    main()
