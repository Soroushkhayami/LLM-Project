"""Tests of the loop limit, without a model. Reference answers are used only here, never by the limit.

Usage (from the VAKRA folder, in its environment): python tests.py <development|side_runs|reference|scorer|scenarios|replay|replay_following> <repo> [arguments]
development: the saved calls of the new baseline (the rules were written with them)
side_runs:   the saved calls of two older runs (mcp 2.x)
reference:   the correct paths of the training split, without the ids of mini_dev and final (only the ids of final are read)
  These three run EVERY call on VAKRA's real server and only ask the limit for its opinion. A call that it calls useless
  is therefore also run, and must bring the same result as the text that the model would have got.
scorer:      does VAKRA's scorer give a correct path the same score when its useless calls are left out?
scenarios:   a scripted model with the real LangChain, LangGraph and VAKRA agent code, and VAKRA's own table functions
replay_following: as replay, but the fake model uses the table names that it was given now, and not those of the baseline
replay:      compare two runs with a fake model that sends the saved replies of the baseline, without and with the limit, and
             run the saved calls again with the replay code of the official evaluator
"""
import asyncio
import collections
import http.server
import json
import os
import re
import subprocess
import sys
import tempfile
import threading
import time
from pathlib import Path

REPO, OUT = Path(sys.argv[2]), Path(__file__).resolve().parent
sys.path[:0] = [os.getcwd(), str(REPO / "scripts/mcp1"), os.path.join(os.getcwd(), "evaluator")]
import loop_limit as ll

MCP1, TRAIN = REPO / "results/subtask1/mcp1", Path("data/train/capability_1_bi_apis")
load = lambda p: json.loads(Path(p).read_text(encoding="utf-8"))
rows = lambda p: [json.loads(x) for x in Path(p).read_text(encoding="utf-8").splitlines()]


