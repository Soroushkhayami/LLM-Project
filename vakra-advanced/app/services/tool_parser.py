"""Validate model requests against the current request's registered tools.

The gateway only translates and validates tool calls; it never executes tools.
"""
import json
import re
from uuid import uuid4

from jsonschema import Draft202012Validator
from jsonschema.exceptions import SchemaError, ValidationError
from referencing import Registry
from referencing.exceptions import Unresolvable

NAME = re.compile(r"[A-Za-z0-9_-]{1,64}\Z")


def strict_json(text):
    def pairs(items):
        result = {}
        for key, value in items:
            if key in result:
                raise ValueError("Duplicate JSON key")
            result[key] = value
        return result

    def constant(_):
        raise ValueError("Non-finite JSON number")

    return json.loads(text, object_pairs_hook=pairs, parse_constant=constant)


def check_local_refs(node, depth=0):
    if depth > 32:
        raise ValueError("Schema nesting too deep")
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("$ref", "$dynamicRef", "$recursiveRef"):
                if not isinstance(value, str) or not value.startswith("#"):
                    raise ValueError("Only local schema references are supported")
            if key == "$schema" and value not in (
                "https://json-schema.org/draft/2020-12/schema",
                "https://json-schema.org/draft/2020-12/schema#"
            ):
                raise ValueError("Only JSON Schema Draft 2020-12 is supported")
            check_local_refs(value, depth+1)
    elif isinstance(node, list):
        for value in node:
            check_local_refs(value, depth+1)


def registry_for(tools):
    if not isinstance(tools, list) or len(tools) > 32:
        raise ValueError("Expected at most 32 registered tools")
    registry = {}
    for tool in tools:
        if (not isinstance(tool, dict) or tool.get("type") != "function"
                or set(tool) != {"type", "function"}):
            raise ValueError("Expected function tool definitions")
        fn = tool["function"]
        if not isinstance(fn, dict) or set(fn) - {"name","description","parameters","strict"}:
            raise ValueError("Unsupported function definition")
        name, schema = fn.get("name"), fn.get("parameters")
        if not isinstance(name, str) or not NAME.fullmatch(name) or name in registry:
            raise ValueError("Invalid or duplicate function name")
        if "description" in fn and not isinstance(fn["description"], str):
            raise ValueError("Function description must be text")
        if fn.get("strict") not in (False, None):
            raise ValueError("Constrained generation (strict=true) is unsupported")
        if not isinstance(schema, dict) or schema.get("type", "object") != "object":
            raise ValueError("Function parameters must be an object schema")
        check_local_refs(schema)
        try:
            Draft202012Validator.check_schema(schema)
        except (SchemaError, RecursionError, TypeError, ValueError, re.error) as err:
            raise ValueError("Invalid function parameter schema") from err
        # The empty Registry has no retrieval callback: no remote schema access.
        registry[name] = Draft202012Validator(schema, registry=Registry())
    return registry


def validate_call(name, args, registry):
    if not isinstance(name, str) or name not in registry:
        raise ValueError("Model requested an unregistered function")
    if not isinstance(args, dict):
        raise ValueError("Function arguments must be a JSON object")
    try:
        # Validates nested schemas, required fields, types, enums, etc.
        # JSON Schema format annotations are not enforced.
        registry[name].validate(args)
    except (ValidationError, SchemaError, Unresolvable, RecursionError,
            TypeError, ValueError, re.error) as err:
        raise ValueError("Function arguments do not satisfy the registered schema") from err
    return args


def parse_reply(text, truncated=False, registry=None):
    if not isinstance(text, str) or type(truncated) is not bool:
        raise ValueError("Invalid worker reply")
    text = text.strip()
    if not text:
        raise ValueError("Empty model output")
    if not registry:
        return {"role":"assistant","content":text}, ("length" if truncated else "stop")

    # Native Qwen tool wrapper or the verified bare-JSON fallback.
    tagged = "<tool_call" in text or "</tool_call>" in text
    if not tagged:
        try:
            candidate = strict_json(text)
        except (ValueError, RecursionError):
            candidate = None
        if isinstance(candidate, dict) and ("name" in candidate or "arguments" in candidate):
            call = candidate
        else:
            if text.startswith("{") and ("name" in text or "arguments" in text):
                raise ValueError("Malformed possible tool call")
            return {"role":"assistant","content":text}, ("length" if truncated else "stop")
    else:
        if truncated:
            raise ValueError("Truncated tool call")
        match = re.fullmatch(r"<tool_call>\s*(.*?)\s*</tool_call>", text, re.S)
        if not match:
            raise ValueError("Expected exactly one complete tool call")
        call = strict_json(match[1])
    if truncated:
        raise ValueError("Truncated tool call")
    if not isinstance(call, dict) or set(call) != {"name","arguments"}:
        raise ValueError("Invalid function-call object")
    name = call["name"]
    args = validate_call(name, call["arguments"], registry)
    return {"role":"assistant","content":None,"tool_calls":[
        {"id":"call_"+uuid4().hex,"type":"function",
         "function":{"name":name,"arguments":json.dumps(args,allow_nan=False)}}
    ]}, "tool_calls"
