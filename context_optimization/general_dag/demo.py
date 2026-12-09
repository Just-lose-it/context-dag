"""Run the General DAG and save a local JSON trace when requested."""

import argparse
from getpass import getpass
import json
import os
from pathlib import Path
from urllib.request import Request, urlopen

from .runtime import run


def model_client(api_key, model, *, on_usage=None, max_tokens=2048):
    def complete(messages, tools):
        request = {"model": model, "messages": messages, "temperature": 0, "max_tokens": max_tokens,
                   "thinking": {"type": "disabled"}}
        if tools:
            request.update(tools=tools, tool_choice="auto")
        response = Request("https://llmapi.paratera.com/v1/chat/completions",
                           data=json.dumps(request).encode(), headers={"Content-Type": "application/json",
                                                                       "Authorization": f"Bearer {api_key}"})
        with urlopen(response, timeout=60) as connection:
            payload = json.load(connection)
        if on_usage is not None:
            on_usage(payload.get("usage") or {})
        choice = payload["choices"][0]
        message = dict(choice["message"])
        if choice.get("finish_reason") == "length":
            message["_truncated"] = True
        return message

    return complete


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("task", help="original task as one argument")
    parser.add_argument("--model", default="DeepSeek-V4.1-Flash")
    parser.add_argument("--evidence", type=Path, help="optional JSON object mapping stable evidence IDs to text")
    parser.add_argument("--trace", type=Path, help="new JSON file for messages, observations, and handoffs")
    args = parser.parse_args()
    try:
        evidence = json.loads(args.evidence.read_text(encoding="utf-8")) if args.evidence else {}
        if not isinstance(evidence, dict) or any(not isinstance(text, str) for text in evidence.values()):
            raise ValueError("Evidence must be a JSON object mapping IDs to strings.")
        key = (os.getenv("PARATERA_API_KEY") or getpass("Paratera API key: ")).strip()
        if not key:
            raise ValueError("A Paratera API key is required.")
        record = {"task": args.task, "model": args.model, "evidence": evidence, "events": []}
        if args.trace:
            with args.trace.open("x", encoding="utf-8") as output:
                try:
                    record["answer"] = run(args.task, model_client(key, args.model), evidence=evidence,
                                           trace=record["events"])
                finally:
                    json.dump(record, output, ensure_ascii=False, indent=2)
        else:
            record["answer"] = run(args.task, model_client(key, args.model), evidence=evidence,
                                   trace=record["events"])
        print(record["answer"])
    except (ValueError, OSError, RuntimeError) as exc:
        parser.exit(1, f"{exc}\n")


if __name__ == "__main__":
    main()
