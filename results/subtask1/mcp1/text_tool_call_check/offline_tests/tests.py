"""Tests of the check for tool calls written as text, without a model.

Usage (from the VAKRA folder, in its environment): python tests.py <repo>
saved:     the 8 replies with text calls and the 1 crash from our three runs must be caught with the right reason
normal:    no normal final answer from these runs may be caught
scenarios: a scripted local server plays the model, through the real LangChain client, LangGraph agent and VAKRA agent class
"""
import asyncio
import http.server
import json
import os
import sys
import threading
import time
from pathlib import Path

REPO = Path(sys.argv[1])
sys.path[:0] = [os.getcwd(), str(REPO / "scripts/mcp1")]
import text_tool_call_check as check

RESULTS = REPO / "results/subtask1"
TOOLS = {t["tool"] for v in json.loads((RESULTS / "mcp1/tools_after.json").read_text())["domains"].values() for t in v["details"]}
EXPECTED = {  # uuid -> (calls in the reply, words that the error must contain)
    "486ea46224d1-c6678e44d30a": (4, ["call 3 (concatenate_data): the arguments are a list", "call 4 (compute_data_mean): the JSON is not valid"]),
    "2ffd766bcf59-bbadd6012d19": (1, ["missing a closing }"]),
    "fe971e7f850a-a5f491ddb001": (1, ["cut off"]),
    "fe971e7f850a-8e56a89d2cac": (1, ["missing a closing }"]),
    "912d5f84749d-d2c0982ba770": (1, ["written as text"]),
    "912d5f84749d-312780d3b08b": (2, ["written as text"]),
    "912d5f84749d-2cae827e21f0": (1, ["True is Python"]),
    "NEW fe971e7f850a-7ea21d155f66": (1, ["program code"]),
}


def answers():
    runs = [("", p) for p in sorted((RESULTS / "mini_dev").glob("*.json"))] + [("NEW ", p) for p in sorted((RESULTS / "mcp1/baseline/predictions").glob("*.json"))]
    for prefix, path in runs + [("", RESULTS / "soccer_2016.json"), ("", RESULTS / "genes.json")]:
        if not path.stem.endswith("_tools"):
            for r in json.loads(path.read_text(encoding="utf-8")):
                if r["status"] == "success" and r["output"]:
                    yield prefix + r["uuid"], r["output"][-1]["answer"]


def levels(saved):
    """The same errors counted per question, reply and call. A text reply always ends a question, so there is at most one per question."""
    old = {r["uuid"] for p in (RESULTS / "mini_dev").glob("*.json") if not p.stem.endswith("_tools") for r in json.loads(p.read_text(encoding="utf-8"))}
    runs = {"first run, 10 questions, mcp 2.4.0": [], "old baseline, 25 questions, mcp 2.4.0": [], "new baseline, 25 questions, mcp 1.30.0": []}
    first, before, new = runs.values()
    for uuid, s in saved.items():
        (new if uuid.startswith("NEW ") else before if uuid in old else first).append(s)
    return {run: {"questions": len(rows), "replies": len(rows), "calls in these replies": sum(s["calls"] for s in rows), "broken calls": sum(s["broken"] for s in rows)}
            for run, rows in runs.items()}


def saved_and_normal():
    saved, normal, wrong = {}, 0, []
    for uuid, answer in answers():
        calls = check.find_calls(answer, TOOLS)
        if uuid in EXPECTED:
            count, words = EXPECTED[uuid]
            text = check.note(calls, TOOLS) if calls else ""
            saved[uuid] = {"calls": len(calls), "reasons": check.problems(calls, TOOLS) if calls else [],
                           "broken": sum(check.diagnose(c, ok, TOOLS) is not None for c, ok in calls),
                           "passed": len(calls) == count and all(w in text for w in words)}
        else:
            normal += 1
            if calls:
                wrong.append(uuid)
    return ({"replies": len(saved), "calls": sum(s["calls"] for s in saved.values()), "passed": sum(s["passed"] for s in saved.values()), "details": saved},
            {"normal answers": normal, "wrongly caught": wrong})


GOOD = {"name": "filter_data", "arguments": '{"data_label": "t", "key_name": "a", "value": "1", "condition": "equal_to"}'}
TEXT = 'Let us filter.\n<tool_call>\n{"name": "filter_data", "arguments": {"data_label": "t", "value": "SHOULD NOT RUN"}\n</tool_call>'
VALID_TEXT = '```json\n{"name": "filter_data", "arguments": {"data_label": "t", "value": "SHOULD NOT RUN"}}\n```'
OTHER = TEXT.replace("Let us", "We").replace('"t"', '"t2"')
BAD = {"name": "filter_data", "arguments": '[["t", "SHOULD NOT RUN"], {}]'}
SCENARIOS = {  # replies of the scripted model; expected: outcome, final answer, real tool runs, requests, tries
    "normal question": (["CALL", "The answer is 1."], (None, "The answer is 1.", 1, 2, 0)),
    "corrected after one error": ([TEXT, "CALL", "The answer is 1."], ("recovered", "The answer is 1.", 1, 3, 1)),
    "corrected after two errors": ([TEXT, OTHER, "CALL", "The answer is 1."], ("recovered", "The answer is 1.", 1, 4, 2)),
    "never corrected": ([TEXT] * 6, ("kept first answer", TEXT, 0, 3, 2)),
    "valid JSON as text is not executed": ([VALID_TEXT] * 6, ("kept first answer", VALID_TEXT, 0, 3, 2)),
    "text call again after a real call": ([TEXT, "CALL", OTHER, TEXT, TEXT], ("kept first answer", TEXT, 1, 4, 2)),
    "list as arguments, then corrected": ([[BAD], "CALL", "The answer is 1."], ("recovered", "The answer is 1.", 1, 3, 1)),
    "one good and one bad call: none is executed": ([[{**GOOD, "arguments": '{"data_label": "SHOULD NOT RUN"}'}, BAD], "The answer is 1."],
                                                    ("recovered", "The answer is 1.", 0, 2, 1)),
    "server error on the second try": ([TEXT, "ERROR"], ("kept first answer", TEXT, 0, 2, 1)),
    "no time left": ([TEXT, "SLOW"], ("kept first answer", TEXT, 0, 2, 1)),
}


