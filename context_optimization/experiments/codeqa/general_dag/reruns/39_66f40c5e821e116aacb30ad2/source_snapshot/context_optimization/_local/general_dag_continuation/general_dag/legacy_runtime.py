"""Stage-based General DAG with terminal spawn and explicit context sources."""

from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from dataclasses import dataclass
import json
from threading import Lock

from context_dag import Artifact, SharedStore


GRAPH_KEY = "dag/graph"
WORKER_PROMPT = (
    "Work on your assigned subtask through reasoning and tool calls. Observe the DAG to decide your next action.\n\n"
    "read_dag: Inspect the graph; use verbose mode for source findings. Use read_evidence, when available, "
    "to inspect relevant passages and assess what to delegate.\n\n"
    "spawn: If you expect a long context or identify clear subtasks, delegate focused "
    "reading, summarization, classification, verification, or subquestions. This keeps each node's context "
    "focused and lets independent subtasks run in parallel to reduce completion time. "
    "Give each new node a unique ID, a focused prompt, relevant passage IDs or scope, and its "
    "source node IDs. Ask for brief findings, evidence IDs, and gaps. Publish verified findings in result. "
    "Spawn ends your execution. New nodes run in the next stage.\n\n"
    "yield: Stop acting and wait for the stage to finish. You may publish existing findings and gaps in result. "
    "When all remaining nodes yield, a separate finalizer combines the results.\n\n"
    "Call spawn or yield on its own after any needed reads return."
)
FINALIZER_PROMPT = (
    "Answer the original task using the work completed across the DAG. "
    "Combine complementary findings, preserve supporting evidence IDs, and identify any gap that prevents a complete answer."
)


def function_tool(name, description, properties, required):
    return {"type": "function", "function": {"name": name, "description": description,
            "parameters": {"type": "object", "properties": properties, "required": required,
                           "additionalProperties": False}}}


STRING = {"type": "string"}
TOOLS = [
    function_tool("read_dag", "Read the current graph. Verbose mode includes your source results.",
                  {"verbose": {"type": "boolean"}}, []),
    function_tool("yield", "Stop acting and wait for the stage to finish. Optionally publish existing findings.",
                  {"result": STRING}, []),
    function_tool("spawn", "End this context and create follow-up contexts for the next stage.", {
        "result": STRING,
        "nodes": {"type": "array", "minItems": 1, "items": {"type": "object",
                  "properties": {"id": STRING, "prompt": STRING,
                                 "sources": {"type": "array", "items": STRING,
                                             "description": "Existing DAG node IDs whose results the child needs (for example A). Use [] if none. Put evidence block IDs in prompt, never in sources."}},
                  "required": ["id", "prompt", "sources"], "additionalProperties": False}},
    }, ["nodes"]),
]
EVIDENCE_TOOL = function_tool("read_evidence", "Read one supplied evidence item by ID.", {"id": STRING}, ["id"])


@dataclass
class Node:
    id: str
    prompt: str
    stage: int = 0
    created_by: str | None = None
    sources: tuple[str, ...] = ()
    status: str = "pending"


def result_key(node_id):
    return f"node/{node_id}/result"


