import json
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from benchmarks.browsecomp.search_index import SearchIndex
from benchmarks.browsecomp.run import novel_probe_hits, run_policy, score


class StubClient:
    def __init__(self):
        self.calls = 0

    def __call__(self, messages):
        self.calls += 1
        if self.calls == 1:
            return json.dumps({"action": "search_docs", "query": "orbit origin", "limit": 1})
        if self.calls == 2:
            return json.dumps({"action": "read_docs", "documents": ["c0"]})
        return json.dumps({"action": "conclude", "result": json.dumps(
            {"answer": "Mars", "evidence_docids": ["d1"]})})


class EarlyYieldClient:
    def __call__(self, messages):
        if messages[0]["content"].startswith('Return {"answer"'):
            return json.dumps({"answer": "Mars", "evidence_docids": ["d1"]})
        return json.dumps({"action": "yield", "result": "unverified"})


class SelectiveClient:
    def __init__(self, probe_use):
        self.probe_use = probe_use
        self.usages = []

    def __call__(self, messages):
        self.usages.append({"total_tokens": 100})
        system = messages[0]["content"]
        if system.startswith('Return {"answer"'):
            return json.dumps({"answer": "Mars", "evidence_docids": []})
        if system.startswith("Evaluate whether"):
            return json.dumps({"missing": ["missing clue"]})
        if system.startswith("Classify what"):
            return json.dumps({"use": self.probe_use, "bridge_entity": "new entity"})
        if system.startswith('Return {"finding"'):
            return json.dumps({"finding": "unverified", "evidence_docids": []})
        return json.dumps({"action": "yield", "result": "unverified"})


class SelectiveIndex:
    def search(self, query, limit=5):
        docid = "d3" if "missing" in query else "d2" if "beta" in query else "d1"
        return {"hits": [{"chunk_id": docid, "docid": docid,
                          "snippet": query + " example", "score": 1.0}]}

    def read(self, ids):
        return {docid: {"docid": docid, "text": "Relevant " + docid} for docid in ids}


