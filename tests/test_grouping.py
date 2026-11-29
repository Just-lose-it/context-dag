import unittest

from context_dag import pair_by_shared_context


class ContextGroupingTests(unittest.TestCase):
    def test_pairs_maximize_shared_artifact_amortization(self):
        requirements = [frozenset({"a"}), frozenset({"b"}),
                        frozenset({"a"}), frozenset({"b"})]
        self.assertEqual(pair_by_shared_context(requirements, {"a": 100, "b": 20}),
                         ((0, 2), (1, 3)))

    def test_deterministic_fallback_and_singleton(self):
        requirements = [frozenset({"a"}), frozenset({"b"}), frozenset({"c"})]
        self.assertEqual(pair_by_shared_context(requirements,
                         {"a": 1, "b": 1, "c": 1}), ((0, 1), (2,)))

    def test_unknown_artifact_rejected(self):
        with self.assertRaises(KeyError):
            pair_by_shared_context([frozenset({"missing"})], {})


if __name__ == "__main__":
    unittest.main()
