"""Standalone Colab worker for both chat envelopes and legacy text jobs."""
import json
import re
import time
from urllib.parse import urlparse

MODEL = "Qwen/Qwen3-0.6B"
PREFIX = "vakra.tooltest.v1\n"


def decode_job(prompt):
    """Return messages, tools, structured; no model-selected code is executed."""
    if not isinstance(prompt, str):
        raise ValueError("Malformed job prompt")
    if not prompt.startswith(PREFIX):
        return [{"role": "user", "content": prompt}], [], False
    payload = json.loads(prompt[len(PREFIX):])
    if (not isinstance(payload, dict) or set(payload) != {"messages", "tools"}
            or not isinstance(payload["messages"], list) or not payload["messages"]
            or not isinstance(payload["tools"], list)):
        raise ValueError("Malformed structured job")
    return payload["messages"], payload["tools"], True


def generate(model, tokenizer, messages, tools):
    import torch

    rendered = tokenizer.apply_chat_template(
        messages, tools=tools or None, tokenize=False,
        add_generation_prompt=True, enable_thinking=False
    )
    batch = tokenizer(rendered, add_special_tokens=False, return_tensors="pt").to(model.device)
    length = batch["input_ids"].shape[1]
    if length > 8192:
        raise ValueError("Input exceeds the current 8192-token limit")
    max_new_tokens = 256
    with torch.inference_mode():
        output = model.generate(**batch, max_new_tokens=max_new_tokens, do_sample=False,
                                pad_token_id=tokenizer.eos_token_id)
    tokens = output[0, length:].tolist()
    eos = model.generation_config.eos_token_id
    eos = eos if isinstance(eos, (tuple, list)) else [eos]
    truncated = len(tokens) >= max_new_tokens and tokens[-1] not in eos
    text = tokenizer.decode(tokens, skip_special_tokens=True).strip()
    if not text:
        raise ValueError("Empty model output")
    return {"text": text, "truncated": truncated}


def result_for_job(model, tokenizer, prompt):
    messages, tools, structured = decode_job(prompt)
    reply = generate(model, tokenizer, messages, tools)
    return json.dumps(reply) if structured else reply["text"]


def run_worker(model, tokenizer, url, max_claims=4, idle_limit=30, poll_seconds=2):
    """Run a bounded Colab loop. No competing or old workers should be running."""
    import requests
    from google.colab import userdata

    url = url.rstrip("/")
    parts = urlparse(url)
    if (parts.scheme != "https"
            or not re.fullmatch(r"[a-z0-9-]+\.trycloudflare\.com", parts.netloc)
            or parts.path or parts.params or parts.query or parts.fragment):
        raise ValueError("Use the exact HTTPS origin of the current Cloudflare Quick Tunnel.")
    key = userdata.get("WORKER_API_KEY")
    if not key:
        raise ValueError("Missing Colab worker secret.")
    if max_claims < 1 or idle_limit < 1 or poll_seconds <= 0:
        raise ValueError("Worker limits must be positive.")
    done = idle = 0

    with requests.Session() as session:
        session.headers.update({"Authorization": "Bearer " + key})

        def post(path, payload=None):
            response = session.post(url + path, json=payload, timeout=20, allow_redirects=False)
            if response.status_code != 200:
                raise RuntimeError(f"Worker HTTP {response.status_code}. Check URL, key, and lease.")
            return response.json()

        print("Unified worker ready. Waiting for Azure jobs.")
        while done < max_claims and idle < idle_limit:
            job = post("/worker/claim")["job"]
            if job is None:
                idle += 1
                time.sleep(poll_seconds)
                continue
            idle = 0
            job_id = job["id"]
            token = job["claim_token"]
            # Renew immediately before generation. Current bounded model turns
            # are expected to be far shorter than the existing ten-minute lease.
            post(f"/worker/jobs/{job_id}/heartbeat", {"claim_token": token})
            start = time.monotonic()
            try:
                result = result_for_job(model, tokenizer, job["prompt"])
            except (ValueError, RuntimeError) as err:
                print(f"Job {job_id} stopped: {type(err).__name__}. "
                      "No completion sent; existing lease recovery applies.")
                raise
            response = post(f"/worker/jobs/{job_id}/complete",
                            {"claim_token": token, "result": result})
            if response["job"]["status"] != "completed":
                raise RuntimeError("Completion could not be confirmed.")
            done += 1
            print(f"Completed job {job_id} ({done}/{max_claims}) "
                  f"in {time.monotonic() - start:.2f}s")
    print("Unified worker stopped. Completed jobs:", done)
