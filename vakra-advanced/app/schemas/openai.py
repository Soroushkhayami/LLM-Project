"""Validate the supported subset of OpenAI-style chat requests."""
import json
from fastapi import HTTPException
from app.core.config import MODEL, PREFIX, MAX_CHAT_PAYLOAD
from app.services.tool_parser import NAME, registry_for, strict_json


def reject(message):
    raise HTTPException(422, message)


def validate_history(messages):
    """Allow serial tool cycles; each tool response must match its preceding call.

    Historic calls may reference tools not in the current selection. They are
    context only, never executable requests. Only new calls use the current registry.
    """
    pending = None
    ids = set()
    seen_user = False
    last_role = None
    for m in messages:
        if not isinstance(m, dict):
            reject("Each message must be an object")
        role = m.get("role")
        if pending and role != "tool":
            reject("Missing response to previous tool call")
        if role in ("system", "user"):
            if set(m) != {"role","content"} or not isinstance(m.get("content"),str):
                reject("System and user messages require role and string content")
            if role == "system" and seen_user:
                reject("System messages must precede the conversation")
            if role == "user":
                seen_user = True
        elif role == "assistant":
            if not seen_user or set(m) - {"role","content","tool_calls"}:
                reject("Invalid assistant message")
            calls = m.get("tool_calls")
            content = m.get("content")
            if calls is None or calls == []:
                if not isinstance(content,str):
                    reject("Assistant content must be text without tool calls")
            else:
                if content is not None and not isinstance(content,str):
                    reject("Invalid assistant tool-call content")
                if not isinstance(calls,list) or len(calls)!=1:
                    reject("Only one tool call per assistant turn is supported")
                try:
                    c = calls[0]
                    cid = c["id"]
                    fn = c["function"]
                    name = fn["name"]
                    if (not isinstance(cid,str) or not cid or len(cid)>256 or cid in ids
                            or c["type"]!="function" or not isinstance(name,str)
                            or not NAME.fullmatch(name)
                            or not isinstance(strict_json(fn["arguments"]),dict)):
                        reject("Invalid historic tool call")
                    ids.add(cid)
                    pending = (cid,name)
                except (KeyError,TypeError,ValueError,IndexError,RecursionError):
                    reject("Invalid historic tool call")
        elif role == "tool":
            if (not pending or m.get("tool_call_id")!=pending[0]
                    or m.get("name",pending[1])!=pending[1]
                    or not isinstance(m.get("content"),str)
                    or set(m)-{"role","content","tool_call_id","name"}):
                reject("Tool message does not match the previous call")
            pending = None
        else:
            reject("Unsupported message role")
        last_role = role
    if pending:
        reject("Missing tool result")
    if not seen_user or last_role not in ("user","tool"):
        reject("Expected a user question or completed tool result")


def encode_request(body):
    supported = {"messages","tools","model","stream","tool_choice",
                 "temperature","n","parallel_tool_calls"}
    if set(body)-supported:
        reject("Unsupported fields: "+", ".join(sorted(set(body)-supported)))
    if (body.get("model")!=MODEL or body.get("stream",False) is not False
            or body.get("temperature",0) not in (0,None)
            or type(body.get("n",1)) is not int or body.get("n",1)!=1
            or body.get("tool_choice","auto") not in ("auto",None)
            or body.get("parallel_tool_calls",False) is not False):
        reject("Only deterministic, non-streaming single-choice requests are supported")
    tools = body.get("tools")
    if tools is None:
        tools = []
    messages = body.get("messages")
    if not isinstance(messages,list) or not messages or len(messages)>128:
        reject("Expected 1–128 history messages")
    if not isinstance(tools,list):
        reject("tools must be a list")
    try:
        payload = PREFIX+json.dumps({"messages":messages,"tools":tools},allow_nan=False)
    except (TypeError,ValueError,RecursionError):
        reject("Invalid JSON payload")
    if len(payload)>MAX_CHAT_PAYLOAD:
        reject("Chat payload too large")
    # Keep the original text-only request contract, including assistant text.
    if not tools and not any(isinstance(m,dict) and
                             (m.get("role")=="tool" or "tool_calls" in m) for m in messages):
        for m in messages:
            if (not isinstance(m,dict) or set(m)!={"role","content"}
                    or m.get("role") not in ("system","user","assistant")
                    or not isinstance(m.get("content"),str)):
                reject("Text-only messages require role and string content")
    else:
        validate_history(messages)
    try:
        registry = registry_for(tools)
    except (ValueError,RecursionError) as err:
        reject(str(err))
    return payload, registry