def save(name, value):
    path = OUT / "results.json"
    path.write_text(json.dumps({**(load(path) if path.exists() else {}), name: value}, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


def plain(text):
    """A reply without its table name."""
    try:
        d = json.loads(text)
    except (TypeError, ValueError):
        return text
    return {k: v for k, v in d.items() if k != "handle"} if isinstance(d, dict) else d


def judge(kind, told, real):
    """Did the call really bring nothing new? The first 3 values, the types, the columns and the number of rows are compared."""
    old = plain(told.split("\n\nNote: ")[0])
    if plain(real) == old:
        return "same result"
    if kind != "same call" and isinstance(old, dict) and old.get("num_records") == 0 and "list index out of range" in real:
        return "error, the table is empty"
    return "DIFFERENT"


class Session:
    """One session with the real server. A question that takes too long gets a new session."""

    def __init__(self, domain):
        import benchmark_runner as bench
        self.bench, self.domain, self.context = bench, domain, None

    async def open(self, uuid):
        if self.context is None:
            self.context = self.bench.create_client_and_connect(self.bench.load_mcp_config(self.bench.DEFAULT_MCP_CONFIG)[1], self.domain)
            self.session = await self.context.__aenter__()
        peek = json.loads(await self.call("get_data", {"tool_universe_id": uuid}))
        self.columns = [k["name"] for k in peek["key_details"]]
        self.schemas = {t.name: t.inputSchema for t in (await self.session.list_tools()).tools}
        return peek

    async def call(self, name, args):
        return (await self.session.call_tool(name, args)).content[0].text

    async def close(self):
        if self.context:
            context, self.context = self.context, None
            await context.__aexit__(None, None, None)


# ---------------------------------------------------------------- saved calls of the model

async def saved_calls(folder, ids):
    """Run the saved calls again, all of them and in their order, and ask the limit before each one."""
    inputs = Path("data/splits/mcp1_mini_dev/capability_1_bi_apis/input")
    log, found = rows(folder / "replies.jsonl"), []
    for domain, uuid in ids.items():
        query = load(inputs / f"{domain}.json")[0]["dialogue"]["turns"][0]["query"]
        replies = [r for r in log if r["query"] == query]
        last = max((r["attempt"] for r in replies), default=None) if replies and "attempt" in replies[0] else None
        replies = [r for r in replies if r.get("attempt") == last and not r.get("error")]
        if not replies:
            continue
        server, tables, calls = Session(domain), ll.Tables(), []
        await server.open(uuid)
        for n, r in enumerate(replies, 1):
            for c in r["tool_calls"]:
                useless = tables.useless(c["name"], c["args"])
                real = await server.call(c["name"], c["args"])
                tables.add(c["name"], c["args"], real)
                calls.append({"reply": n, "name": c["name"], "args": c["args"], "limit": useless and useless[0], "check": judge(*useless[:2], real) if useless else None,
                              "same_call_before": any((x["name"], x["args"]) == (c["name"], c["args"]) for x in calls), "result": real[:200]})
        await server.close()
        bad = sorted({c["reply"] for c in calls if c["limit"]})
        found.append({"domain": domain, "replies": len(replies), "calls": len(calls), "useless": sum(bool(c["limit"]) for c in calls),
                      "kinds": dict(collections.Counter(c["limit"] for c in calls if c["limit"])), "checks": dict(collections.Counter(c["check"] for c in calls if c["limit"])),
                      "first_useless_reply": bad[0] if bad else None, "tools_would_close_in_reply": bad[ll.MAX_NOTES] if len(bad) > ll.MAX_NOTES else None,
                      "useless_calls": [{k: c[k] for k in ("reply", "name", "args", "limit", "check")} for c in calls if c["limit"]],
                      "repeats_allowed": [{k: c[k] for k in ("reply", "name", "args", "result")} for c in calls if c["same_call_before"] and not c["limit"]]})
        print(domain, {k: found[-1][k] for k in ("replies", "calls", "kinds", "checks", "tools_would_close_in_reply")}, "allowed repeats:", len(found[-1]["repeats_allowed"]), flush=True)
    total = {"questions": len(found), "calls": sum(q["calls"] for q in found), "useless": sum(q["useless"] for q in found), "questions with a useless call": [q["domain"] for q in found if q["useless"]],
             "kinds": dict(sum((collections.Counter(q["kinds"]) for q in found), collections.Counter())), "checks on the real server": dict(sum((collections.Counter(q["checks"]) for q in found), collections.Counter())),
             "tools would close in": {q["domain"]: q["tools_would_close_in_reply"] for q in found if q["tools_would_close_in_reply"]}, "same call as before, but allowed": sum(len(q["repeats_allowed"]) for q in found)}
    print(json.dumps(total, indent=1))
    return {"total": total, "questions": found}


# ---------------------------------------------------------------- correct paths

def ids_to_avoid():
    text = subprocess.run(["git", "-C", str(REPO), "show", "origin/setup/project-structure:vakra-advanced/eval/splits.json"], check=True, capture_output=True, text=True).stdout
    found = set()

    def walk(x):
        for y in [*x.keys(), *x.values()] if isinstance(x, dict) else x if isinstance(x, list) else []:
            walk(y)
        if isinstance(x, str):
            found.add(x)
    walk(json.loads(text))
    return found


def reference_paths():
    avoid, picked, left_out = ids_to_avoid(), collections.defaultdict(list), 0
    for path in sorted((TRAIN / "output").glob("*.json")):
        for r in load(path):
            if any(a in r["uuid"] or r["uuid"] in a for a in avoid if len(a) > 8):
                left_out += 1
                continue
            picked[path.stem].append((r["uuid"], r["output"][0]["sequence"]["tool_call"]))
    print("paths:", sum(map(len, picked.values())), "domains:", len(picked), "left out (mini_dev and final):", left_out, flush=True)
    return picked, left_out


def ready(server, call, made):
    """A reference call as the server needs it, made with the functions of the official evaluator. Some references leave out the
    name of the table in a column ("FL_DATE" for "Airlines_FL_DATE"); it is added if exactly one column fits."""
    from evaluator.mcp_tools import _coerce_args_to_schema, _resolve_gt_reference
    args = {{"data": "data_label", "data_1": "data_label_1", "data_2": "data_label_2"}.get(k, k): v for k, v in call["arguments"].items()}
    args = {k: _resolve_gt_reference(v, made, k) for k, v in args.items()}
    full = lambda c: next(iter(x), c) if c not in server.columns and len(x := [y for y in server.columns if y.endswith("_" + str(c))]) == 1 else c
    if args.get("key_name") == "":  # the server refuses an empty name; without it the tool uses the same default
        del args["key_name"]
    if args.get("key_name"):
        args["key_name"] = [full(c) for c in args["key_name"]] if isinstance(args["key_name"], list) else full(args["key_name"])
    return _coerce_args_to_schema(args, server.schemas.get(call["name"]))


class Everything:
    def __contains__(self, _):
        return True


def scorer():
    """Does leaving out a useless call lower VAKRA's own Tool, ArgN or ArgV score of a correct path?"""
    sys.path.insert(0, os.path.join(os.getcwd(), "scripts"))
    from error_analysis_script import compare_tool_calls
    paths, out = reference_paths()[0], []
    for domain, group in paths.items():
        for uuid, path in group:
            left = on_paper(path, True)
            if len(left) < len(path) - 1:
                full, less = compare_tool_calls(path[1:], path[1:]), compare_tool_calls(path[1:], left)
                out.append({"domain": domain, "uuid": uuid, "calls": len(path) - 1, "left": len(left), "not_run": [c["name"] for c in path[1:] if c not in left], "all calls": full == less, "score": full})
    print(json.dumps([{k: v for k, v in o.items() if k != "score"} for o in out], indent=1), out[0]["score"][:2] if out else "")
    return {"correct paths with a useless call": len(out), "same official Tool, ArgN and ArgV score without it": sum(o["all calls"] for o in out), "details": [{k: v for k, v in o.items() if k != "score"} for o in out]}


def on_paper(path, left=False):
    """The same check without the server, so that also a path that is too slow for the server is covered."""
    tables, useless, kept = ll.Tables(), 0, []
    for i, c in enumerate(path[1:]):
        args = {{"data": "data_label", "data_1": "data_label_1", "data_2": "data_label_2"}.get(k, k): v for k, v in c["arguments"].items()}
        found = bool(tables.useless(c["name"], args))
        useless += found
        kept += [] if found else [c]
        makes_table = ll.is_filter(c["name"]) or ll.is_sort(c["name"]) or c["name"].startswith("transform_data") or c["name"] in ("concatenate_data", "retrieve_data")
        tables.add(c["name"], args, json.dumps({"handle": f"${c['label']}$"}) if makes_table else f"result {i}")
        for t in tables.known.values():
            t["columns"] = Everything()
    return kept if left else useless


async def one_path(server, uuid, path, seconds):
    """Run a correct path on the real server. Every call counts as one reply of the model."""
    async with asyncio.timeout(seconds):
        peek = await server.open(uuid)
        tables, made, out = ll.Tables(), {path[0]["label"]: peek}, []
        for c in path[1:]:
            args = ready(server, c, made)
            useless = tables.useless(c["name"], args)
            real = await server.call(c["name"], args)
            tables.add(c["name"], args, real)
            try:
                made[c["label"]] = json.loads(real)
            except ValueError:
                made[c["label"]] = real
            out.append({"name": c["name"], "args": args, "limit": useless and useless[0], "check": judge(*useless[:2], real) if useless else None,
                        "repeated": sum((x["name"], x["args"]) == (c["name"], args) for x in out), "error": "error" in real[:40].lower(), "result": real[:160]})
        return out


async def with_limit(server, uuid, path):
    """The same path with the limit switched on: a call that is not run hands on the earlier result. Is the end the same?"""
    peek = await server.open(uuid)
    limit, made, saved, text = ll.Limit(), {path[0]["label"]: peek}, [], None
    for n, c in enumerate(path[1:], 1):
        args = ready(server, c, made)
        text, skipped = await limit(c["name"], args, str(n), n, (), lambda: server.call(c["name"], args))
        text = text.split("\n\nNote: ")[0]
        if not skipped:
            saved.append({"name": c["name"], "arguments": args})
        try:
            made[c["label"]] = json.loads(text)
        except ValueError:
            made[c["label"]] = text
    return {"closed": limit.closed, "last": plain(text), "calls": len(path) - 1, "run": len(saved)}


async def reference(parallel, seconds):
    paths, left_out = reference_paths()
    if only := os.environ.get("DOMAINS"):  # to try the test itself on a few domains
        paths = {d: paths[d] for d in only.split(",")}
    gate, done, partial = asyncio.Semaphore(parallel), [], OUT / "reference_paths.jsonl"
    old = {r["uuid"]: r for r in rows(partial)} if partial.exists() else {}

    async def domain(name):
        async with gate:
            server = Session(name)
            for uuid, path in paths[name]:
                if uuid in old and not old[uuid].get("error"):
                    done.append(old[uuid])
                    continue
                row = {"domain": name, "uuid": uuid, "style": "SLOT" if any(c["name"] in ("filter_data", "retrieve_data", "aggregate_data") for c in path) else "SEL", "length": len(path) - 1, "on_paper": on_paper(path)}
                try:
                    calls = await one_path(server, uuid, path, seconds)
                    row |= {"calls": len(calls), "failed_calls": sum(c["error"] for c in calls), "first_error": next((c["name"] + ": " + c["result"] for c in calls if c["error"]), None), "exact_repeats": sum(c["repeated"] > 0 for c in calls),
                            "useless": [{k: c[k] for k in ("name", "args", "limit", "check")} for c in calls if c["limit"]]}
                    if row["useless"]:
                        row["with_limit"] = await with_limit(server, uuid, path)
                        full = await with_limit_off(server, uuid, path)
                        row["same_end"] = row["with_limit"]["last"] == full
                        row["with_limit"].pop("last")
                except BaseException as e:
                    if isinstance(e, (KeyboardInterrupt, SystemExit)):
                        raise
                    row["error"] = f"{type(e).__name__}: {e}"[:200]
                    try:
                        await server.close()
                    except BaseException:
                        pass
                    server = Session(name)
                done.append(row)
                with open(partial, "a", encoding="utf-8") as f:
                    f.write(json.dumps(row, ensure_ascii=False) + "\n")
            try:
                await server.close()
            except BaseException:
                pass
            print("DONE", name, len(paths[name]), f"{len(done)}/{sum(map(len, paths.values()))}", flush=True)
    await asyncio.gather(*(domain(d) for d in paths))
    return summary(done, left_out)


async def with_limit_off(server, uuid, path):
    peek = await server.open(uuid)
    made, text = {path[0]["label"]: peek}, None
    for c in path[1:]:
        text = await server.call(c["name"], ready(server, c, made))
        try:
            made[c["label"]] = json.loads(text)
        except ValueError:
            made[c["label"]] = text
    return plain(text)


def summary(done, left_out):
    out = {"left out (mini_dev and final)": left_out}
    for style in ("SLOT", "SEL", "all"):
        mine = [r for r in done if style in (r["style"], "all")]
        run = [r for r in mine if not r.get("error")]
        flagged = [r for r in run if r["useless"]]
        out[style] = {"paths": len(mine), "run on the real server": len(run), "not finished": len(mine) - len(run), "calls": sum(r["calls"] for r in run), "paths with a failed call": sum(r["failed_calls"] > 0 for r in run),
                      "on paper, all paths: paths with a call that is not run": sum(r["on_paper"] > 0 for r in mine), "on paper: paths where the tools close": sum(r["on_paper"] > ll.MAX_NOTES or r["length"] >= ll.MAX_REPLIES - 1 for r in mine), "longest path": max((r["length"] for r in mine), default=0), "paths with an exact repeat": sum(r["exact_repeats"] > 0 for r in run),
                      "paths with a call that is not run": len(flagged), "calls not run": sum(len(r["useless"]) for r in flagged),
                      "kinds": dict(collections.Counter(u["limit"] for r in flagged for u in r["useless"])), "checks on the real server": dict(collections.Counter(u["check"] for r in flagged for u in r["useless"])),
                      "paths where the tools close": sum(bool(r["with_limit"]["closed"]) for r in flagged) + sum(r["length"] >= ll.MAX_REPLIES - 1 for r in run if not r["useless"]),
                      "same last result with the limit": f"{sum(r['same_end'] for r in flagged)}/{len(flagged)}",
                      "paths longer than an 8-step limit allows": sum(r["length"] > 8 for r in mine)}
    return out


# ---------------------------------------------------------------- scripted model

class Fake:
    """VAKRA's own functions on small tables, with the table names of its server. A fresh one numbers its tables from 1 again."""

    def __init__(self, slow=0, broken=0):
        from environment.m3.python_tools.tools.tool_registry import SlotFillingTools
        self.tools = SlotFillingTools(use_io_wrappers=False, use_pydantic_signatures=True).tools  # the settings of the server
        start = {"x_city": ["Rome", "Rome", "Oslo", "Bern"], "x_n": [3, 1, 2, 2], "x_day": ["2020-01-01", "2021-01-01", "2020-01-01", "2022-01-01"],
                 "_dtypes": {"x_city": "object", "x_n": "int64", "x_day": "object"}}
        self.store, self.count, self.runs, self.errors, self.slow, self.broken = {"t": start}, collections.Counter(), [], 0, slow, broken

    async def call(self, name, args):
        self.runs.append([name, args])
        if self.slow:
            await asyncio.sleep(self.slow)
        if self.broken and len(self.runs) == self.broken:
            raise ConnectionError("the server is gone")
        inner = {{"data_label": "data", "data_label_1": "data_1", "data_label_2": "data_2"}.get(k, k): self.store.get(v, v) if k.startswith("data_label") else v for k, v in args.items() if v is not None}
        data = inner.get("data") or inner.get("data_1")
        if isinstance(data, dict) and inner.get("key_name") and inner["key_name"] not in data:
            self.errors += 1
            return json.dumps({"error": f"Invalid key_name ['{inner['key_name']}']"})
        try:
            result = self.tools[name](**inner)
        except Exception as e:
            self.errors += 1
            return f"Input validation error: {e}"
        if not isinstance(result, dict):
            return json.dumps(result, default=lambda x: x.model_dump())
        kind = "filtered" if ll.is_filter(name) else "sorted" if ll.is_sort(name) else name.split("_")[0]
        self.count[kind] += 1
        label = f"{kind}_{self.count[kind]}"
        self.store[label] = result
        columns = [k for k in result if k != "_dtypes"]
        return json.dumps({"handle": label, "num_records": len(result[columns[0]]), "key_details": [{"name": k, "first_3_values": result[k][:3]} for k in columns]}, default=str)


def flt(label, value="Rome", key="x_city", condition="equal_to"):
    return "filter_data", {"data_label": label, "key_name": key, "value": value, "condition": condition}


def srt(label, key="x_n", ascending=True):
    return "sort_data", {"data_label": label, "key_name": key, "ascending": ascending}


def cut(label, key):
    return "transform_data", {"data_label": label, "key_name": key, "operation_type": "substring", "operation_args": {"start_index": 0, "end_index": 4}}


def join(a, b):
    return "concatenate_data", {"data_label_1": a, "data_label_2": b}


F, END = flt("t"), "The answer is 1."
# replies of the scripted model (a text is a final answer; without tools it gives its last text, if it has one) -> expected: answer, calls run, calls not run, requests, reason for closing
SCENARIOS = {
    "normal question": ([[F], [flt("filtered_1", "2020-01-01", "x_day")], END], (END, 2, 0, 3, None)),
    "same call once, then the answer": ([[F], [F], END], (END, 1, 1, 3, None)),
    "same call twice, then a new call": ([[F], [F], [F], [flt("t", "Oslo")], END], (END, 2, 2, 5, None)),
    "ignores the notes": ([[F]] * 9 + [END], (END, 1, 3, 5, "useless calls")),
    "ignores the notes and still calls a tool when they are closed": ([[F]] * 30, ("", 1, 3, 5, "useless calls")),
    "two calls in turn": ([[F], [flt("t", "Oslo")]] * 6 + [END], (END, 2, 3, 6, "useless calls")),
    "chain of the same filter": ([[F]] + [[flt("filtered_1")]] * 9, ("", 1, 3, 5, "useless calls")),
    "same filter on a table made from the filtered one": ([[F], [srt("filtered_1")], [flt("sorted_1")], END], (END, 2, 1, 4, None)),
    "same calls twice in one reply": ([[F, F], END], (END, 1, 1, 2, None)),
    "one reply with three useless calls counts once": ([[F], [F, F, F], [flt("t", "Oslo")], END], (END, 2, 3, 4, None)),
    "useful and useless call in the reply that closes the tools": ([[F], [F], [F], [F, flt("t", "Oslo")], END], (END, 2, 3, 5, "useless calls")),
    "same error again": ([[flt("t", "a", "wrong")], [flt("t", "a", "wrong")], [F], END], (END, 2, 1, 4, None)),
    "ALLOWED: a table that did not exist before is used": ([[srt("filtered_1")], [F], [flt("filtered_1", "Rome", condition="contains")], END], (END, 3, 0, 4, None)),
    "ALLOWED: same call, its table exists only now": ([[srt("filtered_1")], [F], [srt("filtered_1")], END], (END, 3, 0, 4, None)),
    "ALLOWED: same filter on another table": ([[F], [srt("t")], [flt("sorted_1")], END], (END, 3, 0, 4, None)),
    "ALLOWED: same filter after its column was changed": ([[F], [cut("filtered_1", "x_city")], [flt("transform_1")], END], (END, 3, 0, 4, None)),
    "same filter after another column was changed": ([[F], [cut("filtered_1", "x_day")], [flt("transform_1")], END], (END, 2, 1, 4, None)),
    "ALLOWED: the same transform again on its own result": ([[cut("t", "x_day")], [cut("transform_1", "x_day")], [cut("transform_2", "x_day")], END], (END, 3, 0, 4, None)),
    "ALLOWED: another value, condition or column": ([[F], [flt("filtered_1", "Oslo")], [flt("filtered_1", condition="not_equal_to")], [flt("filtered_1", "2020-01-01", "x_day")], END], (END, 4, 0, 5, None)),
    "same sort after a filter": ([[srt("t")], [flt("sorted_1")], [srt("filtered_1")], END], (END, 2, 1, 4, None)),
    "ALLOWED: same sort after another sort": ([[srt("t")], [srt("sorted_1", "x_day")], [srt("sorted_2")], END], (END, 3, 0, 4, None)),
    "ALLOWED: filter after joining with an unfiltered table": ([[F], [join("filtered_1", "t")], [flt("concatenate_1")], END], (END, 3, 0, 4, None)),
    "filter after joining two tables with this filter": ([[F], [srt("filtered_1")], [join("filtered_1", "sorted_1")], [flt("concatenate_1")], END], (END, 3, 1, 5, None)),
    "ALLOWED: column that is no longer in the table": ([[F], [("retrieve_data", {"data_label": "filtered_1", "key_name": "x_n"})], [flt("retrieve_1")], END], (END, 3, 0, 4, None)),
    "ALLOWED: a later call of the reply needs the table of the useless call": ([[F, flt("filtered_1"), srt("filtered_2")], END], (END, 3, 0, 2, None)),
    "ALLOWED: the same, with the call from an earlier reply": ([[F], [F, srt("filtered_2")], END], (END, 3, 0, 3, None)),
    "later calls use only tables that exist": ([[F], [F, srt("filtered_1"), flt("t", "Oslo")], END], (END, 3, 1, 3, None)),
    "reply limit with calls that are all different": ([[flt("t", f"city {i}")] for i in range(30)], ("", 14, 0, 15, "reply limit")),
}


ERRORS = {"ALLOWED: column that is no longer in the table": 1, "same error again": 1, "ALLOWED: a table that did not exist before is used": 1, "ALLOWED: same call, its table exists only now": 1}


async def talk(script, fake, limited, questions=1, seconds=300):
    """Run the scripted model through VAKRA's agent. Returns the last answer, all requests and the log."""
    from agents.agent_interface import LangGraphReActAgent
    from langchain_core.tools import StructuredTool
    from langchain_openai import ChatOpenAI
    requests, events = [], []

    def write(name, **fields):  # the same parameters as runner.write, which a log field must not repeat
        events.append(fields)

    class Model(http.server.BaseHTTPRequestHandler):
        def log_message(self, *_):
            pass

        def do_POST(self):
            body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
            requests.append(body)
            n = sum(m["role"] == "assistant" for m in body["messages"])
            reply = script[min(n, len(script) - 1)] if body.get("tools") or not isinstance(script[-1], str) else script[-1]
            message = {"role": "assistant", "content": reply if isinstance(reply, str) else ""}
            if not isinstance(reply, str):
                message["tool_calls"] = [{"id": f"c{n}_{i}", "type": "function", "function": {"name": a, "arguments": json.dumps(x)}} for i, (a, x) in enumerate(reply)]
            data = json.dumps({"id": "x", "object": "chat.completion", "created": 1, "model": "m", "usage": {"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
                               "choices": [{"index": 0, "message": message, "finish_reason": "stop"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(data)))
            self.end_headers()
            self.wfile.write(data)

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Model)
    threading.Thread(target=server.serve_forever, daemon=True).start()

    def tool(name, fields):
        from pydantic import create_model
        from typing import Any, Optional

        async def go(**kwargs):
            return await fake.call(name, kwargs)
        return StructuredTool(name=name, description=name, coroutine=go, args_schema=create_model(name, **{f: (Optional[Any], None) for f in fields}))
    tools = [tool("filter_data", ("data_label", "key_name", "value", "condition")), tool("sort_data", ("data_label", "key_name", "ascending")), tool("retrieve_data", ("data_label", "key_name")),
             tool("transform_data", ("data_label", "key_name", "operation_type", "operation_args")), tool("concatenate_data", ("data_label_1", "data_label_2"))]
    LangGraphReActAgent._build_agent = (lambda self, t: ll.Limited(self._llm, t, write, lambda: "t")) if limited else BUILD
    agent = LangGraphReActAgent(llm=ChatOpenAI(model="m", api_key="x", base_url=f"http://127.0.0.1:{server.server_port}/v1", temperature=0, max_retries=0), tools=tools, initial_data_handle="t")
    try:
        for _ in range(questions):
            answer = await asyncio.wait_for(agent.run("How many rows?"), seconds)
        return answer, requests, events
    finally:
        server.shutdown()


async def scenarios():
    out = {}
    for title, (script, expected) in SCENARIOS.items():
        fake = Fake()
        answer, requests, events = await talk(script, fake, True)
        skipped = [e for e in events if e["event"] == "not run"]
        got = (answer.content, len(fake.runs), len(skipped), len(requests), next((e["reason"] for e in events if e["event"] == "tools closed"), None))
        saved, again = [[c["tool_name"], c["arguments"]] for c in answer.tool_calls], Fake()
        numbers = [ll.CLOSED.join([await again.call(*c), ""]).removesuffix(ll.CLOSED) == s["result"].removesuffix(ll.CLOSED) for c, s in zip(saved, answer.tool_calls)]
        checks = {"as expected": got == expected, "saved calls = calls that were run": [[n, {k: v for k, v in a.items() if v is not None}] for n, a in fake.runs] == saved,
                  "running the saved calls again gives the same tables and names": all(numbers), "no unplanned tool error": fake.errors == ERRORS.get(title, 0),
                  "tools offered until they close, then none": [bool(r.get("tools")) for r in requests] == [True] * (len(requests) - bool(got[4])) + [False] * bool(got[4]),
                  "every call has an answer in every request": all({c["id"] for m in r["messages"] for c in m.get("tool_calls") or []} == {m["tool_call_id"] for m in r["messages"] if m["role"] == "tool"} for r in requests)}
        if not skipped and not got[4]:
            plain_answer, before, _ = await talk(script, Fake(), False)
            checks["requests and result identical to the baseline agent"] = before == requests and plain_answer.content == answer.content and plain_answer.tool_calls == answer.tool_calls and plain_answer.trajectory == answer.trajectory
        out[title] = {"passed": all(checks.values()), "answer, calls run, calls not run, requests, reason for closing": got, "checks": checks,
                      "last text to the model": requests[-1]["messages"][-1]["content"][-330:] if skipped or got[4] else None}
        print("ok  " if out[title]["passed"] else "FAIL", title, got, "" if out[title]["passed"] else (expected, checks), flush=True)

    async def failing(limited, **how):
        fake, start = Fake(**{k: v for k, v in how.items() if k != "seconds"}), time.monotonic()
        try:
            await talk([[F], [flt("t", "Oslo")], END], fake, limited, seconds=how.get("seconds", 300))
            return "no error", len(fake.runs)
        except BaseException as e:
            return type(e).__name__, len(fake.runs), round(time.monotonic() - start)
    for title, how in {"lost tool server: same error as the baseline": {"broken": 2}, "time limit: still stops the question": {"slow": 2, "seconds": 3}}.items():
        with_it, without = await failing(True, **how), await failing(False, **how)
        out[title] = {"passed": with_it == without and with_it[0] in ("ConnectionError", "TimeoutError"), "with": with_it, "without": without}
        print("ok  " if out[title]["passed"] else "FAIL", title, with_it, without)
    fake = Fake()
    _, requests, events = await talk([[F], [F], [F], [flt("t", "Oslo")], END], fake, True, questions=2)
    out["next question starts from zero"] = {"passed": len(fake.runs) == 4 and [e["event"] for e in events].count("tools closed") == 0 and len(requests) == 10, "calls run": len(fake.runs)}
    print("ok  " if out["next question starts from zero"]["passed"] else "FAIL", "next question starts from zero")
    print(sum(s["passed"] for s in out.values()), "of", len(out))
    return out


# ---------------------------------------------------------------- replay of the 25 questions

def by_question(path):
    found = collections.defaultdict(list)
    for r in rows(path):
        if "messages" in r:
            found[next(m["content"] for m in r["messages"] if m["role"] == "user")].append(r)
    return found


async def official(domain, uuid, calls):
    """The replay code of the official evaluator, on calls from a prediction."""
    from evaluator.mcp_tools import execute_tools_batch
    server = Session(domain)
    await server.open(uuid)
    out = await execute_tools_batch(server.session, [[[{"name": c["name"], "arguments": c["arguments"]} for c in calls][-20:]]], server.schemas)
    await server.close()
    return out[0][0]


async def replay(without, with_it):
    ids, a, b, out = load(MCP1 / "baseline/config.json")["ids"], by_question(without / "requests.jsonl"), by_question(with_it / "requests.jsonl"), []
    events = rows(with_it / "loop_limit.jsonl")
    for domain, uuid in ids.items():
        query = load(f"data/splits/mcp1_mini_dev/capability_1_bi_apis/input/{domain}.json")[0]["dialogue"]["turns"][0]["query"]
        p, q = (load(f / "predictions" / f"{domain}.json")[0] for f in (without, with_it))
        skipped = [e for e in events if e["query"] == query and e["event"] == "not run"]
        closed = next((e["reason"] for e in events if e["query"] == query and e["event"] == "tools closed"), None)
        first = min((e["reply"] for e in skipped), default=None)
        until = first if first else max(len(a[query]), len(b[query]))
        row = {"domain": domain, "requests": [len(a[query]), len(b[query])], "calls_not_run": len(skipped), "first_in_reply": first, "tools_closed": closed,
               "same_requests_until_then": a[query][:until] == b[query][:until] and len(b[query]) >= until,
               "same_prediction": {k: v for k, v in p.items() if k != "duration_s"} == {k: v for k, v in q.items() if k != "duration_s"}}
        calls = q["output"][0]["sequence"]["tool_call"] if q["output"] else []
        if calls:  # what the agent saw, without our texts, against the official replay of the saved calls
            messages = b[query][-1]["messages"]
            seen, notes = {}, 0
            order = [c["id"] for m in messages for c in m.get("tool_calls") or []]
            for m in messages:
                if m["role"] == "tool":
                    seen[m["tool_call_id"]] = m["content"].replace(ll.CLOSED, "")
                    notes += "\n\nNote: " in m["content"]
            shown = [seen[i] for i in order if "\n\nNote: " not in seen[i]]
            got = await official(domain, uuid, calls)
            row |= {"saved_calls": len(calls), "official_replay_same": sum(x == y for x, y in zip(shown[-20:], got)), "official_replay_differs": [{"call": c, "agent": x[:150], "evaluator": y[:150]} for c, x, y in zip(calls[-20:], shown[-20:], got) if x != y], "notes_in_messages": notes}
            if skipped:  # the counter-test: what if the calls that were not run had been saved too?
                everything = [{"name": c["function"]["name"], "arguments": json.loads(c["function"]["arguments"])} for m in messages for c in m.get("tool_calls") or []]
                kept = [i for i, x in enumerate(order) if "\n\nNote: " not in seen[x]]
                other = await official(domain, uuid, everything)
                row["with_skipped_calls_saved_different_results"] = sum(other[i] != seen[order[i]] for i in kept) if len(everything) <= 20 else None
        out.append(row)
        print(row, flush=True)
    untouched = [r for r in out if not r["calls_not_run"]]
    total = {"questions": len(out), "questions with a call not run": [r["domain"] for r in out if r["calls_not_run"]], "tools closed": {r["domain"]: r["tools_closed"] for r in out if r["tools_closed"]},
             "requests before the first note identical": f"{sum(r['same_requests_until_then'] for r in out)}/{len(out)}", "untouched questions with the same prediction": f"{sum(r['same_prediction'] for r in untouched)}/{len(untouched)}",
             "saved calls whose official replay gives what the agent saw": f"{sum(r.get('official_replay_same', 0) for r in out)}/{sum(min(r.get('saved_calls', 0), 20) for r in out)}",
             "requests without and with the limit": [sum(r["requests"][i] for r in out) for i in (0, 1)],
             "scores without and with the limit (fake model)": [load(f / "scores.json")["summary"]["all"] if (f / "scores.json").exists() else None for f in (without, with_it)]}
    print(json.dumps(total, indent=1))
    return {"total": total, "questions": out}


if __name__ == "__main__":
    what = sys.argv[1]
    ids = load(MCP1 / "baseline/config.json")["ids"]
    if what == "development":
        save(what, asyncio.run(saved_calls(MCP1 / "baseline", ids)))
    elif what == "side_runs":
        save(what, {n: asyncio.run(saved_calls(REPO / "results/subtask1" / n, ids)) for n in ("no_limit_control", "max_tokens_1024_test")})
    elif what == "reference":
        result = asyncio.run(reference(int(sys.argv[3]), int(sys.argv[4])))
        print(json.dumps(result, indent=1))
        save(what, result)
    elif what == "scorer":
        save(what, scorer())
    elif what == "scenarios":
        from agents.agent_interface import LangGraphReActAgent
        BUILD = LangGraphReActAgent._build_agent
        save(what, asyncio.run(scenarios()))
    elif what in ("replay", "replay_following"):
        save(what, asyncio.run(replay(Path(sys.argv[3]), Path(sys.argv[4]))))
