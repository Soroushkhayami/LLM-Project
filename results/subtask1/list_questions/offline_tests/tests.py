"""Tests of the list questions and variant B without a model. Reference answers are used here only to script and judge the tests.

Usage (from the VAKRA folder, in its environment): python tests.py <repo> <results of the scripted run> <requests.jsonl> <data folder>
The scripted run is made by pipeline.sh.
"""
import asyncio
import json
import os
import sys
from pathlib import Path

REPO, RUN, REQUESTS, DATA = map(Path, sys.argv[1:5])
sys.path[:0] = [os.getcwd(), str(REPO / "scripts/mcp1")]
import full_result_check as check
import list_questions as lq
import manage
import preview_sentence as b

result = {}


def expect(name, ok, detail=None):
    result[name] = {"passed": bool(ok), **({"detail": detail} if detail is not None else {})}
    print("ok  " if ok else "FAIL", name, detail if detail is not None else "")


def table(rows, shown=3, **extra):
    return json.dumps({"handle": "t", "num_records": rows, "key_details": [{"name": "a", "dtype": "", "first_3_values": list(range(min(rows, shown)))}], **extra})


# 1. the sentence itself
expect("sentence on a table with 55 rows", b.add_sentence(table(55)) == table(55) + "\nShowing 3 of 55 rows.")
same = {"3 rows": table(3), "1 row": table(1), "0 rows": table(0), "no columns": json.dumps({"handle": "t", "num_records": 9, "key_details": []}),
        "number": "42", "text": "abc", "list": "[1, 2, 3, 4]", "error": '{"error": "no column"}', "validation error": "Input validation error: x", "empty": ""}
expect("no sentence otherwise", all(b.add_sentence(t) == t for t in same.values()), list(same))


# 2. tools look the same to the model
async def tools():
    import benchmark_runner as bench
    from langchain_core.utils.function_calling import convert_to_openai_tool

    cfg = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1]
    async with bench.create_client_and_connect(cfg, "books") as session:
        old = await bench.MCPToolWrapper(session).get_tools()
        new = [b.with_sentence(t, lambda *_, **__: None) for t in old]
        expect("names, descriptions and arguments of the tools are unchanged", [convert_to_openai_tool(t) for t in old] == [convert_to_openai_tool(t) for t in new], len(old))
asyncio.run(tools())

# 3. the questions
questions, avoid = manage.load(lq.QUESTIONS), lq.ids_to_avoid()
refs, ids = lq.references(DATA), [q["uuid"] for q in questions]
expect("30 different questions, none in mini_dev or final", len(set(ids)) == 30 and not any(u == a or u in a for u in ids for a in avoid))
expect("run data hold exactly these questions", set(refs) == set(ids))
expect("all texts are different", len({r["query"] for r in refs.values()}) == 30)
expect("no reference answers in the input files", all(set(t) <= {"turn_id", "query"} for p in (DATA / lq.CAP / "input").glob("*.json")
                                                         for r in manage.load(p) for t in r["dialogue"]["turns"]))

# 4. share of correct values
for name, got, want in (("plain", lq.share("x, Y", ["X", "y", "z"]), .667), ("numbered list", lq.share("1. a\n2. b", [1, 2]), 0.0), ("HTML", lq.share("A &amp; B", ["A & B"]), 1.0),
                        ("1 and 1.0", lq.share("1.0, 2", [1, 2.0]), 1.0), ("version-like numbers", lq.share("1.05", [1]), 0.0), ("inside a longer value", lq.share("New York", ["York", "New York"]), .5), ("empty", lq.share("", [None, "a"]), 0.0)):
    expect("share: " + name, got == want, got)
expect("McNemar: 6 to 0 is below 0.05, 5 to 0 is not", lq.mcnemar(6, 0) < .05 < lq.mcnemar(5, 0), [lq.mcnemar(6, 0), lq.mcnemar(5, 0)])

# 5. the scripted run through the real server
requests = [json.loads(line) for line in REQUESTS.read_text(encoding="utf-8").splitlines()]
CUT = int((RUN / "requests_first_run.txt").read_text())  # first full_result_check, then preview_sentence
ac, bb = requests[:CUT], requests[CUT:]
plain_ac = [r for r in ac if sum(m["role"] == "user" for m in r["messages"]) == 1]


def without(r):
    r = json.loads(json.dumps(r))
    for m in r["messages"]:
        if m["role"] == "tool":
            m["content"] = m["content"].split("\nShowing ")[0]
    return r


