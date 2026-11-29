"""Test whether a root node should spawn two evidence workers."""

import argparse
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import DeepSeekClient
from benchmarks.hotpotqa.run import ask, single
from benchmarks.musique.multilevel import BUDGET, dag_policy, plan_branches
from benchmarks.musique.run import convert, score

HERE = Path(__file__).parent


def evaluate(policy, question, item, branches=None, plan_usage=None):
    client = DeepSeekClient(max_tokens=1200, total_token_budget=BUDGET)
    if plan_usage:
        client.usages.extend(plan_usage)
    result = {}
    try:
        if policy == "single":
            prediction = single(question, client)
        else:
            spawn = True
            if policy == "root_choice":
                decision = ask(client,
                    'Decide the root action before reading paragraphs. Return {"spawn":true_or_false}. Choose spawn=true when answering requires two distinct upstream facts that the proposed leads can investigate separately, even if those facts will later be combined. Choose spawn=false when the second fact cannot be investigated until the first is known, or one lead duplicates the other. Do not answer the question.',
                    f"Question: {question['question']}\nAvailable titles: "
                    f"{json.dumps([title for title, _ in question['context']], ensure_ascii=False)}\n"
                    f"Proposed leads: {json.dumps(branches, ensure_ascii=False)}")
                if not isinstance(decision.get("spawn"), bool):
                    raise ValueError("root decision requires a boolean spawn")
                spawn = decision["spawn"]
                result["spawn_decision"] = spawn
            prediction, nodes, counts, events = dag_policy(question, client, branches,
                nested=False, root_spawn=spawn)
            result.update(nodes=nodes, child_spawns=counts["spawn"],
                          reads=counts["read_docs"], events=events)
        result.update(prediction=prediction, **score(prediction, item))
    except Exception as exc:
        result["error"] = type(exc).__name__ + ": " + str(exc)
    result["calls"] = len(client.usages)
    result["tokens"] = sum(usage.get("total_tokens", 0) for usage in client.usages)
    return result


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--group", choices=("chain_4hop1", "branch_4hop3"), required=True)
    parser.add_argument("--split", choices=("diagnostic", "evaluation"), required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--selection", type=Path, default=HERE / "selection_root_choice.json")
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    all_ids = selection["ids"][args.group]
    diagnostic_count = selection.get("diagnostic_count", 2)
    ids = all_ids[:diagnostic_count] if args.split == "diagnostic" else all_ids[diagnostic_count:]
    lookup = {item["id"]: item for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    suffix = "" if args.selection.name == "selection_root_choice.json" else "_scale"
    output = args.output or HERE / "results" / f"root_choice_{args.group}_{args.split}{suffix}.jsonl"
    output.parent.mkdir(parents=True, exist_ok=True)
    previous = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {row["id"] for row in previous
            if all("joint_em" in row.get(p, {}) or
                   ("error" in row.get(p, {}) and not any(marker in row[p]["error"]
                    for marker in ("HTTP Error 402", "URLError", "TimeoutError")))
                   for p in ("single", "fixed", "root_choice"))}
    with output.open("a", encoding="utf-8") as handle:
        for item_id in ids:
            if item_id in done:
                continue
            item = lookup[item_id]
            question = convert(item)
            row = {"id": item_id, "group": args.group, "split": args.split}
            row["single"] = evaluate("single", question, item)
            if "HTTP Error 402" not in row["single"].get("error", ""):
                planner = DeepSeekClient(max_tokens=1200, total_token_budget=BUDGET)
                try:
                    branches = plan_branches(question, planner)
                    row["plan"] = branches
                    for policy in ("fixed", "root_choice"):
                        row[policy] = evaluate(policy, question, item, branches, planner.usages)
                        if "HTTP Error 402" in row[policy].get("error", ""):
                            break
                except Exception as exc:
                    for policy in ("fixed", "root_choice"):
                        row[policy] = {"error": "planner: " + type(exc).__name__ + ": " + str(exc)}
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            print(item_id, {p: row.get(p, {}).get("joint_em", "error")
                            for p in ("single", "fixed", "root_choice")}, flush=True)
            if any("HTTP Error 402" in str(row.get(p, {}).get("error", ""))
                   for p in ("single", "fixed", "root_choice")):
                return


if __name__ == "__main__":
    main()
