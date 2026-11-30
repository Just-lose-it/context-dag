import sqlite3
import tempfile
import unittest
from pathlib import Path

from benchmarks.browsecomp.full_index import FullCorpusIndex


class FullCorpusIndexTests(unittest.TestCase):
    def test_search_and_read_require_exposed_chunk(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "test.sqlite"
            db = sqlite3.connect(path)
            db.execute("CREATE TABLE documents (rowid INTEGER PRIMARY KEY, docid TEXT, text TEXT, url TEXT)")
            db.execute("CREATE VIRTUAL TABLE documents_fts USING fts5(text, content='documents', content_rowid='rowid')")
            for docid, body in (("one", "Festival held in the city in 1900."),
                                ("two", "A different historical account.")):
                cursor = db.execute("INSERT INTO documents(docid,text,url) VALUES (?,?,?)",
                                    (docid, body, "https://example.test"))
                db.execute("INSERT INTO documents_fts(rowid,text) VALUES (?,?)",
                           (cursor.lastrowid, body))
            db.commit()
            db.close()
            index = FullCorpusIndex(path)
            hit = index.search("festival city 1900", 1)["hits"][0]
            self.assertEqual(hit["docid"], "one")
            self.assertIn("Festival", index.read([hit["chunk_id"]])[hit["chunk_id"]]["text"])
            self.assertIn("error", index.read(["two@0"]))
            index.close()


if __name__ == "__main__":
    unittest.main()
