"""Fixed candidate-pool pilot for evidence-conditioned dynamic DAG expansion."""

import argparse
import json
import sys
import time
from dataclasses import replace
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "src"))
sys.path.insert(0, str(ROOT))
from context_dag import Action, DeepSeekClient, DynamicDAG, JSONAgent
from benchmarks.hotpotqa.run import ask, normalize
from benchmarks.browsecomp.search_index import SearchIndex, terms
from benchmarks.browsecomp.full_index import FullCorpusIndex

HERE = Path(__file__).parent
BUDGET = 32000
CLIENT_CONFIG = {}
ANSWER_SCHEMA = ('Return {"answer":"short final answer","evidence_docids":["docid",...]}. '
                 'Use only evidence found through the supplied search and read tools.')


def load_row(offset):
    return json.loads((HERE / "data" / f"row_{offset}.json").read_text(encoding="utf-8"))


def plan_leads(row, client):
    plan = ask(client,
        'You are a research planner, not an answerer. Return exactly one JSON object with only the key "leads" and an array of exactly two distinct, self-contained investigative questions. Do not give the final answer. Example shape: {"leads":["What primary source identifies the event?","Which source confirms its date?"]}.',
        f"Question: {row['query']}")
    leads = plan.get("leads", [])
    if not isinstance(leads, list) or len(leads) != 2 or not all(isinstance(x, str) and x.strip() for x in leads):
        plan = ask(client,
            'Repair the planning output. Return exactly {"leads":["question one?","question two?"]}. Both strings must be investigative questions. Do not include "answer" or any other key.',
            f"Question: {row['query']}")
        leads = plan.get("leads", [])
    if not isinstance(leads, list) or len(leads) != 2 or not all(isinstance(x, str) and x.strip() for x in leads):
        raise ValueError("planner must return exactly two research leads")
    return leads


def agent_prompt(main_question, lead, *, root=False, max_tools=4):
    task = "Solve the main question" if root else f"Investigate this lead: {lead}"
    end = ("Conclude with a JSON string containing answer and evidence_docids. " if root else
           "Yield a concise JSON string containing finding and evidence_docids. ")
    return (f"Main question: {main_question}\n{task}.\n"
            "You have search_docs(query, limit<=5) and read_docs(documents=[chunk_id,...]). "
            "Search with specific clue terms, read promising chunks, and follow newly found entities with new searches. "
            f"Use at most {max_tools} searches and {max_tools} reads in this context. Cite exact docids from read chunks. "
            + end + "Never guess from the question alone.")


def novel_probe_hits(hits, seen_docids, question):
    """Require two query terms in a new document's snippet before considering it."""
    query_terms = set(terms(question))
    minimum = min(2, len(query_terms))
    if not minimum:
        return []
    return [hit for hit in hits if hit["docid"] not in seen_docids and
            len(query_terms & set(terms(hit["snippet"]))) >= minimum]


