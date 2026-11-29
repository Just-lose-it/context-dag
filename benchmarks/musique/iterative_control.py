"""Post-hoc single-context compute control for a known multilevel case.

Diagnostic only: the item was selected after inspecting the earlier results.
"""

import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import DeepSeekClient
from benchmarks.hotpotqa.run import ANSWER_SCHEMA, ask, passages, single
from benchmarks.musique.run import convert, score

HERE = Path(__file__).parent
TARGET = "4hop3__275416_24325_156850_10557"
BUDGET = 24000


def main():
    item = next(json.loads(line) for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
                if json.loads(line)["id"] == TARGET)
    question = convert(item)
    client = DeepSeekClient(max_tokens=1200, total_token_budget=BUDGET)
    drafts = []
    try:
        drafts.append(single(question, client))
        while len(drafts) < 6 and sum(u.get("total_tokens", 0) for u in client.usages) < 19000:
            draft = ask(client, ANSWER_SCHEMA,
                "Recheck the entire question and all paragraphs. Independently verify every answer hop and "
                "the cited support; correct the draft if needed. Return a complete answer and support set.\n"
                f"Question: {question['question']}\nPrevious draft: {json.dumps(drafts[-1], ensure_ascii=False)}\n"
                f"Paragraphs:\n{passages(question)}")
            drafts.append(draft)
        result = {"id": TARGET, "policy": "single_iterative", "prediction": drafts[-1],
                  "scores_by_call": [score(draft, item) for draft in drafts]}
    except Exception as exc:
        result = {"id": TARGET, "policy": "single_iterative",
                  "error": type(exc).__name__ + ": " + str(exc),
                  "scores_by_call": [score(draft, item) for draft in drafts]}
    result["calls"] = len(client.usages)
    result["tokens"] = sum(u.get("total_tokens", 0) for u in client.usages)
    output = HERE / "results" / "iterative_control_case.json"
    output.write_text(json.dumps(result, ensure_ascii=False), encoding="utf-8")
    print({"id": TARGET, "calls": result["calls"], "tokens": result["tokens"],
           "joint_by_call": [s["joint_em"] for s in result["scores_by_call"]],
           "error": result.get("error")})


if __name__ == "__main__":
    main()
