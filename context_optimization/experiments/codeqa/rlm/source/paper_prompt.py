"""Run one original benchmark example using pinned official RLM code and full wire logs."""
import argparse
import ast
import hashlib
import html
import json
import os
from pathlib import Path
import re
import sys
import threading
import time

ROOT = Path(__file__).resolve().parent
COMMIT = "18a936836103b62ed35770ed7001c22f114aea9a"
sys.path.insert(0, str(ROOT / "vendor" / f"rlm-{COMMIT}"))
from bs4 import BeautifulSoup
import openai
from rlm import RLM
from rlm.logger import RLMLogger
from rlm.core.types import QueryMetadata


def paper_prompt(context):
    soup = BeautifulSoup((ROOT / "sources/paper_v3.html").read_text(encoding="utf-8"), "html.parser")
    matches = [x for x in soup.select("div.ltx_listing")
               if "You are tasked with answering a query with associated context." in x.get_text()
               and "that can recursively query sub-LLMs" in x.get_text()]
    if not matches:
        raise ValueError("Cannot extract published RLM system prompt")
    prompt = matches[0].get_text()
    prompt = prompt[prompt.index("You are tasked"):].strip()
    prompt = prompt.replace("‘‘‘", "```").replace("’’’", "```")
    metadata = QueryMetadata(context)
    for key in ["context_type", "context_total_length", "context_lengths"]:
        prompt = prompt.replace("{" + key + "}", str(getattr(metadata, key)))
    return prompt


def evaluate(name, answer, gold):
    if name == "oolong_pairs":
        pairs = {tuple(map(int, x)) for x in re.findall(r"\((\d+),\s*(\d+)\)", answer)}
        expected = {tuple(map(int, re.findall(r"\d+", x))) for x in gold}
        matched = len(pairs & expected)
        return dict(metric="pair_set_f1", f1=2 * matched / (len(pairs) + len(expected)) if pairs or expected else 1,
                    predicted_pairs=len(pairs), gold_pairs=len(expected), matched=matched)
    if name == "oolong":
        expected = ast.literal_eval(gold)[0]
        phrases = re.findall("more common than|less common than|same frequency as", answer.lower())
        return dict(metric="comparison_exact", correct=bool(phrases and phrases[-1] == expected), expected=expected)
    if name == "browsecomp":
        return dict(metric="normalized_name_match", correct=all(w.lower() in answer.lower() for w in gold.split() if w != "Camille"),
                    expected=gold, note="Middle name optional, consistent with paper's accepted Maria Dalmacio; no LLM judge.")
    return dict(metric="exact", correct=answer.strip().strip("\"'") == str(gold), expected=gold)


