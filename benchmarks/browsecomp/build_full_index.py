"""Build a resumable SQLite FTS5 index over the entire pinned public corpus.

The corpus is public; decrypted questions and labels are never used for indexing.
"""

import argparse
import sqlite3
import time
from pathlib import Path

import pyarrow.parquet as parquet

HERE = Path(__file__).parent
CORPUS_REVISION = "b27b02bc3e45511b8b82a13e6f90ce761df726f6"
EXPECTED_SHARDS = 7


def create_schema(db):
    db.execute("PRAGMA journal_mode=DELETE")
    db.execute("PRAGMA synchronous=NORMAL")
    db.execute("PRAGMA cache_size=-131072")
    db.execute("CREATE TABLE IF NOT EXISTS metadata (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
    old = db.execute("SELECT value FROM metadata WHERE key='corpus_revision'").fetchone()
    if old and old[0] != CORPUS_REVISION:
        raise RuntimeError("existing index uses a different corpus revision")
    db.execute("INSERT OR IGNORE INTO metadata VALUES ('corpus_revision', ?)", (CORPUS_REVISION,))
    db.execute("CREATE TABLE IF NOT EXISTS documents (rowid INTEGER PRIMARY KEY, docid TEXT UNIQUE NOT NULL, text TEXT NOT NULL, url TEXT)")
    db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS documents_fts USING fts5(text, content='documents', content_rowid='rowid', tokenize='porter unicode61')")
    db.execute("CREATE TABLE IF NOT EXISTS indexed_groups (shard INTEGER NOT NULL, row_group INTEGER NOT NULL, PRIMARY KEY (shard, row_group))")
    db.commit()


def build(limit_shards):
    data = HERE / "data" / "corpus" / "data"
    output = HERE / "data" / "full_corpus.sqlite"
    db = sqlite3.connect(output)
    create_schema(db)
    started = time.perf_counter()
    for shard in range(limit_shards):
        path = data / f"train-{shard:05d}-of-{EXPECTED_SHARDS:05d}.parquet"
        if not path.exists():
            raise FileNotFoundError(path)
        source = parquet.ParquetFile(path)
        for group in range(source.num_row_groups):
            if db.execute("SELECT 1 FROM indexed_groups WHERE shard=? AND row_group=?",
                          (shard, group)).fetchone():
                continue
            records = source.read_row_group(group).to_pylist()
            with db:
                for row in records:
                    cursor = db.execute("INSERT OR IGNORE INTO documents(docid,text,url) VALUES (?,?,?)",
                                        (str(row["docid"]), row["text"], row["url"]))
                    if cursor.rowcount:
                        db.execute("INSERT INTO documents_fts(rowid,text) VALUES (?,?)",
                                   (cursor.lastrowid, row["text"]))
                db.execute("INSERT INTO indexed_groups VALUES (?,?)", (shard, group))
            if (group + 1) % 5 == 0 or group + 1 == source.num_row_groups:
                print("shard", shard, "group", group + 1, "/", source.num_row_groups,
                      "documents", db.execute("SELECT COUNT(*) FROM documents").fetchone()[0],
                      "elapsed_s", round(time.perf_counter() - started, 1), flush=True)
    count = db.execute("SELECT COUNT(*) FROM documents").fetchone()[0]
    print("indexed_documents", count, "expected", 100195, "database", output, flush=True)
    db.close()
    if limit_shards == EXPECTED_SHARDS and count != 100195:
        raise RuntimeError("full corpus document count mismatch")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit-shards", type=int, default=EXPECTED_SHARDS)
    args = parser.parse_args()
    if not 1 <= args.limit_shards <= EXPECTED_SHARDS:
        raise ValueError("limit-shards must be 1..7")
    build(args.limit_shards)


if __name__ == "__main__":
    main()
