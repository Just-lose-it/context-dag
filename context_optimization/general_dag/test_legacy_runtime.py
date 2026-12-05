import json
from threading import Barrier
import unittest

from context_optimization.general_dag.legacy_runtime import run


def tool(name, **arguments):
    return {"tool_calls": [{"id": name, "type": "function", "function": {
        "name": name, "arguments": json.dumps(arguments),
    }}]}


class GeneralDAGTests(unittest.TestCase):
    def test_terminal_spawn_with_three_sources(self):
        trace = []
        both_running = Barrier(2, timeout=3)

        def model(messages, tools):
            context = json.loads(messages[1]["content"])
            if not tools:
                self.assertEqual(context["results"], {"A": "initial", "B": "first", "C": "second", "D": "combined"})
                return {"content": "final answer"}
            node = context["node"]
            if node == "A":
                return tool("spawn", result="initial", nodes=[
                    {"id": "B", "prompt": "first task", "sources": ["A"]},
                    {"id": "C", "prompt": "second task", "sources": ["A"]},
                ])
            if node in ("B", "C"):
                both_running.wait()
                if node == "B":
                    return tool("spawn", result="first", nodes=[
                        {"id": "D", "prompt": "combine the findings", "sources": ["A", "B", "C"]},
                    ])
                return tool("yield", result="second")
            if len(messages) == 2:
                return tool("read_dag", verbose=True)
            observation = json.loads(messages[-1]["content"])
            self.assertEqual(observation["source_results"], {"A": "initial", "B": "first", "C": "second"})
            return tool("yield", result="combined")

        self.assertEqual(run("task", model, trace=trace, max_workers=2), "final answer")
        starts = [event for event in trace if event["event"] == "handoff"]
        self.assertCountEqual([(event["node"], event["stage"]) for event in starts],
                              [("A", 0), ("B", 1), ("C", 1), ("D", 2)])
        d = next(event for event in starts if event["node"] == "D")
        self.assertEqual(d["sources"], ["A", "B", "C"])
        d_in_graph = next(node for node in d["graph"] if node["id"] == "D")
        self.assertEqual(d_in_graph["created_by"], "B")
        d_requests = [event for event in trace if event["event"] == "model_call" and event["node"] == "D"]
        self.assertEqual(len(d_requests), 2)
        self.assertEqual(d_requests[1]["messages"][-1]["role"], "tool")
        self.assertEqual(trace[-1], {"node": "finalizer", "event": "conclude", "result": "final answer"})

    def test_plain_response_concludes_without_finalizer(self):
        trace = []
        answer = run("task", lambda messages, tools: {"content": "direct answer"}, trace=trace)
        self.assertEqual(answer, "direct answer")
        self.assertEqual([event["node"] for event in trace if event["event"] == "model_call"], ["A"])
        self.assertEqual(trace[-1]["event"], "conclude")

    def test_future_source_is_rejected(self):
        def model(messages, tools):
            return tool("spawn", nodes=[{"id": "B", "prompt": "future task", "sources": ["B"]}])

        with self.assertRaisesRegex(ValueError, "this or an earlier stage"):
            run("task", model)

    def test_evidence_tool_returns_text_to_same_node(self):
        trace = []

        def model(messages, tools):
            if len(messages) == 2:
                calls = tool("read_dag")["tool_calls"] + tool("read_evidence", id="source1")["tool_calls"]
                return {"tool_calls": calls}
            self.assertEqual([message["tool_call_id"] for message in messages[-2:]],
                             ["read_dag", "read_evidence"])
            return {"content": json.loads(messages[-1]["content"])["text"]}

        self.assertEqual(run("task", model, evidence={"source1": "fact"}, trace=trace), "fact")
        self.assertEqual(trace[3]["output"], {"id": "source1", "text": "fact"})
