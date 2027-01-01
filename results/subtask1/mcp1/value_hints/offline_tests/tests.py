"""Tests of the real column values, without a model. Reference answers are used only here, to judge the lookup.

Usage (from the VAKRA folder, in its environment): python tests.py <tune|holdout|special|leak|replay> <repo> [arguments]
tune/holdout: does the lookup show the stored value that the reference filters on? Questions from the training split, without
              the ids of mini_dev and final (only the ids of final are read). The two parts have different domains.
special:      empty values, special characters, errors, time limit, a lost server
leak:         look up the 25 questions again with only a copy of the input folder, log every file that is opened, count the calls
              independently (every request that a session sends), and compare with hints.json
replay:       compare two runs with a fake model that sends the saved replies of the baseline: without and with the values
"""
import asyncio
import collections
import hashlib
import json
import logging
import os
import random
import re
import subprocess
import sys
from pathlib import Path

REPO, OUT = Path(sys.argv[2]), Path(__file__).resolve().parent
sys.path[:0] = [os.getcwd(), str(REPO / "scripts/mcp1")]
import value_hints as vh

TRAIN = Path("data/train/capability_1_bi_apis")
EQUAL = ("filter_data", "select_data_equal_to")


def ids_to_avoid():
    text = subprocess.run(["git", "-C", str(REPO), "show", "origin/setup/project-structure:vakra-advanced/eval/splits.json"],
                          check=True, capture_output=True, text=True).stdout
    found = set()

    def walk(x):
        if isinstance(x, dict):
            [walk(y) for y in [*x.keys(), *x.values()]]
        elif isinstance(x, list):
            [walk(y) for y in x]
        else:
            found.add(str(x))
    walk(json.loads(text))
    return found


def is_number(v):
    try:
        float(v)
        return True
    except (TypeError, ValueError):
        return False


def sample(part, per_style):
    """Questions whose reference has an "equal to" filter with a text value. Domains are split by the hash of their name."""
    avoid, picked, left_out = ids_to_avoid(), [], 0
    for path in sorted((TRAIN / "output").glob("*.json")):
        if ("tune" if int(hashlib.sha256(path.stem.encode()).hexdigest(), 16) % 2 else "holdout") != part:
            continue
        pool = {"SLOT": [], "SEL": []}
        for r in json.loads(path.read_text()):
            if any(r["uuid"] == a or r["uuid"] in a for a in avoid):
                left_out += 1
                continue
            o = r["output"][0]
            wanted = [(c["arguments"]["key_name"], c["arguments"]["value"]) for c in o["sequence"]["tool_call"] if c["name"] in EQUAL
                      and c["arguments"].get("condition", "equal_to") == "equal_to" and not is_number(c["arguments"].get("value"))
                      and isinstance(c["arguments"].get("value"), str)]
            if wanted:
                style = "SLOT" if any(c["name"] in ("filter_data", "retrieve_data", "aggregate_data") for c in o["sequence"]["tool_call"]) else "SEL"
                pool[style].append((path.stem, r["uuid"], o["query"], style, wanted))
        for style, rows in pool.items():
            picked += random.Random(path.stem + style).sample(rows, min(per_style, len(rows)))
    print(part, "questions:", len(picked), "| domains:", len({p[0] for p in picked}), "| left out (mini_dev and final):", left_out, flush=True)
    return picked


CAPS = (15, 30, 60, 90, 120)


