"""Check for tool calls written as text, for Subtask 1. Independent of full_result_check.py.

Problem: the model sometimes writes a tool call that never becomes a real call, and nobody tells it.
  - Broken call: vLLM's hermes parser turns the WHOLE reply into plain text if one call in it is not valid JSON, and the
    agent takes the text as the final answer.
  - Arguments that are not a JSON object (a list, for example) pass the parser but crash the agent with a ValidationError.

What happens instead, at most twice per question:
  1. A reply is caught only if it contains a <tool_call> tag, or JSON with the name of a real tool and "arguments", or
     real tool calls whose arguments are not a JSON object.
  2. Nothing from that reply is executed and nothing is repaired. The model gets a precise error and is asked for one
     valid call.
If the model still writes text after two tries, or the time runs out, the first answer is kept.

VAKRA's files are not changed: the check is added in memory.

Usage (from the VAKRA folder, in its environment; normally through run_text_tool_call_check.sh):
  python text_tool_call_check.py run <log folder> [benchmark_runner.py options]
  python text_tool_call_check.py prepare|verify|report <run folder> <data folder>
"""
import asyncio
import json
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_TRIES = 2
OPEN, CLOSE = "<tool_call>", "</tool_call>"
STRING = re.compile(r'"(?:\\.|[^"\\])*"?', re.S)


def find_calls(text, tools):
    """Tool calls written in the text: [(text of the call, complete?)]. Empty for a normal answer."""
    text = text if isinstance(text, str) else ""
    if OPEN in text:
        found = []
        for part in text.split(OPEN)[1:]:
            body, closed, _ = part.partition(CLOSE)
            found.append((body.strip(), bool(closed)))
        return found
    found, end = [], 0
    for m in re.finditer(r'\{\s*"name"\s*:\s*"([^"]+)"\s*,\s*"arguments"\s*:', text):
        if m[1] in tools and m.start() >= end:
            depth, end = 0, len(text)
            blank = STRING.sub(lambda s: "_" * len(s[0]), text)
            for i in range(m.start(), len(text)):
                depth += {"{": 1, "}": -1}.get(blank[i], 0)
                if depth == 0:
                    end = i + 1
                    break
            found.append((text[m.start():end], depth == 0))
    return found


def diagnose(raw, closed, tools):
    """What is wrong with one call, in words for the model. None if the call itself is fine. Never returns a fixed call."""
    if not raw:
        return "the call is empty"
    try:
        call = json.loads(raw)
    except ValueError as error:
        code = STRING.sub('""', raw)
        if re.search(r"\bfor\b.+\bin\b|[A-Za-z_]\w*\s*[(\[]", code):
            return "the arguments contain program code; only plain JSON values are allowed"
        word = re.search(r"\b(True|False|None)\b", code)
        if word:
            return f"{word[0]} is Python, not JSON; JSON uses {dict(True_='true', False_='false', None_='null')[word[0] + '_']}"
        stack = []
        for c in code:
            if c in "{[":
                stack.append(c)
            elif c in "}]":
                if not stack or stack.pop() != {"}": "{", "]": "["}[c]:
                    return f"the brackets do not match: there is a wrong or extra {c}"
        if raw.count('"') % 2 or (stack and not closed):
            return "the call was cut off before its end"
        if stack:
            missing = {"{": "}", "[": "]"}
            return "the JSON is missing a closing " + " and ".join(missing[c] for c in reversed(stack))
        return f"the JSON is not valid: {error.msg} at character {error.pos}"
    if not isinstance(call, dict) or not isinstance(call.get("name"), str):
        return 'the call must be one JSON object with "name" and "arguments"'
    if call["name"] not in tools:
        return f"there is no tool named {call['name']}"
    if not isinstance(call.get("arguments"), dict):
        kind = {list: "a list", str: "a text", type(None): "missing"}.get(type(call.get("arguments")), "a single value")
        return f"the arguments are {kind}; they must be one JSON object with argument names"
    return None


def problems(calls, tools):
    out = []
    for i, (raw, closed) in enumerate(calls, 1):
        name = re.search(r'"name"\s*:\s*"([^"]*)"', raw)
        wrong = diagnose(raw, closed, tools)
        if wrong:
            out.append((f"call {i}" if len(calls) > 1 else "the call") + (f" ({name[1]})" if name else "") + f": {wrong}")
    return out or ["the call was written as text and not made as a real tool call"]