class BrowseCompPilotTest(unittest.TestCase):
    def test_search_read_and_score(self):
        document = {"docid": "d1", "text": "The orbit origin in this example is Mars.", "url": ""}
        row = {"query": "What is the orbit origin?", "answer": "Mars",
               "evidence_docs": [document], "gold_docs": [document], "negative_docs": []}
        index = SearchIndex(row)
        prediction, result, calls = run_policy(row, index, StubClient(), "single")
        self.assertEqual(prediction["answer"], "Mars")
        self.assertEqual(calls["read_by_node"]["root"], ["d1"])
        self.assertEqual(score(prediction, row, calls)["evidence_recall"], 1)
        self.assertEqual([event["action"] for event in result.events[:2]],
                         ["search_docs", "read_docs"])

    def test_full_protocol_requires_each_worker_to_read_before_yield(self):
        document = {"docid": "d1", "text": "The orbit origin in this example is Mars.", "url": ""}
        distractor = {"docid": "d2", "text": "An orbit origin example used for comparison.", "url": ""}
        row = {"query": "What is the orbit origin?", "answer": "Mars",
               "evidence_docs": [document], "gold_docs": [document], "negative_docs": [distractor]}
        _, _, calls = run_policy(row, SearchIndex(row), EarlyYieldClient(), "flat",
                                 leads=["orbit origin", "Mars origin"], full_protocol=True)
        self.assertEqual(set(calls["read_by_node"]), {"lead_0", "lead_1"})
        self.assertEqual(set(calls["read_by_node"]["lead_0"]), {"d1", "d2"})
        self.assertEqual(calls["search"], 2)
        self.assertEqual(calls["read"], 2)

    def test_novel_probe_requires_query_overlap(self):
        hits = [{"docid": "old", "snippet": "missing clue", "chunk_id": "old"},
                {"docid": "new", "snippet": "missing clue evidence", "chunk_id": "new"},
                {"docid": "irrelevant", "snippet": "missing only", "chunk_id": "irrelevant"}]
        self.assertEqual([hit["docid"] for hit in novel_probe_hits(hits, {"old"}, "missing clue")], ["new"])

    def test_selective_continues_in_current_node_for_direct_evidence(self):
        row = {"query": "planet origin", "answer": "Mars", "evidence_docs": [],
               "gold_docs": [], "negative_docs": []}
        _, _, calls = run_policy(row, SelectiveIndex(), SelectiveClient("direct"), "selective",
                                 leads=["alpha", "beta"], full_protocol=True)
        self.assertEqual(calls["gate_continue"], 1)
        self.assertEqual(calls["gate_spawn"], 0)
        self.assertIn("d3", calls["read_by_node"]["lead_0"])
        self.assertEqual(calls["probe_searches"], 2)

    def test_selective_spawns_only_for_bridge_evidence(self):
        row = {"query": "planet origin", "answer": "Mars", "evidence_docs": [],
               "gold_docs": [], "negative_docs": []}
        _, _, calls = run_policy(row, SelectiveIndex(), SelectiveClient("bridge"), "selective",
                                 leads=["alpha", "beta"], full_protocol=True)
        self.assertEqual(calls["gate_spawn"], 1)
        self.assertEqual(calls["spawn"], 1)
        self.assertIn("lead_0_gap_0", calls["read_by_node"])

    def test_strong_single_sees_both_leads_before_answering(self):
        seen = []
        def complete(messages):
            seen.append(messages)
            return json.dumps({"action": "conclude", "result": json.dumps(
                {"answer": "Mars", "evidence_docids": []})})
        complete.usages = []
        row = {"query": "planet origin", "answer": "Mars", "evidence_docs": [],
               "gold_docs": [], "negative_docs": []}
        _, _, calls = run_policy(row, SelectiveIndex(), complete, "single_strong",
                                 leads=["alpha", "beta"], full_protocol=True)
        self.assertEqual(calls["search"], 2)
        self.assertEqual(calls["read"], 2)
        self.assertEqual(set(calls["read_by_node"]["root"]), {"d1", "d2"})
        self.assertIn("d1", seen[0][1]["content"])
        self.assertIn("d2", seen[0][1]["content"])

    def test_strong_single_ends_repeated_searches_with_evidence_answer(self):
        class LoopingClient:
            def __init__(self):
                self.usages = []
            def __call__(self, messages):
                self.usages.append({"total_tokens": 100})
                if messages[0]["content"].startswith('Return {"answer"'):
                    return json.dumps({"answer": "Mars", "evidence_docids": []})
                return json.dumps({"action": "search_docs", "query": "alpha", "limit": 5})
        row = {"query": "planet origin", "answer": "Mars", "evidence_docs": [],
               "gold_docs": [], "negative_docs": []}
        prediction, _, calls = run_policy(row, SelectiveIndex(), LoopingClient(), "single_strong",
                                          leads=["alpha", "beta"], full_protocol=True)
        self.assertEqual(prediction["answer"], "Mars")
        self.assertEqual(calls["search"], 5)
        self.assertEqual(calls["read"], 2)

    def test_strong_single_recovers_from_empty_search_query(self):
        class EmptySearchClient:
            def __init__(self):
                self.usages = []
            def __call__(self, messages):
                self.usages.append({"total_tokens": 100})
                if messages[0]["content"].startswith('Return {"answer"'):
                    return json.dumps({"answer": "Mars", "evidence_docids": []})
                return json.dumps({"action": "search_docs", "query": "", "limit": 5})
        row = {"query": "planet origin", "answer": "Mars", "evidence_docs": [],
               "gold_docs": [], "negative_docs": []}
        prediction, _, calls = run_policy(row, SelectiveIndex(), EmptySearchClient(), "single_strong",
                                          leads=["alpha", "beta"], full_protocol=True)
        self.assertEqual(prediction["answer"], "Mars")
        self.assertEqual(calls["search"], 2)
        self.assertEqual(calls["read"], 2)


if __name__ == "__main__":
    unittest.main()
