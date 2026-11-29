"""Non-oracle shared-report routing against broadcast, oracle, and monolith."""

import argparse
import hashlib
import json
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import Artifact, ContextDAG, DeepSeekClient, Node, RoutingDecision
from benchmarks.hotpotqa.run import ask, normalize
from benchmarks.routing.live import report

HERE = Path(__file__).parent


def make_tasks(shared, locals_, batch_index):
    negatives = [p for p in shared["paragraphs"] if not p["is_supporting"]]
    local_shared = negatives[0]
    tasks = []
    for item in locals_:
        step = item["question_decomposition"][0]
        paragraph = next(p for p in item["paragraphs"] if p["idx"] == step["paragraph_support_idx"])
        tasks.append({"id": item["id"], "question": step["question"],
                      "local": f"[{paragraph['title']}] {paragraph['paragraph_text']}",
                      "answers": [step["answer"]], "needs_shared": False})
    tasks.append({"id": shared["id"], "question": shared["question"],
                  "local": f"[{local_shared['title']}] {local_shared['paragraph_text']}",
                  "answers": [shared["answer"], *shared["answer_aliases"]],
                  "needs_shared": True})
    position = int(hashlib.sha256(f"context-dag-on-demand-position:{batch_index}".encode()).hexdigest(), 16) % 8
    tasks.insert(position, tasks.pop())
    return tasks, position


def correct(answer, task):
    return int(normalize(str(answer)) in {normalize(str(value)) for value in task["answers"]})


def run_dag(tasks, shared, position, policy, *, extended=False):
    dag = ContextDAG()
    shared_report = report(shared)
    titles = [p["title"] for p in shared["paragraphs"]]
    dag.add_node(Node("source", lambda ctx: Artifact(
        "shared_report", shared_report, "source",
        readers=frozenset(f"consumer_{i}" for i in range(8)))))
    metrics = []

    def consumer(i, task):
        def answer(ctx):
            client = DeepSeekClient(max_tokens=550 if extended else 300)
            decision = None
            error = None
            prediction = None
            evidence_valid = None
            output_chars = 0
            shared_text = ctx.inbox[0].value if ctx.inbox else ""
            try:
                if policy in ("on_demand", "parallel_on_demand"):
                    choice = ask(client,
                        'Return {"read":true_or_false}. Decide whether answering the question requires the full shared report. '
                        'Use the local passage when it establishes the answer; read the full report if necessary facts are missing. '
                        'The report title list is only a preview. Do not answer the question.',
                        f"Question: {task['question']}\nLocal passage: {task['local']}\n"
                        f"Shared report titles: {json.dumps(titles, ensure_ascii=False)}")
                    if not isinstance(choice.get("read"), bool):
                        raise ValueError("read decision must be boolean")
                    decision = choice["read"]
                    if decision:
                        artifact = ctx.read("shared_report")
                        shared_text = artifact.value if artifact else ""
                if policy in ("fused_on_demand", "parallel_fused_on_demand"):
                    response = ask(client,
                        'Use only the local passage. If it clearly supports the exact answer, return '
                        '{"read":false,"answer":"short entity or phrase"}. If the passage does '
                        'not establish the answer, return {"read":true,"answer":""}. '
                        'Do not guess from outside knowledge. Keep an answer concise.',
                        f"Question: {task['question']}\nLocal passage: {task['local']}")
                    if not isinstance(response.get("read"), bool):
                        raise ValueError("fused read decision must be boolean")
                    decision = response["read"]
                    if decision:
                        artifact = ctx.read("shared_report")
                        shared_text = artifact.value if artifact else ""
                        response = ask(client,
                            'Answer using the supplied report. Return '
                            '{"answer":"short entity or phrase"}. Do not add explanation.',
                            f"Question: {task['question']}\nLocal passage: {task['local']}\n"
                            f"Shared report: {shared_text}")
                else:
                    response = ask(client,
                        ('Answer using supplied text. Return {"answer":"short answer",'
                         '"evidence":"short exact quote from supplied text",'
                         '"reason":"80 to 100 words explaining the answer and how the quote supports it"}. '
                         'Give a substantive, task-specific explanation.' if extended else
                         'Answer using supplied text. Return {"answer":"short answer"}.'),
                        f"Question: {task['question']}\nLocal passage: {task['local']}\n"
                        f"Shared report: {shared_text}")
                prediction = response.get("answer", "")
                if extended:
                    quote = str(response.get("evidence", ""))
                    evidence_valid = bool(quote) and quote in task["local"] + shared_text
                    output_chars = len(json.dumps(response, ensure_ascii=False))
            except Exception as exc:
                error = type(exc).__name__ + ": " + str(exc)
            metrics.append({"position": i, "task_id": task["id"], "needs_shared": task["needs_shared"],
                            "read_decision": decision, "prediction": prediction,
                            "evidence_valid": evidence_valid, "output_chars": output_chars,
                            "correct": correct(prediction, task) if error is None else 0,
                            "error": error, "calls": len(client.usages),
                            "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in client.usages),
                            "tokens": sum(u.get("total_tokens", 0) for u in client.usages)})
            return prediction
        return answer

    for i, task in enumerate(tasks):
        node_id = f"consumer_{i}"
        dag.add_node(Node(node_id, consumer(i, task)))
        dag.add_edge("source", node_id)
    def route(artifact, successors):
        return {"broadcast": "push",
                "oracle_targeted": RoutingDecision("push", frozenset({f"consumer_{position}"})),
                "on_demand": "store", "parallel_on_demand": "store",
                "fused_on_demand": "store", "parallel_fused_on_demand": "store"}[policy]
    started = time.perf_counter()
    result = dag.execute(route, max_workers=8 if policy in
                         ("parallel_on_demand", "parallel_fused_on_demand") else 1)
    metrics.sort(key=lambda row: row["position"])
    return {"policy": policy, "tasks": metrics,
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "report_chars": len(shared_report),
            "reads": sum(event["kind"] == "read" for event in result.events),
            "delivered_to": next(event["delivered_to"] for event in result.events if event["kind"] == "route")}


