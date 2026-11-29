"""Diagnostic only: equal-access evidence repair on prior evaluated questions."""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import DeepSeekClient
from benchmarks.hotpotqa.run import ANSWER_SCHEMA, ask, passages
from benchmarks.musique.run import convert, score

HERE = Path(__file__).parent


def main():
    source = [json.loads(line) for group in ("chain_4hop1", "branch_4hop3")
              for line in (HERE / "results" / f"root_choice_{group}_evaluation_scale.jsonl").open(encoding="utf-8")]
    selected = sorted(source, key=lambda row: hashlib.sha256(
        ("context-dag-support-repair-diagnostic:" + row["id"]).encode()).hexdigest())[:4]
    ids = {row["id"] for row in selected}
    lookup = {item["id"]: item for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    output = HERE / "results" / "support_repair_diagnostic.jsonl"
    previous = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {(row["id"], row["policy"]) for row in previous if "error" not in row}
    with output.open("a", encoding="utf-8") as handle:
        for row in selected:
            item = lookup[row["id"]]
            question = convert(item)
            for policy in ("single", "fixed", "root_choice"):
                if (row["id"], policy) in done or "prediction" not in row[policy]:
                    continue
                client = DeepSeekClient(max_tokens=1200, total_token_budget=6000)
                result = {"id": row["id"], "group": row["group"], "policy": policy,
                          "before": {k: row[policy][k] for k in ("answer_em", "support_em", "joint_em")}}
                try:
                    prediction = ask(client, ANSWER_SCHEMA,
                        "Verify the draft against the supplied paragraphs. This four-hop question has four necessary supporting paragraphs. "
                        "List exactly four distinct P-numbered paragraphs, one for each necessary fact. "
                        "Check that each listed paragraph really supports a required step; correct the answer if needed.\n"
                        f"Question: {question['question']}\nDraft: {json.dumps(row[policy]['prediction'], ensure_ascii=False)}\n"
                        f"Paragraphs:\n{passages(question)}")
                    result.update(prediction=prediction, after=score(prediction, item))
                except Exception as exc:
                    result["error"] = type(exc).__name__ + ": " + str(exc)
                result["calls"] = len(client.usages)
                result["tokens"] = sum(u.get("total_tokens", 0) for u in client.usages)
                handle.write(json.dumps(result, ensure_ascii=False) + "\n")
                handle.flush()
                print(row["id"], policy, "before", result["before"]["joint_em"],
                      "after", result.get("after", {}).get("joint_em", "error"), flush=True)
                if "HTTP Error 402" in result.get("error", ""):
                    return


if __name__ == "__main__":
    main()