def run(task, complete, *, evidence=None, trace=None, max_nodes=12, max_turns=8, max_workers=4):
    """Run complete(messages, tools) until a worker concludes or the finalizer runs."""
    if not task.strip() or min(max_nodes, max_turns, max_workers) < 1:
        raise ValueError("Provide a task and positive node, turn, and worker limits.")
    trace = [] if trace is None else trace
    trace_lock = Lock()
    evidence = {} if evidence is None else dict(evidence)
    tools = TOOLS + ([EVIDENCE_TOOL] if evidence else [])
    store = SharedStore()
    nodes = {"A": Node("A", task)}
    frontier = [nodes["A"]]
    graph_version = 0

    def publish_graph():
        nonlocal graph_version
        graph_version += 1
        graph = [{"id": node.id, "stage": node.stage, "status": node.status,
                  "created_by": node.created_by, "sources": list(node.sources)} for node in nodes.values()]
        store.write(Artifact(GRAPH_KEY, graph, "runtime", version=graph_version))

    def read_result(source, reader):
        artifact = store.read(result_key(source), reader)
        return artifact.value if artifact is not None else None

    def encode(value):
        return json.dumps(value, ensure_ascii=False)

    def record(event):
        with trace_lock:
            trace.append(event)

    def call(node_id, messages, allowed_tools):
        request = {"node": node_id, "event": "model_call", "messages": deepcopy(messages),
                   "tools": deepcopy(allowed_tools)}
        record(request)
        reply = complete(messages, allowed_tools)
        request["response"] = deepcopy(reply)
        return reply

    def run_node(node):
        graph = store.read(GRAPH_KEY, node.id).value
        source_results = {source: read_result(source, node.id) for source in node.sources}
        initial_context = {"node": node.id, "task": node.prompt, "original_task": task,
                           "sources": list(node.sources), "evidence_ids": list(evidence)}
        record({"event": "handoff", **initial_context, "stage": node.stage,
                "graph": deepcopy(graph), "source_results": source_results})
        messages = [{"role": "system", "content": WORKER_PROMPT},
                    {"role": "user", "content": encode(initial_context)}]
        for _ in range(max_turns):
            reply = call(node.id, messages, tools)
            calls = reply.get("tool_calls") or []
            if not calls:
                answer = reply.get("content")
                if not isinstance(answer, str) or not answer.strip():
                    raise ValueError(f"{node.id} returned neither a tool call nor an answer.")
                return "conclude", {"result": answer}
            terminal = None
            messages.append({"role": "assistant", "content": reply.get("content"), "tool_calls": calls})
            for invocation in calls:
                name = invocation["function"]["name"]
                args = json.loads(invocation["function"]["arguments"])
                if not isinstance(args, dict):
                    raise ValueError(f"{name} arguments must be an object.")
                if name in ("spawn", "yield"):
                    if terminal is not None:
                        raise ValueError(f"{node.id} returned multiple terminal actions.")
                    terminal = name, args
                    continue
                if name == "read_dag":
                    observation = {"nodes": graph}
                    if args.get("verbose", False):
                        observation["source_results"] = source_results
                elif name == "read_evidence" and evidence:
                    evidence_id = args.get("id")
                    observation = ({"id": evidence_id, "text": evidence[evidence_id]}
                                   if isinstance(evidence_id, str) and evidence_id in evidence
                                   else {"error": "Unknown evidence ID."})
                else:
                    raise ValueError(f"Unknown tool: {name}")
                record({"node": node.id, "event": "observation", "tool": name, "output": observation})
                messages.append({"role": "tool", "tool_call_id": invocation["id"], "content": encode(observation)})
            if terminal is not None:
                return terminal
        raise RuntimeError(f"{node.id} exceeded its ReAct turn limit.")

    def register_children(parent, requested, stage_ids):
        if not isinstance(requested, list) or not requested or len(nodes) + len(requested) > max_nodes:
            raise ValueError("Spawn requires a non-empty list within the node limit.")
        children = []
        ids = set(nodes)
        for spec in requested:
            if not isinstance(spec, dict) or not isinstance(spec.get("id"), str) or not isinstance(spec.get("prompt"), str):
                raise ValueError("Each new node requires a string ID and prompt.")
            node_id, prompt, sources = spec["id"], spec["prompt"], spec.get("sources")
            if not node_id.strip() or node_id == "finalizer" or node_id in ids or not prompt.strip():
                raise ValueError(f"Invalid or duplicate node ID, or empty prompt: {node_id!r}")
            if (not isinstance(sources, list) or any(not isinstance(source, str) or source not in stage_ids for source in sources)
                    or len(sources) != len(set(sources))):
                raise ValueError(f"Sources for {node_id} must be unique nodes from this or an earlier stage.")
            ids.add(node_id)
            children.append(Node(node_id, prompt, parent.stage + 1, parent.id, tuple(sources)))
        nodes.update((child.id, child) for child in children)
        return children

    with ThreadPoolExecutor(max_workers=max_workers) as pool:
        while frontier:
            for node in frontier:
                node.status = "running"
            stage_ids = frozenset(nodes)
            publish_graph()
            decisions = list(pool.map(run_node, frontier))
            next_stage = []
            for node, (action, args) in zip(frontier, decisions):
                result = args.get("result")
                if result is not None and not isinstance(result, str):
                    raise ValueError("A published result must be a string.")
                if result:
                    store.write(Artifact(result_key(node.id), result, node.id))
                node.status = {"spawn": "expanded", "yield": "yielded", "conclude": "concluded"}[action]
                record({"node": node.id, "stage": node.stage, "event": action, "arguments": args})
                if action == "conclude":
                    return result
                if action == "spawn":
                    next_stage.extend(register_children(node, args.get("nodes"), stage_ids))
            frontier = next_stage

    publish_graph()
    context = {"task": task, "graph": store.read(GRAPH_KEY, "finalizer").value,
               "results": {node_id: read_result(node_id, "finalizer") for node_id in nodes}}
    messages = [{"role": "system", "content": FINALIZER_PROMPT}, {"role": "user", "content": encode(context)}]
    answer = call("finalizer", messages, []).get("content")
    if not isinstance(answer, str) or not answer.strip():
        raise ValueError("The finalizer did not return an answer.")
    record({"node": "finalizer", "event": "conclude", "result": answer})
    return answer
