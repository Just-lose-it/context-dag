import threading
import unittest

from context_dag import Artifact, ContextDAG, Node


class ParallelFixedDAGTest(unittest.TestCase):
    def test_independent_successors_run_together_after_source(self):
        barrier = threading.Barrier(2, timeout=2)
        dag = ContextDAG()
        dag.add_node(Node("source", lambda ctx: Artifact("report", "data", "source")))

        def consumer(ctx):
            barrier.wait()
            artifact = ctx.read("report")
            return artifact.value if artifact else None

        dag.add_node(Node("left", consumer))
        dag.add_node(Node("right", consumer))
        dag.add_edge("source", "left")
        dag.add_edge("source", "right")
        result = dag.execute(lambda artifact, successors: "store", max_workers=2)
        self.assertEqual(result.outputs["left"], "data")
        self.assertEqual(result.outputs["right"], "data")
        self.assertEqual(sum(event["kind"] == "read" for event in result.events), 2)


if __name__ == "__main__":
    unittest.main()