def run_policy(row, index, client, policy, leads=None, telemetry=None, *, full_protocol=False):
    nested = policy in ("dynamic", "guarded", "selective")
    guarded = policy in ("guarded", "selective")
    selective = policy == "selective"
    root_prompt = agent_prompt(row["query"], row["query"], root=True,
                               max_tools=8 if full_protocol and policy in ("single", "single_strong") else 4)
    if full_protocol and leads:
        root_prompt += "\nQuestion-only initial leads: " + json.dumps(leads, ensure_ascii=False)
    dag = DynamicDAG(root_prompt)
    agent = JSONAgent(client)
    depth = {"root": 0, "lead_0": 1, "lead_1": 1}
    investigation_query = {"root": row["query"]}
    investigation_query.update({f"lead_{i}": lead for i, lead in enumerate(leads or [])})
    expanded = set()
    checked = set()
    candidate = {}
    calls = {"search": 0, "read": 0, "search_timeouts": 0, "spawn": 0, "gap_checks": 0,
             "budget_stops": 0, "probe_searches": 0, "gate_stop": 0,
             "gate_continue": 0, "gate_spawn": 0, "read_by_node": {}}
    if telemetry is not None:
        telemetry["dag"] = dag
        telemetry["calls"] = calls
    per_node = {}
    read_snippets = []
    strong_bootstrap = {"step": 0}

    def search_documents(query, limit, node):
        calls["search"] += 1
        per_node.setdefault(node, {"search": 0, "read": 0})["search"] += 1
        per_limit = 8 if full_protocol and policy in ("single", "single_strong") else 4
        if (per_node[node]["search"] > per_limit or
                full_protocol and calls["search"] > 8):
            return {"error": "search limit reached in this context"}
        result = index.search(query, limit)
        calls["search_timeouts"] += int("timed out" in result.get("error", ""))
        return result

    def read_documents(ids, node):
        calls["read"] += 1
        per_node.setdefault(node, {"search": 0, "read": 0})["read"] += 1
        per_limit = 8 if full_protocol and policy in ("single", "single_strong") else 4
        if (per_node[node]["read"] > per_limit or
                full_protocol and calls["read"] > 8):
            return {"error": "read limit reached in this context"}
        result = index.read(ids)
        if "error" not in result:
            calls["read_by_node"].setdefault(node, []).extend(
                result[chunk_id]["docid"] for chunk_id in ids)
            if full_protocol:
                for chunk_id in ids:
                    if len(read_snippets) >= 12:
                        break
                    chunk = result[chunk_id]
                    read_snippets.append({"node": node, "docid": chunk["docid"],
                                          "text": chunk["text"][:1200]})
        return result

    def decide(ctx):
        if policy == "single_strong" and ctx.node_id == "root" and full_protocol:
            step = strong_bootstrap["step"]
            if step == 0:
                strong_bootstrap["step"] = 1
                return Action("search_docs", query=leads[0], limit=5)
            if step == 1:
                strong_bootstrap["step"] = 2
                hits = ctx.observation.get("hits", []) if isinstance(ctx.observation, dict) else []
                if hits:
                    return Action("read_docs", documents=tuple(hit["chunk_id"] for hit in hits))
            if strong_bootstrap["step"] == 2:
                strong_bootstrap["step"] = 3
                return Action("search_docs", query=leads[1], limit=5)
            if strong_bootstrap["step"] == 3:
                strong_bootstrap["step"] = 4
                hits = ctx.observation.get("hits", []) if isinstance(ctx.observation, dict) else []
                if hits:
                    return Action("read_docs", documents=tuple(hit["chunk_id"] for hit in hits))
            if strong_bootstrap["step"] == 4:
                strong_bootstrap["step"] = 5
                dag.nodes["root"].prompt += ("\nInitial documents read for both leads: "
                                             + json.dumps(read_snippets, ensure_ascii=False))
                ctx = replace(ctx, prompt=dag.nodes["root"].prompt)
            if strong_bootstrap["step"] == 5:
                remaining = BUDGET - sum(usage.get("total_tokens", 0) for usage in client.usages)
                if remaining <= 22000 or per_node.get("root", {}).get("search", 0) >= 5:
                    calls["budget_stops"] += int(remaining <= 22000)
                    answer = ask(client, ANSWER_SCHEMA,
                        f"Main question: {row['query']}\nDocuments read: "
                        + json.dumps(read_snippets[:12], ensure_ascii=False))
                    return Action("conclude", result=json.dumps(answer, ensure_ascii=False))
        if policy not in ("single", "single_strong") and ctx.node_id == "root":
            if ctx.observation is None:
                return Action("spawn", children=tuple(
                    (f"lead_{i}", agent_prompt(row["query"], lead)) for i, lead in enumerate(leads)))
            return Action("yield")
        if ctx.observation and "completed_children" in ctx.observation:
            child_results = [notice.get("result") or ctx.store.read(notice["store_key"], ctx.node_id).value
                             for notice in ctx.observation["completed_children"]]
            merged = ask(client,
                'Return {"finding":"short finding","evidence_docids":["docid",...]}. Combine only the supplied findings; preserve exact docids.',
                f"Lead: {ctx.prompt}\nOwn earlier finding: {candidate.get(ctx.node_id, '')}\n"
                f"Child results: {json.dumps(child_results, ensure_ascii=False)}")
            return Action("yield", result=json.dumps(merged, ensure_ascii=False))
        if guarded and ctx.node_id != "root":
            remaining = BUDGET - sum(usage.get("total_tokens", 0) for usage in client.usages)
            if remaining <= 9000:
                calls["budget_stops"] += 1
                return Action("yield", result=candidate.get(ctx.node_id, '{"finding":"unverified","evidence_docids":[]}'))
        action = agent(ctx)
        if policy == "single_strong" and action.name == "search_docs" and not action.query.strip():
            answer = ask(client, ANSWER_SCHEMA,
                f"Main question: {row['query']}\nDocuments read: "
                + json.dumps(read_snippets[:12], ensure_ascii=False))
            return Action("conclude", result=json.dumps(answer, ensure_ascii=False))
        if (full_protocol and action.name in ("yield", "conclude") and
                (ctx.node_id != "root" or policy == "single")):
            node = ctx.node_id
            if not calls["read_by_node"].get(node):
                hits = ctx.observation.get("hits", []) if isinstance(ctx.observation, dict) else []
                if hits:
                    return Action("read_docs", documents=tuple(hit["chunk_id"] for hit in hits[:5]))
                searches = per_node.get(node, {}).get("search", 0)
                if searches < 2:
                    if node == "root" and leads:
                        query = leads[min(searches, len(leads) - 1)]
                    else:
                        query = investigation_query.get(node, row["query"]) if searches == 0 else row["query"]
                    return Action("search_docs", query=query, limit=5)
        if action.name == "spawn":
            return Action("yield", result="No verified finding: direct delegation unavailable")
        if ctx.node_id == "root":
            if action.name == "yield":
                return Action("conclude", result=action.result)
            return action
        if action.name in ("yield", "conclude"):
            if not nested or depth[ctx.node_id] >= 2 or ctx.node_id in expanded or ctx.node_id in checked:
                return Action("yield", result=action.result)
            candidate[ctx.node_id] = action.result
            if guarded:
                remaining = BUDGET - sum(usage.get("total_tokens", 0) for usage in client.usages)
                reserve = 18000 if ctx.node_id == "lead_0" else 12000
                if calls["spawn"] >= 1 or remaining < reserve:
                    return Action("yield", result=action.result)
            calls["gap_checks"] += 1
            evidence_excerpt = [item for item in read_snippets if item["node"] == ctx.node_id][:5]
            gap = ask(client,
                'Evaluate whether a necessary fact for this investigative lead remains unsupported by the finding and cited documents. Return {"missing":["one self-contained factual question",...]}. Give at most two independent missing questions. If the lead is adequately supported, return an empty list. Do not use any gold answer.',
                f"Lead: {ctx.prompt}\nCurrent finding: {action.result}\n"
                + (f"Documents actually read: {json.dumps(evidence_excerpt, ensure_ascii=False)}"
                   if selective else ""))
            missing = gap.get("missing", [])
            if isinstance(missing, list):
                missing = [question for question in missing[:1 if guarded else 2]
                           if isinstance(question, str) and question.strip()]
            else:
                missing = []
            if guarded:
                remaining = BUDGET - sum(usage.get("total_tokens", 0) for usage in client.usages)
                if remaining < (18000 if ctx.node_id == "lead_0" else 12000):
                    missing = []
            if selective:
                checked.add(ctx.node_id)
                if not missing:
                    calls["gate_stop"] += 1
                    return Action("yield", result=action.result)
                question = missing[0]
                calls["probe_searches"] += 1
                probe = search_documents(question, 5, ctx.node_id)
                seen = {docid for docids in calls["read_by_node"].values() for docid in docids}
                novel = novel_probe_hits(probe.get("hits", []), seen, question)
                if not novel:
                    calls["gate_stop"] += 1
                    return Action("yield", result=action.result)
                remaining = BUDGET - sum(usage.get("total_tokens", 0) for usage in client.usages)
                if remaining < (18000 if ctx.node_id == "lead_0" else 12000):
                    calls["gate_stop"] += 1
                    return Action("yield", result=action.result)
                assessment = ask(client,
                    'Classify what these search snippets offer for the missing factual question. '
                    'Return {"use":"none|direct|bridge","bridge_entity":""}. '
                    'Use direct only if a snippet appears to answer the missing question. '
                    'Use bridge only if a snippet gives a specific new entity needed for another search; '
                    'name that entity. Otherwise use none. Do not use any gold answer.',
                    f"Missing question: {question}\nNew search snippets: "
                    + json.dumps([{"docid": hit["docid"], "snippet": hit["snippet"]}
                                  for hit in novel[:3]], ensure_ascii=False))
                use = assessment.get("use")
                if use == "direct":
                    calls["gate_continue"] += 1
                    return Action("read_docs", documents=tuple(hit["chunk_id"] for hit in novel[:3]))
                bridge = str(assessment.get("bridge_entity", "")).strip()
                if use == "bridge" and bridge and calls["spawn"] < 1:
                    child_id = f"{ctx.node_id}_gap_0"
                    depth[child_id] = 2
                    investigation_query[child_id] = f"{bridge} {question}"
                    expanded.add(ctx.node_id)
                    calls["spawn"] += 1
                    calls["gate_spawn"] += 1
                    prompt = agent_prompt(row["query"], question) + f"\nBridge entity from retrieval: {bridge}."
                    return Action("spawn", children=((child_id, prompt),))
                calls["gate_stop"] += 1
                return Action("yield", result=action.result)
            if missing:
                expanded.add(ctx.node_id)
                children = []
                for i, subquestion in enumerate(missing):
                    child_id = f"{ctx.node_id}_gap_{i}"
                    depth[child_id] = 2
                    investigation_query[child_id] = subquestion
                    children.append((child_id, agent_prompt(row["query"], subquestion)))
                calls["spawn"] += 1
                return Action("spawn", children=tuple(children))
            return Action("yield", result=action.result)
        return action

    def finalizer(snapshot, store):
        findings = [{"node": node["id"], "result": node.get("result", "")}
                    for node in snapshot["nodes"] if node["status"] == "yielded" and node.get("result")]
        return json.dumps(ask(client, ANSWER_SCHEMA,
            f"Main question: {row['query']}\nFindings: {json.dumps(findings, ensure_ascii=False)}\n"
            + (f"Read evidence excerpts: {json.dumps(read_snippets, ensure_ascii=False)}"
               if full_protocol else "")),
            ensure_ascii=False)

    result = dag.run(decide, finalizer, read_documents=read_documents,
                     search_documents=search_documents, max_nodes=7, max_steps=32,
                     handoff_limit=2000)
    raw = json.loads(result.answer)
    prediction = raw if isinstance(raw, dict) else {"answer": str(raw), "evidence_docids": []}
    return prediction, result, calls


