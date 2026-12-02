"""Run one saved original OOLONG sample through the General DAG."""

from getpass import getpass
from datetime import datetime
import json
from pathlib import Path
import sys
from threading import Lock
import time

REPO = Path(__file__).resolve().parents[3]
sys.path[:0] = [str(REPO), str(REPO / "src")]
from context_optimization.general_dag.demo import model_client
from context_optimization.general_dag.runtime import run


def main():
    sample_path = REPO.parent / "rlm/reproduction/samples/oolong.json"
    sample = json.loads(sample_path.read_text(encoding="utf-8"))
    lines = sample["context"].splitlines(keepends=True)
    width = (len(lines) + 7) // 8
    evidence = {f"block_{i // width + 1:02d}": "".join(lines[i:i + width])
                for i in range(0, len(lines), width)}
    assert "".join(evidence.values()) == sample["context"]
    task = (sample["question"] + "\n\nThe supplied dataset contains 3,182 questions and "
            f"{len(sample['context']):,} characters, stored in {len(evidence)} consecutive blocks.\n"
            + sample["context"].split("Date:", 1)[0])
    key = getpass("Paratera API key: ").strip()
    client = model_client(key, "DeepSeek-V4.1-Flash", max_tokens=8192)
    trace = []
    timings = []
    lock = Lock()

    def complete(messages, tools):
        node = json.loads(messages[1]["content"]).get("node", "finalizer")
        started = time.time()
        print(f"Starting {node}", flush=True)
        reply = client(messages, tools)
        ended = time.time()
        actions = [call["function"]["name"] for call in reply.get("tool_calls") or []]
        with lock:
            timings.append(dict(node=node, started=started, ended=ended, actions=actions))
        print(f"Finished {node}: {actions or ['plain response']}", flush=True)
        return reply

    record = dict(task=task, evidence=evidence, provenance=sample["provenance"],
                  context_sha256=sample["context_sha256"], model="DeepSeek-V4.1-Flash",
                  limits=dict(max_nodes=12, max_turns=8, max_workers=4, max_tokens=8192), events=trace,
                  timings=timings, adaptation="Complete context split losslessly into eight line-aligned blocks.")
    stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
    output = Path(__file__).with_name(f"oolong_primitives_trace_{stamp}.json")
    with output.open("x", encoding="utf-8") as stream:
        try:
            record["answer"] = run(task, complete, evidence=evidence, trace=trace)
            print(record["answer"], flush=True)
        except Exception as exc:
            record["error"] = str(exc)
            raise
        finally:
            record["gold_for_evaluation_only"] = sample["gold"]
            json.dump(record, stream, ensure_ascii=False, indent=2)


if __name__ == "__main__":
    main()
