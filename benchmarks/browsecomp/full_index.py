"""Full-corpus SQLite FTS5 retrieval with bounded, query-focused document reads."""

import sqlite3
import time
from pathlib import Path
from threading import Lock

from benchmarks.browsecomp.search_index import terms

HERE = Path(__file__).parent


class FullCorpusIndex:
    def __init__(self, path=None):
        path = Path(path or HERE / "data/full_corpus.sqlite").resolve()
        if not path.exists():
            raise FileNotFoundError(path)
        self.db = sqlite3.connect(f"file:{path.as_posix()}?mode=ro", uri=True, check_same_thread=False)
        self.lock = Lock()
        self.allowed = {}

    @staticmethod
    def _best_window(document, query_terms):
        words = document.split()
        if not words:
            return 0, ""
        target = set(query_terms)
        best = (-1, 0)
        for start in range(0, len(words), 160):
            window = " ".join(words[start:start + 200])
            score = len(target & set(terms(window)))
            if score > best[0]:
                best = (score, start)
        return best[1], " ".join(words[best[1]:best[1] + 200])

    def search(self, query, limit=5):
        if not 1 <= limit <= 5:
            return {"error": "limit must be 1..5"}
        query_terms = list(dict.fromkeys(terms(query)))[:24]
        if not query_terms:
            return {"hits": []}
        match = " OR ".join(f'"{term}"' for term in query_terms)
        with self.lock:
            deadline = time.monotonic() + 20
            self.db.set_progress_handler(lambda: int(time.monotonic() > deadline), 10000)
            try:
                rows = self.db.execute(
                    "SELECT d.docid, d.text, bm25(documents_fts) AS rank "
                    "FROM documents_fts JOIN documents d ON d.rowid=documents_fts.rowid "
                    "WHERE documents_fts MATCH ? ORDER BY rank LIMIT ?",
                    (match, limit)).fetchall()
            except sqlite3.OperationalError as exc:
                if "interrupted" not in str(exc):
                    raise
                return {"error": "search timed out; use more specific terms"}
            finally:
                self.db.set_progress_handler(None, 0)
        hits = []
        for docid, document, rank in rows:
            start, window = self._best_window(document, query_terms)
            chunk_id = f"{docid}@{start}"
            self.allowed[chunk_id] = (docid, window)
            hits.append({"chunk_id": chunk_id, "docid": docid,
                         "snippet": window[:500], "score": round(-rank, 3)})
        return {"hits": hits}

    def read(self, chunk_ids):
        if not chunk_ids or len(chunk_ids) > 5:
            return {"error": "read one to five chunk IDs"}
        unknown = [chunk_id for chunk_id in chunk_ids if chunk_id not in self.allowed]
        if unknown:
            return {"error": f"unknown chunk IDs: {unknown}"}
        return {chunk_id: {"docid": self.allowed[chunk_id][0],
                           "text": self.allowed[chunk_id][1]} for chunk_id in chunk_ids}

    def close(self):
        self.db.close()