async def coverage(part, per_style, parallel, seconds):
    import benchmark_runner as bench

    cfg, gate, rows = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1], asyncio.Semaphore(parallel), []

    async def one(domain, uuid, question, style, wanted):
        async with gate:
            got = await vh.lookup_one(cfg, domain, uuid, question, seconds)  # the reference values are not passed on
        shown = {c: v["values"] for c, v in got["columns"].items() if f"- {c} (" in got["text"]}
        lower = question.lower()
        rows.append({"domain": domain, "uuid": uuid, "style": style, "rows": got.get("rows"), "complete": got["complete"], "error": got.get("error"),
                     "calls": got["calls"], "seconds": got["seconds"], "seconds_with_start": got["seconds_with_start"], "characters": len(got["text"]), "columns_shown": len(shown),
                     "values": [{"column": c, "value": v, "shown": v in shown.get(c, []), "at": got["columns"].get(c, {}).get("at"), "shown_in_another_column": any(v in x for x in shown.values()),
                                 "exactly_in_question": v in question, "in_question_ignoring_case": v.lower() in lower} for c, v in wanted]})
        print("DONE", domain, style, f"{sum(v['shown'] for v in rows[-1]['values'])}/{len(wanted)}", got["seconds"], got.get("error") or "", flush=True)
    await asyncio.gather(*(one(*q) for q in sample(part, per_style)))
    return {"summary": summary(rows), "details": sorted(rows, key=lambda r: (r["domain"], r["uuid"]))}