def note(calls, tools):
    found = problems(calls, tools)
    more = f" (and {len(found) - 3} more)" if len(found) > 3 else ""
    return ("Error: your last reply contains a tool call that was written as text, so nothing was executed. Reason: "
            + "; ".join(found[:3]) + more + ". Make exactly one valid tool call now. Its arguments must be a JSON object "
            "that uses the argument names of the tool. Give the final answer only if you do not need a tool.")


def reject_bad_arguments(original):
    """Wrap langchain's reply converter: if the arguments of any call are not a JSON object, keep the reply as text.

    Without this the reply crashes the run (ValidationError). No call of such a reply is executed."""
    def convert(reply):
        calls = reply.get("tool_calls") or []
        for c in calls:
            raw = c["function"]["arguments"]
            try:
                fine = raw in (None, "", "null") or isinstance(json.loads(raw), dict)
            except (TypeError, ValueError):
                fine = False
            if not fine:
                break
        else:
            return original(reply)
        text = "\n".join(f'{OPEN}\n{{"name": {json.dumps(c["function"]["name"])}, "arguments": {c["function"]["arguments"] or "{}"}}}\n{CLOSE}'
                         for c in calls)
        message = original({**reply, "tool_calls": None, "content": "\n".join(filter(None, [reply.get("content"), text]))})
        message.additional_kwargs["rejected_arguments"] = True
        return message
    return convert


def final_answer(messages):
    return next((m.content for m in reversed(messages) if m.type == "ai" and m.content), "")


def calls_of(messages):
    """Calls that got a result, in order, as benchmark_runner.py saves them."""
    args = {c["id"]: c for m in messages if m.type == "ai" for c in m.tool_calls}
    return [{"name": args[m.tool_call_id]["name"], "arguments": args[m.tool_call_id]["args"]}
            for m in messages if m.type == "tool" and m.tool_call_id in args]


class Checked:
    """Stands in for the LangGraph agent: if it stops with a tool call written as text, it gets the error and goes on."""

    def __init__(self, inner, tools, write, limit):
        self.inner, self.tools, self.write, self.limit = inner, {t.name for t in tools}, write, limit

    async def ainvoke(self, inputs, config=None):
        from langchain_core.messages import HumanMessage

        start = time.time()
        first = result = await self.inner.ainvoke(inputs, config=config)
        query = next(m.content for m in first["messages"] if m.type == "human")
        self.write("checks.jsonl", event="first answer", query=query, answer=final_answer(first["messages"]),
                   calls=calls_of(first["messages"]), caught=bool(self.caught(first["messages"])))
        seen = []
        for attempt in range(1, MAX_TRIES + 2):
            messages = result["messages"]
            found = self.caught(messages)
            if not found:
                if attempt > 1:
                    self.write("checks.jsonl", event="recovered", query=query, tries=attempt - 1, answer=final_answer(messages),
                               calls=calls_of(messages), extra_seconds=round(time.time() - start, 1))
                return result
            raw = [c for c, _ in found]
            self.write("checks.jsonl", event="text call", query=query, reply=attempt, calls_in_reply=len(found), text=raw,
                       bad_calls=sum(diagnose(c, ok, self.tools) is not None for c, ok in found), problems=problems(found, self.tools),
                       rejected_arguments=bool(messages[-1].additional_kwargs.get("rejected_arguments")), repeated=raw in seen)
            if attempt > MAX_TRIES:
                break
            seen.append(raw)
            left = max(self.limit - (time.time() - start) - 5, 1)  # keep 5 s to return the first answer
            try:
                error = HumanMessage(content=note(found, self.tools))
                result = await asyncio.wait_for(self.inner.ainvoke({"messages": [*messages, error]}, config=config), left)
            except Exception as e:  # never lose the first answer because of the check
                self.write("checks.jsonl", event="kept first answer", query=query, tries=attempt, reason=f"{type(e).__name__}: {e}"[:300])
                return first
        self.write("checks.jsonl", event="kept first answer", query=query, tries=MAX_TRIES, reason="still a tool call as text",
                   real_calls_not_saved=calls_of(result["messages"])[len(calls_of(first["messages"])):])
        return first

    def caught(self, messages):
        last = messages[-1]
        return [] if last.type != "ai" or last.tool_calls else find_calls(last.content, self.tools)


def install(write, limit):
    """Add the check to VAKRA's agent and to langchain's reply converter, in memory."""
    import langchain_openai.chat_models.base as openai_chat
    from agents.agent_interface import LangGraphReActAgent

    build = LangGraphReActAgent._build_agent
    LangGraphReActAgent._build_agent = lambda self, tools: Checked(build(self, tools), tools, write, limit)
    openai_chat._convert_dict_to_message = reject_bad_arguments(openai_chat._convert_dict_to_message)


