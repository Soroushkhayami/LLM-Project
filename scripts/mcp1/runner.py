"""Run VAKRA's unchanged benchmark_runner.py, log every model reply, and optionally cap the reply length.

The cap and the logging are set in memory, so no VAKRA file changes. "none" sends no limit (the new baseline).
Two logs are written to <log folder>:
  replies.jsonl  full text, tool calls, token counts and finish reason of each reply ("length" = cut off by a limit)
  http.jsonl     status of each HTTP request to the model, including the ones the client retries (such as a 524)
A reply lost to a 524 or to the 300 s limit never reaches the client, so its text cannot be logged.

Usage (from the VAKRA folder): python runner.py <none|max_tokens> <log folder> [benchmark_runner.py options]
"""
import json
import logging
import os
import re
import sys
import time
from datetime import datetime
from pathlib import Path

sys.path.insert(0, os.getcwd())  # run from the VAKRA folder
import benchmark_runner
from langchain_core.callbacks import BaseCallbackHandler

MAX_TOKENS = None if sys.argv[1] == "none" else int(sys.argv[1])
LOGS = Path(sys.argv[2])
ATTEMPT = datetime.now().astimezone().isoformat(timespec="seconds")  # separates a resumed run from the first one
current = {"query": None}  # questions run one after another


def write(name, **fields):
    row = {"attempt": ATTEMPT, "at": datetime.now().astimezone().isoformat(timespec="seconds"), **fields}
    with open(LOGS / name, "a", encoding="utf-8") as f:
        f.write(json.dumps(row, ensure_ascii=False) + "\n")


class ReplyLog(BaseCallbackHandler):
    def __init__(self):
        self.open = {}

    def finish(self, run_id, **fields):
        query, start = self.open.pop(run_id, (None, time.time()))
        write("replies.jsonl", query=query, seconds=round(time.time() - start, 1), **fields)

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        current["query"] = next((m.content for m in messages[0] if m.type == "human"), None)
        self.open[run_id] = (current["query"], time.time())

    def on_llm_end(self, response, *, run_id, **kwargs):
        message = response.generations[0][0].message
        usage = message.usage_metadata or {}
        self.finish(run_id, finish_reason=message.response_metadata.get("finish_reason"),
                    prompt_tokens=usage.get("input_tokens"), reply_tokens=usage.get("output_tokens"),
                    tool_calls=[{"name": c["name"], "args": c["args"]} for c in message.tool_calls],
                    invalid_tool_calls=[{"name": c["name"], "args": c["args"]} for c in message.invalid_tool_calls],
                    text=message.content)

    def on_llm_error(self, error, *, run_id, **kwargs):
        self.finish(run_id, error=f"{type(error).__name__}: {error}"[:500])


class HttpLog(logging.Handler):
    """The OpenAI client retries failed requests silently; its debug log is the only trace of them."""

    def emit(self, record):
        text = record.getMessage()
        if m := re.match(r"HTTP Response: \w+ (\d{3})", text):
            write("http.jsonl", query=current["query"], status=int(m[1]))
        elif m := re.match(r"Encountered exception: (\w+)", text):
            write("http.jsonl", query=current["query"], status=None, error=m[1])


original = benchmark_runner.create_llm


def create_llm(*args, **kwargs):
    return original(*args, **kwargs).model_copy(update={"max_tokens": MAX_TOKENS, "callbacks": [ReplyLog()]})


if __name__ == "__main__":
    benchmark_runner.create_llm = create_llm
    client = logging.getLogger("openai._base_client")
    client.setLevel(logging.DEBUG)
    client.addHandler(HttpLog())
    sys.argv = ["benchmark_runner.py", *sys.argv[3:]]
    benchmark_runner.main()
