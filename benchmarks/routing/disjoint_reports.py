"""Independent long-report questions: batched single context versus isolated workers."""

import argparse
import json
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import Artifact, ContextDAG, DeepSeekClient, Node
from benchmarks.hotpotqa.run import ask, normalize
from benchmarks.routing.live import report

HERE = Path(__file__).parent
SYSTEM = 'Answer only from the supplied report. Return {"answer":"short entity or phrase"}. '
SYSTEM += 'Do not add explanation or guess from outside knowledge.'


def correct(prediction, item):
    gold = [item["answer"], *item["answer_aliases"]]
    return int(normalize(str(prediction)) in {normalize(str(value)) for value in gold})


def isolated(items, parallel):
    dag = ContextDAG()
    reports = [report(item) for item in items]
    dag.add_node(Node("source", lambda ctx: [Artifact(
        f"report_{i}", value, "source", readers=frozenset({f"consumer_{i}"}))
        for i, value in enumerate(reports)]))
    metrics = []

    for i, item in enumerate(items):
        def consumer(ctx, index=i, task=item):
            client = DeepSeekClient(max_tokens=300)
            started = time.perf_counter()
            prediction, error = None, None
            try:
                value = ctx.read(f"report_{index}")
                if value is None:
                    raise ValueError("missing task report")
                prediction = ask(client, SYSTEM,
                                 f"Question: {task['question']}\nReport:\n{value.value}").get("answer", "")
            except Exception as exc:
                error = type(exc).__name__ + ": " + str(exc)
            metrics.append({"position": index, "task_id": task["id"], "prediction": prediction,
                            "correct": correct(prediction, task) if error is None else 0,
                            "tokens": sum(u.get("total_tokens", 0) for u in client.usages),
                            "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in client.usages),
                            "seconds": round(time.perf_counter() - started, 3), "error": error})
            return prediction
        dag.add_node(Node(f"consumer_{i}", consumer))
        dag.add_edge("source", f"consumer_{i}")
    started = time.perf_counter()
    dag.execute(lambda artifact, successors: "store", max_workers=8 if parallel else 1)
    metrics.sort(key=lambda row: row["position"])
    return {"policy": "parallel_isolated" if parallel else "sequential_isolated",
            "tasks": metrics, "elapsed_seconds": round(time.perf_counter() - started, 3),
            "report_chars": sum(map(len, reports))}


def batched(items, chunk_size, *, repair=False):
    client = DeepSeekClient(max_tokens=1000)
    tasks = []
    started = time.perf_counter()
    for start in range(0, len(items), chunk_size):
        group = items[start:start + chunk_size]
        payload = [{"question": item["question"], "report": report(item)} for item in group]
        predictions, error = [None] * len(group), None
        try:
            response = ask(client,
                f'Answer {len(group)} independent questions using only each corresponding report. '
                'Keep task order. Return {"answers":["short answer", ...]}. '
                'Use short entities or phrases; do not add explanation or guess from outside knowledge.',
                json.dumps(payload, ensure_ascii=False))
            values = response.get("answers")
            if not isinstance(values, list) or len(values) != len(group):
                raise ValueError(f"expected {len(group)} answers")
            predictions = values
        except Exception as exc:
            error = type(exc).__name__ + ": " + str(exc)
            if repair:
                try:
                    predictions = [ask(client, SYSTEM,
                                       f"Question: {item['question']}\nReport:\n{report(item)}").get("answer", "")
                                   for item in group]
                    error = None
                except Exception as retry_exc:
                    error = type(retry_exc).__name__ + ": " + str(retry_exc)
        tasks.extend({"position": start + i, "task_id": item["id"],
                      "prediction": predictions[i],
                      "correct": correct(predictions[i], item) if error is None else 0,
                      "error": error} for i, item in enumerate(group))
    return {"policy": f"batched_{chunk_size}" + ("_repair" if repair else ""), "tasks": tasks,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "calls": len(client.usages),
            "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in client.usages),
            "tokens": sum(u.get("total_tokens", 0) for u in client.usages),
            "report_chars": sum(len(report(item)) for item in items)}


def parallel_batches(items, chunk_size):
    """Strengthened single-agent service: independent batch calls run concurrently."""
    started = time.perf_counter()
    groups = [items[i:i + chunk_size] for i in range(0, len(items), chunk_size)]
    with ThreadPoolExecutor(max_workers=len(groups)) as pool:
        rows = list(pool.map(lambda group: batched(group, chunk_size, repair=True), groups))
    tasks = []
    for group_index, row in enumerate(rows):
        for task in row["tasks"]:
            tasks.append(dict(task, position=group_index * chunk_size + task["position"]))
    return {"policy": f"parallel_batched_{chunk_size}", "tasks": tasks,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "calls": sum(row["calls"] for row in rows),
            "prompt_tokens": sum(row["prompt_tokens"] for row in rows),
            "tokens": sum(row["tokens"] for row in rows),
            "report_chars": sum(row["report_chars"] for row in rows)}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("diagnostic", "evaluation"), required=True)
    parser.add_argument("--selection", type=Path, default=HERE / "selection_disjoint_reports.json")
    parser.add_argument("--policies", nargs="+", choices=("batched_8", "batched_4",
                        "batched_2", "batched_8_repair", "batched_4_repair",
                        "parallel_batched_4", "parallel_batched_2",
                        "sequential_isolated", "parallel_isolated"),
                        default=("batched_8", "batched_4", "sequential_isolated", "parallel_isolated"))
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    lookup = {item["id"]: item for line in (HERE.parent / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in selection["ids"]}
    first = 0 if args.split == "diagnostic" else selection["diagnostic_batches"]
    last = selection["diagnostic_batches"] if args.split == "diagnostic" else len(selection["ids"]) // 8
    suffix = "" if args.selection.name == "selection_disjoint_reports.json" else "_" + args.selection.stem
    output = HERE / "results" / f"disjoint_reports_{args.split}{suffix}.jsonl"
    output.parent.mkdir(exist_ok=True)
    prior = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {(row["batch"], row["policy"]) for row in prior}
    with output.open("a", encoding="utf-8") as handle:
        for batch in range(first, last):
            items = [lookup[item_id] for item_id in selection["ids"][batch * 8:(batch + 1) * 8]]
            for policy in args.policies:
                if (batch, policy) in done:
                    continue
                row = (batched(items, int(policy.split("_")[1]), repair=policy.endswith("_repair"))
                       if policy.startswith("batched") else
                       parallel_batches(items, int(policy.split("_")[2]))
                       if policy.startswith("parallel_batched") else
                       isolated(items, policy == "parallel_isolated"))
                row.update(batch=batch, split=args.split)
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                handle.flush()
                print(batch, policy, sum(task["correct"] for task in row["tasks"]),
                      row.get("tokens", sum(task.get("tokens", 0) for task in row["tasks"])),
                      row["elapsed_seconds"], flush=True)


if __name__ == "__main__":
    main()
