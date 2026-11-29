"""Test context-aware grouping when two questions depend on each long report."""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import DeepSeekClient, pair_by_shared_context
from benchmarks.hotpotqa.run import ask, normalize
from benchmarks.routing.live import report

HERE = Path(__file__).parent


def make_tasks(items):
    tasks = []
    for i, item in enumerate(items):
        tasks.append({"id": item["id"] + ":full", "report_id": i,
                      "question": item["question"],
                      "answers": [item["answer"], *item["answer_aliases"]]})
    for i, item in enumerate(items):
        step = item["question_decomposition"][0]
        tasks.append({"id": item["id"] + ":first", "report_id": i,
                      "question": step["question"], "answers": [step["answer"]]})
    return tasks


def correct(answer, task):
    return int(normalize(str(answer)) in {normalize(str(value)) for value in task["answers"]})


def grouping(policy):
    if policy == "monolith_8":
        return [list(range(8))]
    if policy == "monolith_grouped_order":
        return [[0, 4, 1, 5, 2, 6, 3, 7]]
    if policy == "monolith_first_then_full":
        return [[4, 0, 5, 1, 6, 2, 7, 3]]
    if policy == "shared_pairs":
        return [list(pair) for pair in pair_by_shared_context(
            [frozenset({f"r{i % 4}"}) for i in range(8)],
            {f"r{i}": 1 for i in range(4)})]
    if policy == "crossed_pairs":
        return [[i, 4 + (i + 1) % 4] for i in range(4)]
    if policy == "isolated_8":
        return [[i] for i in range(8)]
    raise ValueError(policy)


def run(items, policy):
    tasks = make_tasks(items)
    reports = [report(item) for item in items]
    groups = grouping(policy)
    started = time.perf_counter()

    def one_group(indices):
        client = DeepSeekClient(max_tokens=1200 if len(indices) == 8 else 500)
        needed = sorted({tasks[i]["report_id"] for i in indices})
        payload = {
            "reports": {f"r{j}": reports[j] for j in needed},
            "tasks": [{"report_id": f"r{tasks[i]['report_id']}",
                       "question": tasks[i]["question"]} for i in indices],
        }
        predictions = [None] * len(indices)
        error = None
        try:
            response = ask(client,
                f'Answer {len(indices)} independent questions using only each task\'s named report. '
                'Return {"answers":["short entity or phrase", ...]} in task order. '
                'Do not add explanation or guess from outside knowledge.',
                json.dumps(payload, ensure_ascii=False))
            values = response.get("answers")
            if not isinstance(values, list) or len(values) != len(indices):
                raise ValueError(f"expected {len(indices)} answers")
            predictions = values
        except Exception:
            try:
                predictions = [ask(client,
                    'Use only the supplied report. Return {"answer":"short entity or phrase"}. '
                    'Do not add explanation or guess from outside knowledge.',
                    f"Question: {tasks[i]['question']}\nReport:\n{reports[tasks[i]['report_id']]}")
                    .get("answer", "") for i in indices]
            except Exception as exc:
                error = type(exc).__name__ + ": " + str(exc)
        return indices, predictions, error, client.usages

    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        completed = list(pool.map(one_group, groups))
    metrics = [None] * 8
    usages = []
    for indices, predictions, error, usage in completed:
        usages.extend(usage)
        for offset, i in enumerate(indices):
            metrics[i] = {"task_id": tasks[i]["id"], "report_id": tasks[i]["report_id"],
                          "kind": "full" if i < 4 else "first",
                          "prediction": predictions[offset],
                          "correct": correct(predictions[offset], tasks[i]) if error is None else 0,
                          "error": error}
    assert all(metric is not None for metric in metrics)
    return {"policy": policy, "tasks": metrics,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "calls": len(usages),
            "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in usages),
            "tokens": sum(u.get("total_tokens", 0) for u in usages),
            "report_chars": sum(map(len, reports))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("diagnostic", "evaluation"), required=True)
    parser.add_argument("--selection", type=Path, default=HERE / "selection_shared_pairs.json")
    parser.add_argument("--policies", nargs="+", choices=("monolith_8", "monolith_grouped_order",
                        "monolith_first_then_full", "crossed_pairs",
                        "shared_pairs", "isolated_8"),
                        default=("monolith_8", "crossed_pairs", "shared_pairs", "isolated_8"))
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    lookup = {item["id"]: item for line in (HERE.parent / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in selection["ids"]}
    first = 0 if args.split == "diagnostic" else selection["diagnostic_batches"]
    last = selection["diagnostic_batches"] if args.split == "diagnostic" else len(selection["ids"]) // 4
    suffix = "" if args.selection.name == "selection_shared_pairs.json" else "_" + args.selection.stem
    output = HERE / "results" / f"shared_pairs_{args.split}{suffix}.jsonl"
    output.parent.mkdir(exist_ok=True)
    prior = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {(row["batch"], row["policy"]) for row in prior}
    with output.open("a", encoding="utf-8") as handle:
        for batch in range(first, last):
            items = [lookup[item_id] for item_id in selection["ids"][batch * 4:(batch + 1) * 4]]
            for policy in args.policies:
                if (batch, policy) in done:
                    continue
                row = run(items, policy)
                row.update(batch=batch, split=args.split)
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                handle.flush()
                print(batch, policy, sum(task["correct"] for task in row["tasks"]),
                      row["tokens"], row["elapsed_seconds"], flush=True)


if __name__ == "__main__":
    main()