def score(prediction, row, calls):
    answer_em = int(normalize(str(prediction.get("answer", ""))) == normalize(row["answer"]))
    retrieved = {docid for docids in calls["read_by_node"].values() for docid in docids}
    evidence = {doc["docid"] for doc in row["evidence_docs"]}
    gold = {doc["docid"] for doc in row["gold_docs"]}
    cited = {str(docid) for docid in prediction.get("evidence_docids", [])}
    return {"answer_em": answer_em,
            "evidence_recall": len(retrieved & evidence) / len(evidence) if evidence else 0,
            "gold_recall": len(retrieved & gold) / len(gold) if gold else 0,
            "retrieved_docids": sorted(retrieved),
            "cited_evidence": len(cited & evidence), "evidence_count": len(evidence)}


def evaluate(row, index, policy, leads=None, plan_usages=None, *, full_protocol=False):
    client = DeepSeekClient(max_tokens=900, total_token_budget=BUDGET, **CLIENT_CONFIG)
    if plan_usages:
        client.usages.extend(plan_usages)
    start = time.perf_counter()
    result = {}
    telemetry = {}
    try:
        prediction, dag_result, calls = run_policy(
            row, index, client, policy, leads, telemetry, full_protocol=full_protocol)
        result.update(prediction=prediction, **score(prediction, row, calls),
                      nodes=len(dag_result.nodes), tool_calls=calls, events=list(dag_result.events))
    except Exception as exc:
        result["error"] = type(exc).__name__ + ": " + str(exc)
        if "dag" in telemetry:
            result.update(nodes=len(telemetry["dag"].nodes),
                          tool_calls=telemetry["calls"],
                          events=list(telemetry["dag"].events))
    result.update(calls=len(client.usages), tokens=sum(u.get("total_tokens", 0) for u in client.usages),
                  seconds=round(time.perf_counter() - start, 3))
    return result


