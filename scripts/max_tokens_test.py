"""Run VAKRA's unchanged benchmark_runner.py with a cap on the length of each model reply.

Separate test, not the baseline. The cap is set in memory, so no VAKRA file changes.
Every model reply is logged with its token count and finish reason ("length" = hit the cap).

Usage: python max_tokens_test.py <max_tokens> <replies.jsonl> [benchmark_runner.py options]
       python max_tokens_test.py <max_tokens> <replies.jsonl> --check   (one test request)
"""
import json
import os
import sys
import time
from datetime import datetime

sys.path.insert(0, os.getcwd())  # run from the VAKRA folder
import benchmark_runner
from langchain_core.callbacks import BaseCallbackHandler

MAX_TOKENS, LOG = int(sys.argv[1]), sys.argv[2]


class ReplyLog(BaseCallbackHandler):
    def __init__(self):
        self.open = {}

    def write(self, run_id, **fields):
        query, start = self.open.pop(run_id, (None, time.time()))
        row = {"at": datetime.now().astimezone().isoformat(timespec="seconds"), "query": query,
               "seconds": round(time.time() - start, 1), **fields}
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(row, ensure_ascii=False) + "\n")

    def on_chat_model_start(self, serialized, messages, *, run_id, **kwargs):
        query = next((m.content for m in messages[0] if m.type == "human"), None)
        self.open[run_id] = (query, time.time())

    def on_llm_end(self, response, *, run_id, **kwargs):
        message = response.generations[0][0].message
        usage = message.usage_metadata or {}
        self.write(run_id, finish_reason=message.response_metadata.get("finish_reason"),
                   prompt_tokens=usage.get("input_tokens"), reply_tokens=usage.get("output_tokens"),
                   tool_calls=[{"name": c["name"], "args": c["args"]} for c in message.tool_calls],
                   text=message.content)

    def on_llm_error(self, error, *, run_id, **kwargs):
        self.write(run_id, error=f"{type(error).__name__}: {error}"[:300])


original = benchmark_runner.create_llm


def create_llm(*args, **kwargs):
    llm = original(*args, **kwargs)
    return llm.model_copy(update={"max_tokens": MAX_TOKENS, "callbacks": [ReplyLog()]})


benchmark_runner.create_llm = create_llm

if __name__ == "__main__":
    if sys.argv[3:] == ["--check"]:
        llm = create_llm(provider="openai", model=os.environ["MODEL"], temperature=0.0)
        reply = llm.invoke("Write the numbers from 1 to 3000, separated by spaces. Do not stop early.")
        print("finish_reason:", reply.response_metadata["finish_reason"],
              "reply_tokens:", reply.usage_metadata["output_tokens"])
    else:
        sys.argv = ["benchmark_runner.py", *sys.argv[3:]]
        benchmark_runner.main()
