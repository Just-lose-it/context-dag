import unittest

from benchmarks.musique.fact_dag import canonical_refs


class FactDagReferenceTest(unittest.TestCase):
    def test_canonical_refs_accepts_known_title_variants_and_drops_unknown(self):
        titles = {"P3 Portugal", "P7 Ottoman Empire"}
        response = {"sp": [["Portugal #0", 0], ["P7", 0],
                           ["P3 Portugal", 0], ["Thailand #0", 0]]}
        self.assertEqual(canonical_refs(response, titles),
                         [["P3 Portugal", 0], ["P7 Ottoman Empire", 0]])


if __name__ == "__main__":
    unittest.main()