def run_monolith(tasks, shared, *, extended=False):
    client = DeepSeekClient(max_tokens=2400 if extended else 1200)
    started = time.perf_counter()
    predictions = [None] * 8
    evidence_valid = [None] * 8
    output_chars = [0] * 8
    error = None
    try:
        response = ask(client,
            ('Answer eight independent questions using the supplied local passages and shared report. '
             'Return {"answers":[{"answer":"short answer","evidence":"short exact quote from supplied text",'
             '"reason":"80 to 100 words explaining the answer and quote"},...]}. '
             'Give one substantive, task-specific object per task in order.' if extended else
             'Answer eight independent questions using the supplied local passages and shared report. '
             'Return {"answers":["short answer 0",...,"short answer 7"]} in task order.'),
            f"Shared report:\n{report(shared)}\nTasks: " + json.dumps(
                [{"question": t["question"], "local": t["local"]} for t in tasks], ensure_ascii=False))
        values = response.get("answers", [])
        if not isinstance(values, list) or len(values) != 8:
            raise ValueError("monolith must return eight answers")
        if extended:
            if not all(isinstance(value, dict) for value in values):
                raise ValueError("monolith must return eight answer objects")
            predictions = [value.get("answer", "") for value in values]
            evidence_valid = [bool(value.get("evidence")) and
                              str(value["evidence"]) in tasks[i]["local"] + report(shared)
                              for i, value in enumerate(values)]
            output_chars = [len(json.dumps(value, ensure_ascii=False)) for value in values]
        else:
            predictions = values
    except Exception as exc:
        error = type(exc).__name__ + ": " + str(exc)
    metrics = [{"task_id": task["id"], "needs_shared": task["needs_shared"],
                "prediction": predictions[i], "correct": correct(predictions[i], task) if error is None else 0,
                "evidence_valid": evidence_valid[i], "output_chars": output_chars[i],
                "error": error} for i, task in enumerate(tasks)]
    return {"policy": "monolith", "tasks": metrics, "calls": len(client.usages),
            "elapsed_seconds": round(time.perf_counter() - started, 3),
            "prompt_tokens": sum(u.get("prompt_tokens", 0) for u in client.usages),
            "tokens": sum(u.get("total_tokens", 0) for u in client.usages),
            "report_chars": len(report(shared))}


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("diagnostic", "evaluation"), required=True)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--selection", type=Path, default=HERE / "selection_on_demand.json")
    parser.add_argument("--extended", action="store_true")
    parser.add_argument("--policies", nargs="+", choices=("broadcast", "oracle_targeted", "on_demand",
                        "parallel_on_demand", "fused_on_demand", "parallel_fused_on_demand",
                        "monolith"),
                        default=("broadcast", "oracle_targeted", "on_demand", "monolith"))
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    start = 0 if args.split == "diagnostic" else selection["diagnostic_batches"]
    end = selection["diagnostic_batches"] if args.split == "diagnostic" else len(selection["shared_ids"])
    ids = set(selection["shared_ids"] + selection["local_ids"])
    lookup = {item["id"]: item for line in (HERE.parent / "musique/data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    suffix = "" if args.selection.name == "selection_on_demand.json" else "_" + args.selection.stem
    if args.extended:
        suffix += "_extended"
    output = args.output or HERE / "results" / f"on_demand_{args.split}{suffix}.jsonl"
    output.parent.mkdir(parents=True, exist_ok=True)
    previous = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {(row["batch"], row["policy"]) for row in previous if not any(
        "HTTP Error 402" in str(task.get("error", "")) for task in row["tasks"])}
    with output.open("a", encoding="utf-8") as handle:
        for batch in range(start, end):
            shared = lookup[selection["shared_ids"][batch]]
            locals_ = [lookup[item_id] for item_id in selection["local_ids"][batch * 7:(batch + 1) * 7]]
            tasks, position = make_tasks(shared, locals_, batch)
            for policy in args.policies:
                if (batch, policy) in done:
                    continue
                row = (run_monolith(tasks, shared, extended=args.extended) if policy == "monolith" else
                       run_dag(tasks, shared, position, policy, extended=args.extended))
                row.update(batch=batch, split=args.split, shared_id=shared["id"], reader_position=position)
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
                handle.flush()
                print(batch, policy, sum(t["correct"] for t in row["tasks"]),
                      row["tokens"] if "tokens" in row else sum(t["tokens"] for t in row["tasks"]),
                      flush=True)
                if any("HTTP Error 402" in str(task.get("error", "")) for task in row["tasks"]):
                    return


if __name__ == "__main__":
    main()
