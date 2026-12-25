"""One function-call smoke test for the existing Qwen3 Azure + Colab setup.

Colab: import this module. Azure: execute it from the project root.
Never put API keys in this file. No model-selected code is executed here.
"""
import json
import re
import time
from uuid import uuid4

MODEL = "Qwen/Qwen3-0.6B"
PREFIX = "vakra.tooltest.v1\n"
TOOL = {"type": "function", "function": {
    "name": "multiply_numbers", "description": "Multiply two integers.",
    "parameters": {"type": "object", "properties": {
        "a": {"type": "integer"}, "b": {"type": "integer"}},
        "required": ["a", "b"], "additionalProperties": False}}}
QUESTION = "Use the multiply_numbers tool to multiply 17 and 23."
SYSTEM = ("Call multiply_numbers exactly once. After receiving the tool result, "
          "reply with the product only. Do not call another tool.")
MESSAGES = [{"role": "system", "content": SYSTEM}, {"role": "user", "content": QUESTION}]


def validate_args(args):
    if (not isinstance(args, dict) or set(args) != {"a", "b"} or
        any(type(a) is not int or abs(a) > 10**6 for a in args.values())):
        raise ValueError("Expected exactly two small integers, a and b.")
    return args


def parse_reply(text, truncated=False):
    """Translate a single native Qwen tool call into an assistant message."""
    text = text.strip()
    if not text:
        raise ValueError("Empty model output.")

    # Accept a complete bare JSON function request as well.
    if "<tool_call" not in text and "</tool_call>" not in text:
        try:
            candidate = json.loads(text)
        except json.JSONDecodeError:
            candidate = None

        if isinstance(candidate, dict) and set(candidate) == {"name", "arguments"}:
            text = "<tool_call>\n" + text + "\n</tool_call>"

    if truncated:
        if "<tool_call" in text or "</tool_call" in text:
            raise ValueError("Truncated tool call.")
        return {"role": "assistant", "content": text}, "length"
    if "<tool_call" not in text and "</tool_call" not in text:
        return {"role": "assistant", "content": text}, "stop"
    match = re.fullmatch(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S)
    if not match:
        raise ValueError("Expected a single complete tool call.")
    call = json.loads(match[1])
    if not isinstance(call, dict) or call.get("name") != "multiply_numbers":
        raise ValueError("Unrecognized function.")
    args = validate_args(call.get("arguments"))
    return {"role": "assistant", "content": None, "tool_calls": [{
        "id": "call_" + uuid4().hex, "type": "function", "function": {
            "name": "multiply_numbers", "arguments": json.dumps(args)}}]}, "tool_calls"


def generate(model, tokenizer, messages, tools):
    import torch
    rendered = tokenizer.apply_chat_template(
        messages, tools=tools, tokenize=False, add_generation_prompt=True,
        enable_thinking=False)
    batch = tokenizer(rendered, add_special_tokens=False, return_tensors="pt").to(model.device)
    length = batch["input_ids"].shape[1]
    if length > 4096:
        raise ValueError("Smoke test input exceeds 4096 tokens.")
    with torch.inference_mode():
        output = model.generate(**batch, max_new_tokens=128, do_sample=False,
                                pad_token_id=tokenizer.eos_token_id)
    tokens = output[0, length:].tolist()
    eos = model.generation_config.eos_token_id
    eos = eos if isinstance(eos, (tuple, list)) else [eos]
    truncated = len(tokens) >= 128 and tokens[-1] not in eos
    return {"text": tokenizer.decode(tokens, skip_special_tokens=True), "truncated": truncated}


def check_final(message, reason):
    answer = message.get("content") or ""
    if reason != "stop" or not re.fullmatch(r"391[.]?", answer.strip()):
        raise ValueError("Expected 391 alone, with no second call. Received " + repr(answer[:200])
                         + " (" + reason + ")")
    print("PASS — one tool call, result 391, final answer:", answer.strip())


def execute_test_tool(message):
    """The test harness only allows this exact operation. It never uses eval."""
    calls = message.get("tool_calls") or []
    if len(calls) != 1 or calls[0]["function"]["name"] != "multiply_numbers":
        raise ValueError("Expected a single multiply_numbers request.")
    args = validate_args(json.loads(calls[0]["function"]["arguments"]))
    if args != {"a": 17, "b": 23}:
        raise ValueError("Wrong tool arguments: " + repr(args))
    result = args["a"] * args["b"]
    print("Validated tool request:", args, "->", result)
    return {"role": "tool", "tool_call_id": calls[0]["id"], "content": str(result)}


def local_check(model, tokenizer, raw_response=None):
    """No network. Reuse a previous response or generate a new first turn."""
    if raw_response is None:
        first = generate(model, tokenizer, MESSAGES, [TOOL])
        raw_response = first["text"]
    call, reason = parse_reply(raw_response)
    if reason != "tool_calls":
        raise ValueError("Expected a tool call. Received " + repr(raw_response[:200]))
    result = execute_test_tool(call)
    reply = generate(model, tokenizer, MESSAGES + [call, result], [TOOL])
    check_final(*parse_reply(**reply))


