"""Enqueue and wait for an inference job; do not run the model on Azure."""
import asyncio
import json
import time
from uuid import uuid4
from fastapi import HTTPException
from app.core.config import CHAT_TIMEOUT, MODEL
from app.services.tool_parser import parse_reply


async def chat_completion(queue, payload, registry, timeout=CHAT_TIMEOUT, poll=.4):
    job = await queue.add_job(payload)
    job_id = job["id"]
    deadline = asyncio.get_running_loop().time() + timeout
    while asyncio.get_running_loop().time() < deadline:
        stored = await queue.get_job(job_id)
        if not stored or stored["status"] == "failed":
            raise HTTPException(502, "Inference job missing or failed.")
        if stored["status"] == "completed":
            try:
                output = json.loads(stored["result"])
                message, reason = parse_reply(output["text"], output["truncated"], registry)
            except (ValueError, KeyError, TypeError, RecursionError) as err:
                raise HTTPException(502, "Invalid model reply. Check unified worker and tool syntax.") from err
            return {"id": "chatcmpl-" + uuid4().hex, "object": "chat.completion",
                    "model": MODEL, "created": int(time.time()),
                    "choices": [{"index": 0, "message": message, "finish_reason": reason}]}
        await asyncio.sleep(poll)
    raise HTTPException(504, "Inference timed out; job remains in queue: " + job_id)