def make_view(out):
    calls = [json.loads(x) for x in (out / "api_calls.jsonl").read_text(encoding="utf-8").splitlines()]
    events = [json.loads(x) for x in (out / "execution.jsonl").read_text(encoding="utf-8").splitlines()]
    content = ["<!doctype html><meta charset='utf-8'><title>RLM 实际轨迹</title><style>body{font:16px system-ui;max-width:1200px;margin:40px auto;background:#f7f8fa;color:#19232d}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:white;padding:18px;border:1px solid #ddd}summary{padding:12px;cursor:pointer}details{margin:12px 0}</style>",
               "<h1>RLM 实际轨迹</h1><p>真实主调用、子调用、代码与执行结果。思考模式关闭。展开查看完整内容。</p>"]
    for x in sorted(calls + events, key=lambda x: (x.get("started", 0), x.get("type", ""))):
        title = f"{x.get('type')} {x.get('call_id', '')} · {x.get('role', '')} · {x.get('duration', 0):.2f}s"
        content.append(f"<details><summary>{html.escape(title)}</summary><pre>{html.escape(json.dumps(x, ensure_ascii=False, indent=2))}</pre></details>")
    (out / "trajectory.html").write_text("\n".join(content), encoding="utf-8")


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("dataset", choices=["s_niah", "oolong", "oolong_pairs", "codeqa", "browsecomp"])
    args = parser.parse_args()
    sample = json.loads((ROOT / "samples" / f"{args.dataset}.json").read_text(encoding="utf-8"))
    out = ROOT / "runs" / (args.dataset + "_" + time.strftime("%Y%m%d_%H%M%S"))
    out.mkdir(parents=True, exist_ok=False)
    prompt = paper_prompt(sample["context"])
    (out / "system_prompt.txt").write_text(prompt, encoding="utf-8")
    config = dict(dataset=args.dataset, model="DeepSeek-V4.1-Flash", sub_model="DeepSeek-V4.1-Flash",
                  base_url="https://llmapi.paratera.com/v1", thinking={"type": "disabled"},
                  code_commit=COMMIT, max_depth=1, max_iterations=30, environment="local",
                  sampling="provider defaults; thinking explicitly disabled per user",
                  paper="https://arxiv.org/html/2512.24601v3", context_sha256=sample["context_sha256"],
                  provenance=sample["provenance"], limitations=sample["limitations"] + [
                      "Models replaced by DeepSeek as requested; not a full original-model reproduction.",
                      "30 iterations and 20000-character REPL output limit are official code defaults; paper iteration cap not specified.",
                      "Public paper-era code snapshot is not asserted to be the private evaluation harness."],
                  system_prompt_sha256=hashlib.sha256(prompt.encode()).hexdigest())
    (out / "config.json").write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")
    lock = threading.Lock()
    counter = 0

    def log(filename, event):
        with lock, (out / filename).open("a", encoding="utf-8") as f:
            f.write(json.dumps(event, ensure_ascii=False, default=str) + "\n")

    def begin(kw):
        nonlocal counter
        with lock:
            counter += 1
            call_id = counter
        started = time.time()
        kw["extra_body"] = {**kw.get("extra_body", {}), "thinking": {"type": "disabled"}}
        role = "root" if any(m["role"] == "system" for m in kw["messages"]) else "sub"
        log("api_calls.jsonl", dict(type="api_start", call_id=call_id, role=role, started=started, request=kw))
        return call_id, started, role

    def finish(meta, response=None, error=None):
        call_id, started, role = meta
        event = dict(type="api_error" if error else "api_complete", call_id=call_id,
                     role=role, started=started, duration=time.time()-started)
        if error:
            event["error"] = str(error)
        else:
            event["response"] = response.model_dump(mode="json")
        log("api_calls.jsonl", event)

    create = openai.resources.chat.completions.Completions.create
    acreate = openai.resources.chat.completions.AsyncCompletions.create

    def traced_create(client, *a, **kw):
        meta = begin(kw)
        try:
            response = create(client, *a, **kw)
            finish(meta, response=response)
            return response
        except Exception as error:
            finish(meta, error=error)
            raise

    async def traced_acreate(client, *a, **kw):
        meta = begin(kw)
        try:
            response = await acreate(client, *a, **kw)
            finish(meta, response=response)
            return response
        except Exception as error:
            finish(meta, error=error)
            raise

    openai.resources.chat.completions.Completions.create = traced_create
    openai.resources.chat.completions.AsyncCompletions.create = traced_acreate
    from rlm.environments.local_repl import LocalREPL
    execute = LocalREPL.execute_code

    def traced_execute(env, code):
        started = time.time()
        log("execution.jsonl", dict(type="code_start", started=started, code=code))
        result = execute(env, code)
        values = {}
        for key, value in env.locals.items():
            if not key.startswith("_") and key != "context" and isinstance(value, (str, int, float, bool, list, dict, tuple)):
                values[key] = repr(value)[:20000]
        log("execution.jsonl", dict(type="code_complete", started=started, duration=time.time()-started,
                                    code=code, stdout=result.stdout, stderr=result.stderr,
                                    variables=values, variable_snapshot_limit=20000))
        return result

    LocalREPL.execute_code = traced_execute
    logger = RLMLogger(log_dir=str(out), file_name="official")
    start = time.time()
    try:
        rlm = RLM(backend="openai", backend_kwargs=dict(model_name=config["model"],
                  api_key=os.environ["PARATERA_API_KEY"], base_url=config["base_url"]),
                  environment="local", environment_kwargs={}, max_depth=1, max_iterations=30,
                  custom_system_prompt=prompt, logger=logger, verbose=False)
        result = rlm.completion(sample["context"], root_prompt=sample["question"])
        answer = str(result.response)
        (out / "answer.txt").write_text(answer, encoding="utf-8")
        summary = dict(status="completed", duration=time.time()-start, api_calls=counter,
                       evaluation=evaluate(args.dataset, answer, sample["gold"]),
                       usage=result.usage_summary.to_dict(), answer_preview=answer[:1000])
    except Exception as error:
        summary = dict(status="failed", duration=time.time()-start, api_calls=counter,
                       error=f"{type(error).__name__}: {error}")
        import traceback
        (out / "error.txt").write_text(traceback.format_exc(), encoding="utf-8")
    finally:
        (out / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2), encoding="utf-8")
        if (out / "api_calls.jsonl").exists() and (out / "execution.jsonl").exists():
            make_view(out)
    print(str(out), flush=True)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)


if __name__ == "__main__":
    main()