async def scenario(script, limit):
    from langchain_core.tools import StructuredTool
    from langchain_openai import ChatOpenAI

    requests, runs, events = [], [], []

    class Model(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            requests.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
            reply = script[len(requests) - 1]
            if reply == "SLOW":
                time.sleep(4)
            calls = [GOOD] if reply == "CALL" else reply if isinstance(reply, list) else []
            message = {"role": "assistant", "content": None if calls else reply}
            if calls:
                message["tool_calls"] = [{"id": f"c{len(requests)}{i}", "type": "function", "function": c} for i, c in enumerate(calls)]
            body = json.dumps({"id": "x", "object": "chat.completion", "created": 1, "model": "m", "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                               "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}).encode()
            try:
                self.send_response(400 if reply == "ERROR" else 200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except OSError:
                pass  # the client gave up, as intended in "no time left"

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    async def filter_data(data_label: str, key_name: str = "", value: str = "", condition: str = "") -> str:
        """Filter."""
        runs.append([data_label, key_name, value, condition])
        return json.dumps({"handle": "t2", "num_records": 1, "key_details": []})

    from agents.agent_interface import LangGraphReActAgent
    LangGraphReActAgent._build_agent = lambda self, tools: check.Checked(BUILD(self, tools), tools, lambda _, **row: events.append(row), limit)
    llm = ChatOpenAI(model="m", api_key="x", base_url=f"http://127.0.0.1:{server.server_port}/v1", temperature=0)
    agent = LangGraphReActAgent(llm=llm, tools=[StructuredTool.from_function(coroutine=filter_data, name="filter_data")], initial_data_handle="t")
    try:
        answer = await agent.run("How many rows?")
        return answer.content, answer.tool_calls, runs, requests, events
    finally:
        server.shutdown()


async def scenarios():
    out = {}
    for title, (script, expected) in SCENARIOS.items():
        content, _, runs, requests, events = await scenario(script, 7 if "SLOW" in script else 300)
        end = next((e for e in events if e["event"] in ("recovered", "kept first answer")), {})
        got = (end.get("event"), content, len(runs), len(requests), end.get("tries", 0))
        never = not any("SHOULD NOT RUN" in str(r) for r in runs)
        out[title] = {"passed": got == expected and never, "outcome": got[0], "real tool runs": got[2], "requests to the model": got[3],
                      "tries": got[4], "text executed": not never, "errors sent": [r["messages"][-1]["content"] for r in requests[1:] if r["messages"][-1]["role"] == "user"]}
        if not out[title]["passed"]:
            print("FAILED", title, "\n  got", got, "\n  expected", expected)
    return out


async def without_check():
    """The same bad arguments without the check: they must crash, or the scenario above proves nothing."""
    from langchain_openai.chat_models.base import _convert_dict_to_message as original
    try:
        original({"role": "assistant", "content": None, "tool_calls": [{"id": "1", "type": "function", "function": BAD}]})
        return "no crash"
    except Exception as e:
        return type(e).__name__


if __name__ == "__main__":
    from agents.agent_interface import LangGraphReActAgent

    BUILD = LangGraphReActAgent._build_agent
    crash = asyncio.run(without_check())
    import langchain_openai.chat_models.base as openai_chat

    openai_chat._convert_dict_to_message = check.reject_bad_arguments(openai_chat._convert_dict_to_message)
    saved, normal = saved_and_normal()
    books = {"role": "assistant", "content": None, "tool_calls": [  # the crash of `books` in the old baseline: call 2 had this list
        {"id": "1", "type": "function", "function": {"name": "aggregate_data", "arguments": "{}"}},
        {"id": "2", "type": "function", "function": {"name": "aggregate_data", "arguments": '[["filtered_retrieved_order", "count", "order_id"], {}]'}}]}
    message = openai_chat._convert_dict_to_message(books)
    calls = check.find_calls(message.content, TOOLS)
    crashed = {"without the check": crash, "real calls left": len(message.tool_calls), "calls": len(calls), "reasons": check.problems(calls, TOOLS)}
    crashed["passed"] = crash == "ValidationError" and not message.tool_calls and "call 2 (aggregate_data): the arguments are a list" in crashed["reasons"][0]
    result = {"levels (without the crash)": levels(saved["details"]), "saved replies with text calls": saved, "saved crash (books, rebuilt from its error message)": crashed, "normal answers": normal, "scenarios": asyncio.run(scenarios())}
    (Path(__file__).resolve().parent / "results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(result["levels (without the crash)"], indent=1))
    print(json.dumps(saved, indent=1), json.dumps(crashed, indent=1), json.dumps(normal))
    for title, r in result["scenarios"].items():
        print("ok  " if r["passed"] else "FAIL", title, {k: v for k, v in r.items() if k not in ("passed", "errors sent")})
    print(result["scenarios"]["corrected after one error"]["errors sent"])