def run(logs, options):
    sys.argv = ["runner.py", "none", logs, *options]
    sys.path.insert(0, str(HERE))
    import logging

    import runner  # logs replies and HTTP statuses exactly as in the baseline

    bench = runner.benchmark_runner
    install(runner.write, bench.AGENT_TIMEOUT_SECONDS)
    bench.create_llm = runner.create_llm
    client = logging.getLogger("openai._base_client")
    client.setLevel(logging.DEBUG)
    client.addHandler(runner.HttpLog())
    sys.argv = ["benchmark_runner.py", *options]
    bench.main()


NEW_CODE = ("text_tool_call_check.py", "run_text_tool_call_check.sh")


def prepare(folder, data):
    import manage

    folder = Path(folder)
    if (folder / "predictions").exists():
        raise SystemExit(f"{folder} already has results; not changing its config.")
    base = manage.load(HERE.parents[1] / "results/subtask1/mcp1/baseline/config.json")
    for key, value in manage.state(data).items():
        if value != base[key]:
            raise SystemExit(f"{key} differs from the new baseline.")
    config = {**base, "prepared": manage.now(), "run": "text_tool_call_check",
              "change": "a tool call written as text gets a precise error and at most two more tries; everything else as in the "
                        "new baseline, without the full-result check",
              "check": {"max_tries": MAX_TRIES, "executes_text": False, "repairs_text": False},
              "command": "bash scripts/mcp1/run_text_tool_call_check.sh",
              "check_code_sha256": {f"scripts/mcp1/{n}": manage.sha(HERE / n) for n in NEW_CODE}}
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print("Prepared", folder / "config.json")


def verify(folder, data):
    import manage

    for name, digest in manage.load(Path(folder, "config.json"))["check_code_sha256"].items():
        if manage.sha(HERE.parents[1] / name) != digest:
            raise SystemExit(f"{name} differs from config.json.")
    manage.verify(folder, data)


def report(folder, data):
    """After the run: the first answers as a second set of predictions, and the errors per question, reply and call."""
    import manage

    folder, config = Path(folder), manage.load(Path(folder, "config.json"))
    manage.summary(folder, data)
    events = {}
    for row in manage.rows(folder / "checks.jsonl"):
        if row["event"] == "first answer":  # a repeated question counts once, with its last attempt
            events[row["query"]] = []
        events[row["query"]].append(row)
    (folder / "before/predictions").mkdir(parents=True, exist_ok=True)
    questions = []
    for domain in config["ids"]:
        record = manage.load(folder / "predictions" / f"{domain}.json")
        query = manage.load(Path(data, manage.CONTAINER, "input", f"{domain}.json"))[0]["dialogue"]["turns"][0]["query"]
        mine = events.get(query, [])
        texts = [e for e in mine if e["event"] == "text call"]
        end = next((e for e in mine if e["event"] in ("recovered", "kept first answer")), None)
        if texts and record[0]["output"]:
            record[0]["output"][-1].update(answer=mine[0]["answer"], sequence={"tool_call": mine[0]["calls"]})
        (folder / "before/predictions" / f"{domain}.json").write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
        questions.append({"domain": domain, "caught": bool(texts), "outcome": end and end["event"], "tries": end["tries"] if end else 0,
                          "replies_with_text_calls": len(texts), "calls_written_as_text": sum(e["calls_in_reply"] for e in texts),
                          "broken_calls": sum(e["bad_calls"] for e in texts), "replies_with_bad_arguments": sum(e["rejected_arguments"] for e in texts),
                          "replies_repeating_the_same_text": sum(e["repeated"] for e in texts), "problems": [p for e in texts for p in e["problems"]]})
    count = lambda key: sum(q[key] for q in questions)
    total = {"questions": {"all": len(questions), "caught": count("caught"), "recovered": sum(q["outcome"] == "recovered" for q in questions),
                           "kept first answer": sum(q["outcome"] == "kept first answer" for q in questions),
                           "with bad arguments (a crash without this check)": sum(q["replies_with_bad_arguments"] > 0 for q in questions)},
             "replies": {"with text calls": count("replies_with_text_calls"), "with bad arguments": count("replies_with_bad_arguments"),
                         "repeating the same text": count("replies_repeating_the_same_text")},
             "calls": {"written as text": count("calls_written_as_text"), "broken": count("broken_calls")}}
    (folder / "check_report.json").write_text(json.dumps({"counts": total, "questions": questions}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(total, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3:])
    else:
        sys.path.insert(0, str(HERE))
        {"prepare": prepare, "verify": verify, "report": report}[sys.argv[1]](sys.argv[2], sys.argv[3])