expect("B sends the same requests as A, except for the sentence", [without(r) for r in bb] == plain_ac, f"{len(bb)} requests")
expect("A never contains the sentence", not any("\nShowing " in json.dumps(r) or "\\nShowing " in json.dumps(r) for r in ac))
long = [(m["content"]) for r in bb for m in r["messages"] if m["role"] == "tool"]
expect("in B every table with more than 3 rows has the sentence, and no other result", all(("\nShowing " in t) == (json.loads(t.split("\nShowing ")[0])["num_records"] > 3) for t in long), len(long))
expect("same settings in all requests", len({json.dumps({k: v for k, v in r.items() if k not in ("messages", "tools")}, sort_keys=True) for r in requests}) == 1,
       {k: v for k, v in requests[0].items() if k not in ("messages", "tools")})
c, p = manage.load(RUN / "full_result_check/report.json"), manage.load(RUN / "preview_sentence/report.json")
expect("all 60 answers are there without an error", c["summary"]["status"] == p["summary"]["status"] == {"success": 30})
expect("B has the sentence in all 30 questions", p["summary"]["questions_with_sentence"] == 30)
fired = [q for q in c["questions"] if q["fired"]]
expect("the check fires where the rule sees a list question", all(q["fired"] == check.wants_list(refs[q["uuid"]]["query"]) for q in c["questions"]), f"{len(fired)} of 30")
expect("after the check the full list is there, whenever it fired", all(q["share"] == 1 for q in fired), [(q["domain"], q["uuid"], q["share"], q["reads"]) for q in fired if q["share"] != 1])
expect("without the check the answers are only the preview", all(q["share_before"] < 1 for q in c["questions"]), c["summary"]["mean_share_before"])
preds = lq.records(RUN / "full_result_check/predictions")
expect("the predictions hold only VAKRA's own calls", not any(x["name"] == "get_full_column" for r in preds.values() for x in lq.calls(r)))
expect("no question needs more calls than the judge sees", max(q["vakra_calls"] for q in c["questions"]) <= lq.JUDGE_CALLS, max(q["vakra_calls"] for q in c["questions"]))
lost = {q["uuid"]: q for q in manage.load(RUN / "lost/preview_sentence/report.json")["questions"]}
expect("a run that lost the model and continued gives the same results", all(lost[q["uuid"]][k] == q[k] for q in p["questions"] for k in ("status", "share", "vakra_calls", "replies", "sentences", "http_problems")),
       "domains kept from the first part: " + (RUN / "lost/kept.txt").read_text().strip())


# 6. what the official evaluator sees when it replays C (its own functions, no judge)
async def judge_view():
    import benchmark_runner as bench
    sys.path.insert(0, "evaluator")
    from constant import N_TOOL_CALLS_PER_TURN
    from evaluator import _prepend_get_data_to_batch
    from mcp_tools import execute_tools_batch, extract_toolcalls_for_mcp

    cfg, rows = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1], []
    for domain in sorted({q["domain"] for q in fired}):
        mine = [q["uuid"] for q in fired if q["domain"] == domain]
        batch = _prepend_get_data_to_batch([extract_toolcalls_for_mcp(json.loads(json.dumps(preds[u])), limit_last_n=N_TOOL_CALLS_PER_TURN) for u in mine], mine)
        async with bench.create_client_and_connect(cfg, domain) as session:
            schemas = {t.name: t.inputSchema for t in (await session.list_tools()).tools}
            for u, replies in zip(mine, await execute_tools_batch(session, batch, schemas)):
                column = refs[u]["sequence"]["tool_call"][-1]["arguments"]["key_name"]
                tables = [t for t in map(check.as_table, replies[0]) if t]
                seen = {str(v) for t in tables[1:] for k in t["key_details"] if k["name"] == column for v in k["first_3_values"]}
                want = {str(v) for v in refs[u]["answer"] if not check.is_empty(v)}
                rows.append({"uuid": u, "domain": domain, "errors": sum("rror" in str(r)[:40] for r in replies[0]), "visible": len(want & seen), "values": len(want)})
    return rows
view = asyncio.run(judge_view())
expect("replay by the official evaluator: no errors", not any(r["errors"] for r in view), [r for r in view if r["errors"]])
expect("replay: the judge sees every value", all(r["visible"] == r["values"] for r in view), f"{sum(r['visible'] == r['values'] for r in view)} of {len(view)}")
result["judge_view"] = view
Path(__file__).with_name("results.json").write_text(json.dumps(result, indent=1, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")
failed = [k for k, v in result.items() if isinstance(v, dict) and not v["passed"]]
print("FAILED:" if failed else "ALL PASSED", failed or len(result) - 1)
