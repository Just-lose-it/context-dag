"""Extract only frozen obfuscated query rows from pinned Parquet shards."""

import argparse
import gc
import json
import sys
from pathlib import Path

import pyarrow.parquet as parquet

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT))
from benchmarks.browsecomp.download import decrypt

HERE = Path(__file__).parent
REVISION = "144cff8e35b5eaef7e526346aa60774a9deb941f"


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--selection", type=Path, required=True)
    parser.add_argument("--limit-shards", type=int, default=6)
    args = parser.parse_args()
    selection = json.loads(args.selection.read_text(encoding="utf-8"))
    if selection["revision"] != REVISION:
        raise RuntimeError("query revision differs from local Parquet shards")
    wanted = set(selection["diagnostic_offsets"] + selection["evaluation_offsets"])
    base = 0
    if not 1 <= args.limit_shards <= 6:
        raise ValueError("limit-shards must be 1..6")
    for shard in range(args.limit_shards):
        path = HERE / "data/queries/data" / f"test-{shard:05d}-of-00006.parquet"
        source = parquet.ParquetFile(path)
        end = base + source.metadata.num_rows
        offsets = sorted(offset for offset in wanted if base <= offset < end)
        if offsets:
            table = source.read()
            for offset in offsets:
                record = decrypt(table.slice(offset - base, 1).to_pylist()[0])
                record["_offset"] = offset
                output = HERE / "data" / f"row_{offset}.json"
                if output.exists():
                    old = json.loads(output.read_text(encoding="utf-8"))
                    if old["query_id"] != record["query_id"]:
                        raise RuntimeError(f"offset mapping mismatch: {offset}")
                else:
                    output.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
            print("shard", shard, "offsets", len(offsets), "range", base, end - 1, flush=True)
            del table
            gc.collect()
        base = end
    if args.limit_shards == 6 and (base != 830 or not all(
            (HERE / "data" / f"row_{offset}.json").exists() for offset in wanted)):
        raise RuntimeError("not all frozen query rows were extracted")
    print("available", sum((HERE / "data" / f"row_{offset}.json").exists() for offset in wanted),
          "of", len(wanted), "frozen rows", flush=True)


if __name__ == "__main__":
    main()
