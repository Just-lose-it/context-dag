import json
import unittest
from unittest.mock import patch

from benchmarks.musique.multilevel import dag_policy


class RootChoiceTest(unittest.TestCase):
    def setUp(self):
        self.question = {"question": "Which answer?", "context": [("P0 A", ["A fact."])]}

    def test_root_can_conclude_without_spawning(self):
        with patch("benchmarks.musique.multilevel.single", return_value={"answer": "A", "sp": []}):
            prediction, nodes, counts, events = dag_policy(
                self.question, object(), ["lead A", "lead B"], nested=False, root_spawn=False)
        self.assertEqual(prediction["answer"], "A")
        self.assertEqual(nodes, 1)
        self.assertFalse(any(event["action"] == "spawn" for event in events))

    def test_root_can_spawn_two_workers(self):
        class WorkerClient:
            def __call__(self, messages):
                return json.dumps({"action": "yield", "result": "evidence"})

        with patch("benchmarks.musique.multilevel.ask", return_value={"answer": "A", "sp": []}):
            prediction, nodes, counts, events = dag_policy(
                self.question, WorkerClient(), ["lead A", "lead B"], nested=False, root_spawn=True)
        self.assertEqual(prediction["answer"], "A")
        self.assertEqual(nodes, 3)
        self.assertEqual(sum(event["action"] == "spawn" for event in events), 1)


if __name__ == "__main__":
    unittest.main()
