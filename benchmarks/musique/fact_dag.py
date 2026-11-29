"""Two evidence workers with explicit fact-to-paragraph handoff."""

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))

from context_dag import Action, DeepSeekClient, DynamicDAG
from benchmarks.hotpotqa.run import ask, passages
from benchmarks.musique.multilevel import BUDGET, plan_branches
from benchmarks.musique.run import convert, score

HERE = Path(__file__).parent


def canonical_refs(response, titles):
    refs = []
    by_number = {title.split(" ", 1)[0]: title for title in titles}
    by_bare = {}
    for title in titles:
        by_bare.setdefault(title.split(" ", 1)[-1], []).append(title)
    for fact in response.get("sp", []):
        raw = fact[0] if isinstance(fact, list) and fact else fact
        title = str(raw).strip().strip("[]")
        title = re.sub(r"\s*#\d+$", "", title)
        if title not in titles:
            match = re.match(r"^(P\d+)(?:\b|$)", title)
            title = by_number.get(match.group(1), title) if match else title
        if title not in titles and len(by_bare.get(title, [])) == 1:
            title = by_bare[title][0]
        if title in titles and [title, 0] not in refs:
            refs.append([title, 0])
    return refs


def solve(question, client, leads):
    dag = DynamicDAG("Answer the question with evidence")
    titles = {title for title, _ in question["context"]}
    findings = {}

    def decide(ctx):
        if ctx.node_id == "root":
            if ctx.observation is None:
                return Action("spawn", children=tuple(
                    (f"lead_{i}", lead) for i, lead in enumerate(leads)))
            return Action("yield")
        response = ask(client,
            'Investigate your lead using the supplied paragraphs. Return {"finding":"concise factual result",'
            '"sp":[["exact P-numbered title",0],["exact P-numbered title",0]]}. '
            'Cite exactly two distinct paragraphs: one supporting each necessary factual step in this lead. '
            'Use only paragraphs that actually establish the stated facts; do not cite topical but non-supporting text.',
            f"Main question: {question['question']}\nLead: {ctx.prompt}\nParagraphs:\n{passages(question)}")
        response["raw_sp"] = response.get("sp", [])
        response["raw_support_count"] = len(response.get("sp", []))
        response["sp"] = canonical_refs(response, titles)
        findings[ctx.node_id] = response
        return Action("yield", result=json.dumps(response, ensure_ascii=False))

    def finalizer(snapshot, store):
        answer = ask(client,
            'Combine the two investigative findings. Return {"answer":"short final answer"}. '
            'Use only supplied findings; do not invent a new fact.',
            f"Question: {question['question']}\nFindings: {json.dumps(findings, ensure_ascii=False)}")
        refs = []
        for finding in findings.values():
            for ref in finding.get("sp", []):
                if ref not in refs:
                    refs.append(ref)
        return json.dumps({"answer": answer.get("answer", ""), "sp": refs}, ensure_ascii=False)

    result = dag.run(decide, finalizer, max_nodes=3, max_steps=8)
    return json.loads(result.answer), list(result.events)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=6)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    source = [json.loads(line) for line in
              (HERE / "results/root_choice_branch_4hop3_evaluation_scale.jsonl").open(encoding="utf-8")]
    selected = sorted(source, key=lambda row: hashlib.sha256(
        ("context-dag-fact-dag-diagnostic:" + row["id"]).encode()).hexdigest())[:args.limit]
    ids = {row["id"] for row in selected}
    lookup = {item["id"]: item for line in (HERE / "data/musique_ans_v1.0_dev.jsonl").open(encoding="utf-8")
              if (item := json.loads(line))["id"] in ids}
    output = args.output or HERE / "results/fact_dag_diagnostic.jsonl"
    previous = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    done = {row["id"] for row in previous if "error" not in row}
    with output.open("a", encoding="utf-8") as handle:
        for prior in selected:
            if prior["id"] in done:
                continue
            item = lookup[prior["id"]]
            question = convert(item)
            client = DeepSeekClient(max_tokens=1200, total_token_budget=BUDGET)
            row = {"id": prior["id"], "single": {k: prior["single"].get(k) for k in
                   ("answer_em", "support_em", "joint_em", "tokens")}}
            try:
                leads = plan_branches(question, client)
                prediction, events = solve(question, client, leads)
                row.update(prediction=prediction, **score(prediction, item),
                           worker_refs=len(prediction.get("sp", [])), events=events)
            except Exception as exc:
                row["error"] = type(exc).__name__ + ": " + str(exc)
            row["calls"] = len(client.usages)
            row["tokens"] = sum(u.get("total_tokens", 0) for u in client.usages)
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            handle.flush()
            print(prior["id"], "single", row["single"]["joint_em"],
                  "fact_dag", row.get("joint_em", "error"), flush=True)
            if "HTTP Error 402" in row.get("error", ""):
                return


if __name__ == "__main__":
    main()