def serve_two(model, tokenizer, url, seconds=150):
    """Interactive Colab smoke test only. Run on a queue with no unrelated jobs."""
    from google.colab import userdata
    from urllib.parse import urlparse
    import requests
    url = url.rstrip("/")
    parts = urlparse(url)
    if parts.scheme != "https" or not re.fullmatch(r"[a-z0-9-]+\.trycloudflare\.com", parts.netloc) or parts.path or parts.params or parts.query or parts.fragment:
        raise ValueError("Use the exact HTTPS origin from your current Quick Tunnel.")
    key = userdata.get("WORKER_API_KEY")
    if not key:
        raise ValueError("Missing Colab worker secret.")
    headers = {"Authorization": "Bearer " + key}

    def post(path, payload=None):
        response = requests.post(url + path, headers=headers, json=payload,
                                 timeout=15, allow_redirects=False)
        if response.status_code != 200:
            raise RuntimeError(f"Worker HTTP {response.status_code}. Check tunnel, key or lease.")
        return response.json()

    deadline = time.monotonic() + seconds
    done = 0
    print("Waiting for two Azure jobs. Start the Azure client now.")
    while done < 2 and time.monotonic() < deadline:
        job = post("/worker/claim")["job"]
        if job is None:
            time.sleep(2)
            continue
        if not job["prompt"].startswith(PREFIX):
            raise RuntimeError("Unrelated job claimed. Left unfinished until its lease expires. "
                               "Use an empty test queue.")
        payload = json.loads(job["prompt"][len(PREFIX):])
        reply = generate(model, tokenizer, payload["messages"], payload["tools"])
        response = post("/worker/jobs/" + job["id"] + "/complete",
                        {"claim_token": job["claim_token"], "result": json.dumps(reply)})
        if response["job"]["status"] != "completed":
            raise RuntimeError("Completion could not be confirmed.")
        done += 1
        print("Completed model turn", done, "for job", job["id"])
    print("Worker stopped. Completed turns:", done, "/ 2")


def build_gateway(add_job, get_job, auth):
    import asyncio
    from fastapi import FastAPI, HTTPException, Depends
    api = FastAPI(title="VAKRA multiplication test", docs_url=None, redoc_url=None,
                  openapi_url=None)

    @api.post("/v1/chat/completions", dependencies=[Depends(auth)])
    async def chat(body: dict):
        def reject(message):
            raise HTTPException(422, message)

        supported = {"messages", "tools", "model", "stream", "tool_choice",
                     "temperature", "n", "parallel_tool_calls"}
        if set(body) - supported:
            reject("Unsupported fields: " + ", ".join(sorted(set(body) - supported)))
        if (body.get("model") != MODEL or body.get("stream", False) is not False
            or body.get("temperature", 0) not in (0, None) or body.get("n", 1) != 1
            or body.get("tool_choice", "auto") not in ("auto", None)
            or body.get("parallel_tool_calls", False) is not False):
            reject("Only the deterministic, non-streaming single tool test is supported.")
        tools, messages = body.get("tools"), body.get("messages")
        if not (isinstance(tools, list) and len(tools) == 1 and isinstance(tools[0], dict)
                and tools[0].get("type") == "function" and isinstance(tools[0].get("function"), dict)
                and tools[0]["function"].get("name") == "multiply_numbers"):
            reject("Only multiply_numbers is available for this test.")
        if not isinstance(messages, list) or not messages:
            reject("Missing messages.")
        roles = [m.get("role") if isinstance(m, dict) else None for m in messages]
        if roles[:1] == ["system"]:
            roles = roles[1:]
        if roles not in (["user"], ["user","assistant","tool"]):
            reject("Expected one question, optionally followed by one call and its result.")
        if any(not isinstance(m.get("content"),str) for m in messages if m["role"] != "assistant"):
            reject("Only text content is supported.")
        if roles[-1] == "tool":
            try:
                calls = messages[-2]["tool_calls"]
                if len(calls) != 1 or not calls[0]["id"] or calls[0]["id"] != messages[-1]["tool_call_id"]:
                    reject("Mismatched call ID.")
                fn = calls[0]["function"]
                if fn["name"] != "multiply_numbers":
                    reject("Unexpected previous call.")
                validate_args(json.loads(fn["arguments"]))
            except (TypeError, ValueError, KeyError, IndexError):
                reject("Invalid previous function call.")
        payload = PREFIX + json.dumps({"messages": messages, "tools": tools})
        if len(payload) > 16000:
            reject("Test payload too large.")
        job = await add_job(payload)
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            stored = await get_job(job["id"])
            if not stored or stored["status"] == "failed":
                raise HTTPException(502, "Queue job missing or failed.")
            if stored["status"] == "completed":
                try:
                    output = json.loads(stored["result"])
                    message, reason = parse_reply(output["text"], output["truncated"])
                except (KeyError, ValueError, TypeError, AttributeError) as err:
                    raise HTTPException(502, "Invalid model reply. Check worker version and tool syntax.") from err
                return {"object":"chat.completion","id":"chatcmpl-" + uuid4().hex,
                        "model": MODEL, "created": int(time.time()),
                        "choices":[{"index":0,"message":message,"finish_reason":reason}]}
            await asyncio.sleep(.4)
        raise HTTPException(504, "Timed out. Job remains in queue: " + job["id"])
    return api


if __name__ == "__main__":
    import uvicorn
    from app.main import require_client_auth
    from app.db.queue import add_job, get_job
    uvicorn.run(build_gateway(add_job, get_job, require_client_auth),
                host="127.0.0.1", port=8001)