def main():
    global BUDGET
    parser = argparse.ArgumentParser()
    parser.add_argument("--split", choices=("diagnostic", "evaluation"), required=True)
    parser.add_argument("--limit", type=int)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--selection", type=Path, default=HERE / "selection.json")
    parser.add_argument("--index-mode", choices=("candidate", "full"), default="candidate")
    parser.add_argument("--screen-plan-path", type=Path)
    parser.add_argument("--budget", type=int, default=BUDGET)
    parser.add_argument("--model", default="deepseek-flash")
    parser.add_argument("--base-url", default="https://api.deepseek.com")
    parser.add_argument("--api-key-file", type=Path)
    parser.add_argument("--policies", nargs="+", choices=("single", "single_strong", "flat", "dynamic", "guarded", "selective"),
                        default=("single", "flat", "dynamic"))
    args = parser.parse_args()
    if args.budget < 1000:
        parser.error("--budget must be at least 1000")
    BUDGET = args.budget
    CLIENT_CONFIG.update(model=args.model, base_url=args.base_url)
    if args.api_key_file:
        CLIENT_CONFIG["api_key"] = args.api_key_file.read_text(encoding="utf-8-sig").strip()
        if not CLIENT_CONFIG["api_key"]:
            parser.error("API key file is empty")
    if args.screen_plan_path and args.index_mode != "full":
        parser.error("--screen-plan-path requires --index-mode full")
    screen_plans = ({row["offset"]: row for line in args.screen_plan_path.open(encoding="utf-8")
                     if (row := json.loads(line))} if args.screen_plan_path else {})
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    offsets = selection[args.split + "_offsets"][:args.limit]
    suffix = "" if args.selection.name == "selection.json" else f"_{args.selection.stem}"
    if args.index_mode == "full":
        suffix += "_full"
    if args.budget != 32000:
        suffix += f"_b{args.budget}"
    if args.model != "deepseek-flash":
        suffix += "_" + "".join(ch if ch.isalnum() else "_" for ch in args.model)
    output = args.output or HERE / "results" / f"{args.split}{suffix}.jsonl"
    output.parent.mkdir(parents=True, exist_ok=True)
    previous = [json.loads(line) for line in output.open(encoding="utf-8")] if output.exists() else []
    def payment_blocked(record):
        return any("HTTP Error 402" in str(record.get(name, {}).get("error", ""))
                   for name in args.policies)
    done = {entry["offset"] for entry in previous if not payment_blocked(entry)}
    with output.open("a", encoding="utf-8") as handle:
        def emit(record):
            handle.write(json.dumps(record, ensure_ascii=False) + "\n")
            handle.flush()
            print(record["offset"], {name: record.get(name, {}).get("answer_em", "error")
                                    for name in args.policies}, flush=True)
        for offset in offsets:
            if offset in done:
                continue
            row = load_row(offset)
            index = SearchIndex(row) if args.index_mode == "candidate" else FullCorpusIndex()
            record = {"offset": offset, "query_id": row["query_id"], "split": args.split,
                      "index_mode": args.index_mode, "model": args.model, "base_url": args.base_url,
                      "candidate_docs": (len({d["docid"] for group in ("evidence_docs", "gold_docs", "negative_docs")
                                              for d in row[group]}) if args.index_mode == "candidate" else 100195)}
            stored_plan = screen_plans.get(offset)
            if args.screen_plan_path and (not stored_plan or not stored_plan.get("leads")):
                raise RuntimeError(f"missing question-only screen plan for offset {offset}")
            shared_leads = stored_plan["leads"] if stored_plan else None
            shared_plan_usages = ([{"total_tokens": stored_plan["plan_tokens"]}] if stored_plan else None)
            for single_policy in ("single", "single_strong"):
                if single_policy in args.policies:
                    record[single_policy] = evaluate(row, index, single_policy, shared_leads,
                                                     shared_plan_usages, full_protocol=bool(stored_plan))
                    if payment_blocked(record):
                        emit(record)
                        if isinstance(index, FullCorpusIndex):
                            index.close()
                        return
            dag_policies = [name for name in args.policies if name not in ("single", "single_strong")]
            if dag_policies:
                planner = DeepSeekClient(max_tokens=900, total_token_budget=BUDGET, **CLIENT_CONFIG)
                try:
                    leads = shared_leads if stored_plan else plan_leads(row, planner)
                    plan_usages = shared_plan_usages if stored_plan else planner.usages
                    record["plan"] = leads
                    for policy in dag_policies:
                        record[policy] = evaluate(row, index, policy, leads, plan_usages,
                                                  full_protocol=bool(stored_plan))
                        if payment_blocked(record):
                            emit(record)
                            if isinstance(index, FullCorpusIndex):
                                index.close()
                            return
                except Exception as exc:
                    for policy in dag_policies:
                        record[policy] = {"error": "planner: " + type(exc).__name__ + ": " + str(exc),
                                          "calls": len(planner.usages),
                                          "tokens": sum(u.get("total_tokens", 0) for u in planner.usages)}
                    if payment_blocked(record):
                        emit(record)
                        if isinstance(index, FullCorpusIndex):
                            index.close()
                        return
            emit(record)
            if isinstance(index, FullCorpusIndex):
                index.close()


if __name__ == "__main__":
    main()
