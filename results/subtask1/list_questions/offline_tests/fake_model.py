"""A scripted stand-in for the model server, to test the whole pipeline of the list questions without a model.

It follows the reference path of each question, then answers with the 3 values of the preview, as the real model did in
earlier runs. Asked to use get_full_column, it reads the column and answers with all values. So it shows that the
pipeline works and what the check can reach at best; it says nothing about how a real model behaves.

With a number as the last argument it stops after that many requests, like a lost Colab session.

Usage (from the VAKRA folder, in its environment): python fake_model.py <port> <data folder> <requests.jsonl> [number]
"""
import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

PORT, DATA, LOG = int(sys.argv[1]), Path(sys.argv[2]), Path(sys.argv[3])
START, STOP, answered = time.time(), int(sys.argv[4]) if len(sys.argv) > 4 else None, []
OUT = {r["output"][0]["query"]: r["output"][0] for p in (DATA / "capability_1_bi_apis/output").glob("*.json") for r in json.loads(p.read_text())}


def first_json(text):
    try:
        return json.JSONDecoder().raw_decode(text)[0]  # the sentence of variant B stands after the JSON
    except ValueError:
        return None


def reply(body):
    messages = body["messages"]
    human = [m for m in messages if m["role"] == "user"]
    steps = OUT[human[0]["content"]]["sequence"]["tool_call"][1:]
    results = [m["content"] for m in messages if m["role"] == "tool"]
    column = steps[-1]["arguments"]["key_name"]
    if len(human) > 1:  # the check asked for the full column
        last = first_json(results[-1])
        if "values" in last:
            return None, "All values: " + "; ".join(map(str, last["values"]))
        if "error" in last:
            return None, "The column could not be read."
        return ("get_full_column", {"data_label": last["handle"], "key_name": column}), None
    if len(results) < len(steps):
        label = first_json(results[-1])["handle"] if results else messages[0]["content"].split('available as handle: "')[1].split('"')[0]
        step = steps[len(results)]
        args = {k: v for k, v in step["arguments"].items() if k not in ("data", "data_source")}
        return (step["name"], {"data_label": label, **args}), None
    return None, "; ".join(map(str, first_json(results[-1])["key_details"][0]["first_3_values"]))


class Handler(BaseHTTPRequestHandler):
    def send(self, text, kind="application/json"):
        data = text.encode()
        self.send_response(200)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        if self.path.endswith("/metrics"):
            return self.send(f"process_start_time_seconds {START}\nvllm:generation_tokens_total 0\nvllm:num_requests_running 0\n", "text/plain")
        self.send(json.dumps({"data": [{"id": "Qwen/Qwen2.5-7B-Instruct-AWQ", "max_model_len": 32768}]}))

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        answered.append(1)
        if STOP and len(answered) > STOP:
            os._exit(0)
        call, text = reply(body)
        with open(LOG, "a", encoding="utf-8") as f:
            f.write(json.dumps(body) + "\n")
        message = {"role": "assistant", "content": text}
        if call:
            message["tool_calls"] = [{"id": f"call-{len(body['messages'])}", "type": "function",
                                      "function": {"name": call[0], "arguments": json.dumps(call[1])}}]
        self.send(json.dumps({"id": "x", "object": "chat.completion", "created": 0, "model": body["model"],
                              "choices": [{"index": 0, "message": message, "finish_reason": "tool_calls" if call else "stop"}],
                              "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2}}))

    def log_message(self, *_):
        pass


ThreadingHTTPServer(("127.0.0.1", PORT), Handler).serve_forever()