def summary(rows):
    out = {}
    for style in ("SLOT", "SEL", "all"):
        mine = [r for r in rows if style in (r["style"], "all")]
        values = [v for r in mine for v in r["values"]]
        hard = [v for v in values if not v["exactly_in_question"]]
        times = sorted(r["seconds"] for r in mine)
        out[style] = {"questions": len(mine), "all values shown": f"{sum(all(v['shown'] for v in r['values']) for r in mine)}/{len(mine)}",
                      "values shown": f"{sum(v['shown'] for v in values)}/{len(values)}",
                      "values shown, not written exactly in the question": f"{sum(v['shown'] for v in hard)}/{len(hard)}",
                      "stopped by the time limit": sum(not r["complete"] and not r["error"] for r in mine), "lookup failed": sum(bool(r["error"]) for r in mine),
                      "median / p90 / longest seconds": [times[len(times) // 2], times[int(len(times) * .9)], times[-1]] if times else None,
                      "values shown with a limit of n seconds": {n: sum(v["shown"] and v["at"] <= n for v in values) for n in CAPS},
                      "questions longer than n seconds": {n: sum(t > n for t in times) for n in CAPS},
                      "seconds to start the session and load the table (median, longest)": [sorted(r["seconds_with_start"] - r["seconds"] for r in mine)[len(mine) // 2].__round__(1), round(max(r["seconds_with_start"] - r["seconds"] for r in mine), 1)] if mine else None,
                      "calls per question": round(sum(r["calls"] or 0 for r in mine) / max(len(mine), 1), 1),
                      "characters per question": round(sum(r["characters"] for r in mine) / max(len(mine), 1)),
                      "columns shown per question": round(sum(r["columns_shown"] for r in mine) / max(len(mine), 1), 1)}
    return out


class Fake:
    """VAKRA's own filter and column functions on one table in memory, with the replies of its server. Counts every call."""

    def __init__(self, table, style, slow=0, broken=()):
        from environment.m3.python_tools.tools import slot_filling_tools as functions
        self.f, self.store, self.style, self.slow, self.broken, self.count = functions, {"t0": table}, style, slow, broken, 0
        self.tools = {"filter_data", "retrieve_data"} if style == "SLOT" else {"select_data_contains", "compute_data_count"}

    def peek(self, handle):
        t = self.store[handle]
        return {"handle": handle, "num_records": len(next(iter(t.values()))),
                "key_details": [{"name": k, "dtype": "int64" if all(isinstance(v, int) for v in x) and x else "object", "first_3_values": x[:3]}
                                for k, x in t.items() if k != "_dtypes"]}

    async def __call__(self, name, args):
        self.count += 1
        await asyncio.sleep(self.slow)
        args = dict(args)
        if args["key_name"] in self.broken:
            return "Input validation error: this column is broken"
        table = {k: list(v) for k, v in self.store[args.pop("data_label")].items() if k != "_dtypes"}
        assert name in self.tools, name
        if name == "compute_data_count":
            return str(len({v for v in table[args["key_name"]] if v is not None}))
        if name == "select_data_contains":
            name, args = "filter_data", {**args, "condition": "contains"}
        try:
            out = getattr(self.f, name)(table, **args)
        except Exception as e:
            return f"Input validation error: {e}"
        handle = f"t{len(self.store)}"
        self.store[handle] = out
        return json.dumps(self.peek(handle))


async def special():
    import contextlib
    import time

    import benchmark_runner as bench

    out = {}
    odd = ["a|b (x)", "C++ [beta]", "O'Neil", "Café", "東京", "100% cotton", "back\\slash", "Two\nlines", "$5.00", "^start", "UPPER case", "upper Case"]
    for style in ("SLOT", "SEL"):
        lost = []
        for v in odd:
            table = {"id": list(range(40)), "c": [f"filler {i}" for i in range(20)] + [None, "", v] + [f"more {i}" for i in range(17)]}
            fake = Fake(table, style)
            got = await vh.lookup(fake, f'Which rows have "{v}" in them?', fake.peek("t0"))
            if v not in got["columns"].get("c", {}).get("values", []) or got["failed_columns"] or got["calls"] != fake.count:
                lost.append(v)
        out[f"{style}: values with special characters found"] = {"passed": not lost, "found": f"{len(odd) - len(lost)}/{len(odd)}", "lost": lost}

    rng, wrong, n = random.Random(0), collections.Counter(), 0
    words = ["red", "Red", "blue", "Blue Car", "red car", "", None, "x" * 200, "car", "old red car", "(red)", "red|blue"]
    for style in ("SLOT", "SEL"):
        for _ in range(500):
            n += 1
            size = rng.choice([1, 2, 3, 4, 7, 30])
            table = {"id": list(range(size)), **{c: [rng.choice(words[:rng.choice([3, 6, 12])]) for _ in range(size)] for c in ("p", "q")}}
            fake = Fake(table, style)
            got = await vh.lookup(fake, rng.choice(["Is the red car blue?", "How many old red cars?", "", "the of and", 'Show "Blue Car" rows']), fake.peek("t0"))
            for c, x in got["columns"].items():
                real = {v for v in table[c] if v}
                wrong["a value that is not in the column"] += not set(x["values"]) - {""} <= real
                wrong["more than 5 values"] += len(x["values"]) > vh.SHOW
                wrong["marked as all values, but some are missing"] += f"- {c} (all values)" in got["text"] and set(x["values"]) - {""} != real
            wrong["text too long"] += len(got["text"]) > vh.MAX_TEXT
            wrong["calls counted wrong"] += got["calls"] != fake.count
            wrong["column failed"] += bool([f for f in got["failed_columns"] if any(table[f["column"]])])
    out["random tables"] = {"passed": not sum(wrong.values()), "tables": n, "problems": dict(wrong)}

    big = {f"c{i}": [f"value {i} {j}" for j in range(60)] for i in range(60)}
    fake = Fake(big, "SLOT")
    got = await vh.lookup(fake, "value " + " value ".join(map(str, range(60))), fake.peek("t0"))
    out["60 matching columns: the text stays short"] = {"passed": 0 < len(got["text"]) <= vh.MAX_TEXT, "characters": len(got["text"])}

    table = {f"c{i}": ["red car"] + [f"v{j}" for j in range(30)] for i in range(8)}
    fake, start = Fake(table, "SLOT", slow=0.2), time.monotonic()
    got = await vh.lookup(fake, "Where is the red car?", fake.peek("t0"), seconds=2)
    took = time.monotonic() - start
    out["time limit of 2 s"] = {"passed": took < 2.3 and not got["complete"] and 0 < len(got["columns"]) < 8 and "red car" in got["text"] and got["calls"] == fake.count,
                                "seconds": round(took, 2), "columns kept": len(got["columns"])}

    fake = Fake({"bad": ["red car", "x", "y", "z"], "good": ["red car", "x", "y", "z"]}, "SLOT", broken=("bad",))
    got = await vh.lookup(fake, "Where is the red car?", fake.peek("t0"))
    out["one column gives an error"] = {"passed": list(got["columns"]) == ["good"] and len(got["failed_columns"]) == 1}

    class Lost:
        async def list_tools(self):
            return type("T", (), {"tools": []})

        async def call_tool(self, name, args):
            if name == "get_data":
                return type("R", (), {"content": [type("C", (), {"text": json.dumps(Fake({"c": ["red car", "x"]}, "SLOT").peek("t0"))})]})
            raise ConnectionError("server lost")

    @contextlib.asynccontextmanager
    async def connect(*_):
        yield Lost()
    original, bench.create_client_and_connect = bench.create_client_and_connect, connect
    got = await vh.lookup_one(None, "x", "u", "Where is the red car?")
    bench.create_client_and_connect = original
    out["server lost"] = {"passed": got["text"] == "" and "server lost" in got["error"] and got["calls"] == 2, "calls counted": got["calls"]}

    from agents.agent_interface import LangGraphReActAgent as Agent
    before, answers, limits = Agent.run, [], []

    async def run(self, input):
        answers.append(self._build_system_message())
        await asyncio.sleep(1)
        return "answer"
    Agent.run = run
    agent = Agent.__new__(Agent)
    agent._initial_data_handle, agent._initial_data_peek = "h", {"num_records": 1, "key_details": []}
    plain = agent._build_system_message()
    vh.install({"with": {"text": "\nHINT", "seconds": 0.5}, "slow": {"text": "", "seconds": 9.5}}, lambda *_, **k: limits.append(k["seconds_taken_off"]), 10)
    await agent.run("with"); await agent.run("no values")
    try:
        await agent.run("slow"); cut = False
    except asyncio.TimeoutError:
        cut = True
    out["message and time limit"] = {"passed": answers[:2] == [plain + "\nHINT", plain] and cut and limits == [0.5, 0, 9.5],
                                     "meaning": "values are added at the end; without values the message is unchanged; the lookup time is taken off the limit"}
    for k, v in out.items():
        print("ok  " if v["passed"] else "FAIL", k, {a: b for a, b in v.items() if a != "passed"})
    return out


async def leak(data):
    import shutil
    import tempfile

    import mcp

    hints = {h["uuid"]: h for h in json.loads((OUT.parent / "hints.json").read_text(encoding="utf-8"))}
    copy = Path(tempfile.mkdtemp())
    shutil.copytree(Path(data, "input"), copy / "input")
    fields = {k for p in (copy / "input").glob("*.json") for item in json.loads(p.read_text()) for k in item}
    opened, sent, send = set(), collections.Counter(), mcp.ClientSession.send_request

    async def counted(self, request, *args, **kwargs):  # every request of every session passes here
        sent[request.root.method] += 1
        return await send(self, request, *args, **kwargs)
    mcp.ClientSession.send_request = counted
    sys.addaudithook(lambda event, args: opened.add(str(args[0])) if event == "open" else None)
    await vh.lookup_all(copy, copy / "again.json")
    again = {h["uuid"]: h for h in json.loads((copy / "again.json").read_text(encoding="utf-8"))}
    shutil.rmtree(copy)
    bad = sorted(f for f in opened if "splits.json" in f or "groundtruth" in f or re.search(r"/data/(train|test|splits|mini_dev)/", f))
    same = [u for u in hints if hints[u]["text"] == again[u]["text"]]
    differ = [hints[u]["domain"] for u in hints if u not in same]
    slow = [h["domain"] for h in hints.values() if not h["complete"] or not again[h["uuid"]]["complete"]]
    return {"passed": not bad and set(differ) <= set(slow) and sent["tools/call"] == sum(h["calls"] for h in again.values()),
            "fields of the input files": sorted(fields), "files opened that hold reference answers": bad, "files opened": len(opened),
            "questions": len(again), "same text as in hints.json": len(same), "different text": differ, "stopped by the time limit in one of the two": slow,
            "calls counted": sum(h["calls"] for h in again.values()), "requests counted by the sessions": dict(sent)}


def replay(without, with_values):
    """Each folder: requests.jsonl of the fake model (all messages) and predictions/."""
    hints = {h["query"]: h["text"] for h in json.loads((OUT.parent / "hints.json").read_text(encoding="utf-8"))}

    def read(folder):
        found = collections.defaultdict(list)
        for line in Path(folder, "requests.jsonl").read_text(encoding="utf-8").splitlines():
            r = json.loads(line)
            found[next(m["content"] for m in r["messages"] if m["role"] == "user")].append(r)
        return found
    a, b, out = read(without), read(with_values), collections.Counter()
    problems, handles = [], 0
    for q, text in hints.items():
        out["questions"] += 1
        same_number = len(a[q]) == len(b[q])
        for x, y in zip(a[q], b[q]):
            out["requests"] += 1
            sx, sy = x["messages"][0]["content"], y["messages"][0]["content"]
            handles += sum(m["role"] == "tool" and '"handle"' in str(m["content"]) for m in y["messages"][-1:])
            ok = {"system message = old + values": sy == sx + text, "all other messages": x["messages"][1:] == y["messages"][1:], "tools": x["tools"] == y["tools"],
                  "settings": {k: v for k, v in x.items() if k not in ("messages", "tools")} == {k: v for k, v in y.items() if k not in ("messages", "tools")}}
            for k, v in ok.items():
                out[f"same: {k}"] += v
            if not all(ok.values()):
                problems.append([q[:60], [k for k, v in ok.items() if not v]])
        if not same_number:
            problems.append([q[:60], f"{len(a[q])} and {len(b[q])} requests"])
    predictions = 0
    for p in sorted(Path(without, "predictions").glob("*.json")):
        if not p.stem.endswith("_tools"):
            x, y = (json.loads(Path(f, "predictions", p.name).read_text())[0] for f in (without, with_values))
            predictions += x["output"] == y["output"] and x["status"] == y["status"]
    return {"passed": not problems and predictions == len(hints), **out, "tool replies with a table number": handles,
            "same predictions (calls and answers)": f"{predictions}/{len(hints)}", "problems": problems[:10]}


def save(name, result):
    path = OUT / "results.json"
    data = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    data[name] = result
    path.write_text(json.dumps(data, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")


if __name__ == "__main__":
    logging.disable(logging.CRITICAL)
    if sys.argv[1] in ("tune", "holdout"):
        result = asyncio.run(coverage(sys.argv[1], *map(int, sys.argv[3:6])))
        result["code_sha256"] = hashlib.sha256((REPO / "scripts/mcp1/value_hints.py").read_bytes()).hexdigest()
        print("RESULT", json.dumps(result["summary"], indent=1))
        if sys.argv[1] == "tune":  # examples only from the tuning part; the holdout is never printed
            for r in result["details"]:
                for v in r["values"]:
                    if not v["shown"]:
                        print("MISSED", r["domain"], r["style"], r["complete"], v["column"], "=", v["value"], v["in_question_ignoring_case"])
        save(sys.argv[1], result)
    if sys.argv[1] == "special":
        save("special", asyncio.run(special()))
    if sys.argv[1] == "leak":
        save("leak", asyncio.run(leak(sys.argv[3])))
    if sys.argv[1] == "replay":
        save("replay", replay(sys.argv[3], sys.argv[4]))
    if sys.argv[1] in ("leak", "replay"):
        print(json.dumps(json.loads((OUT / "results.json").read_text(encoding="utf-8"))[sys.argv[1]], indent=1, ensure_ascii=False))
