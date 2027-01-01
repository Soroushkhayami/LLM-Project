"""Tests of the full-result check without a model. Reference answers are used here only to judge the tests.

Usage (from the VAKRA folder, in its environment): python tests.py <rule|synthetic|real|judge_view> <repo> <data folder> [file]
Questions come from the training split, without the ids of mini_dev and final (only the ids of final are read).
"""
import asyncio
import collections
import hashlib
import json
import logging
import math
import os
import random
import subprocess
import sys
from pathlib import Path

REPO, DATA = Path(sys.argv[2]), Path(sys.argv[3])
sys.path[:0] = [os.getcwd(), str(REPO / "scripts/mcp1")]
import full_result_check as check

TRAIN = Path("data/train/capability_1_bi_apis")
OUT = Path(__file__).resolve().parent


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


def training():
    avoid, count = ids_to_avoid(), 0
    for path in sorted((TRAIN / "output").glob("*.json")):
        for r in json.loads(path.read_text()):
            if any(r["uuid"] == a or r["uuid"] in a for a in avoid):
                count += 1
                continue
            yield path.stem, r["uuid"], r["output"][0]
    print("left out (mini_dev and final):", count)


def rule():
    parts = {"tune": collections.Counter(), "holdout": collections.Counter()}
    wrong = {"tune": [], "holdout": []}
    for domain, uuid, o in training():
        a = o["answer"]
        label = "single" if not isinstance(a, list) else "long list" if len(a) > 3 else "short list"
        part = "tune" if int(hashlib.sha256(uuid.encode()).hexdigest(), 16) % 2 else "holdout"
        said = check.wants_list(o["query"])
        parts[part][label, said] += 1
        if label != "short list" and said != (label == "long list"):
            wrong[part].append((label, o["query"]))
    result = {}
    for part, c in parts.items():
        yes, no, fp, tn = c["long list", True], c["long list", False], c["single", True], c["single", False]
        result[part] = {"long lists found": f"{yes}/{yes + no}", "single values left alone": f"{tn}/{fp + tn}",
                        "short lists marked as list": f"{c['short list', True]}/{c['short list', True] + c['short list', False]}"}
        print(part, result[part])
    if len(sys.argv) > 4:
        for x in random.Random(1).sample(wrong["tune"], min(60, len(wrong["tune"]))):  # never print the holdout
            print("  ", *x)
    return result


def plain(v):
    """VAKRA turns 1 into 1.0 in columns with empty values; that is the same value."""
    return "empty" if check.is_empty(v) else json.dumps(float(v) if isinstance(v, (int, float)) and not isinstance(v, bool) else v)


def same(got, truth):
    back = collections.Counter({"empty": got["empty"]}) + collections.Counter(
        {plain(v): got["repeated"].get(str(v), 1) for v in got["values"]})
    return back == collections.Counter(map(plain, truth))


def synthetic():
    """Random columns through VAKRA's own sort and filter functions, against the known full column."""
    from environment.m3.python_tools.tools import slot_filling_tools as tools

    rng, stats, bad = random.Random(0), collections.Counter(), []
    kinds = {
        "integers": lambda: rng.randint(-20, 20), "many repeats": lambda: rng.choice([1, 2, 3]),
        "decimals": lambda: rng.choice([0.1 + 0.2, 1e-9, 1e20, -3.5, rng.random()]),
        "text": lambda: rng.choice(["a", "B", "b", "10", "9", "", " x", "é", "O'Neil", "東京", "null", "z" * 50]),
        "integers with empty": lambda: rng.choice([None, None, 1, 2, 3, 4]), "decimals with empty": lambda: rng.choice([None, 1.5, rng.random()]),
        "text with empty": lambda: rng.choice([None, "a", "b", "c", "d"]), "only empty": lambda: None,
        "yes/no": lambda: rng.random() < .5, "text and numbers mixed": lambda: rng.choice([1, "a", 2.5]),
    }
    for kind, value in kinds.items():
        for _ in range(300):
            column = [value() for _ in range(rng.choice([1, 2, 3, 4, 5, 7, 12, 40]))]
            store = {"t0": {"id": list(range(len(column))), "c": column}}

            async def call(name, args):
                args = dict(args)
                try:
                    if name == "aggregate_data":
                        return str(tools.aggregate_data(store[args.pop("data_label")], **args))
                    data = getattr(tools, name)(store[args.pop("data_label")], **args)
                except Exception as e:
                    return f"Input validation error: {e}"
                handle = f"t{len(store)}"
                store[handle] = data
                keys = [k for k in data if k in ("id", "c")]
                return json.dumps({"handle": handle, "num_records": len(data["c"]),
                                   "key_details": [{"name": k, "dtype": "", "first_3_values": data[k][:3]} for k in keys]})
            try:
                got = asyncio.run(check.read_column(call, "SLOT", "t0", "c"))
                outcome = "exact" if got["complete"] and same(got, column) else "WRONG"
            except ValueError as e:
                outcome = "refused"
            stats[kind, outcome] += 1
            if outcome == "WRONG":
                bad.append((kind, column, got))
    result = {k: {o: stats[k, o] for o in ("exact", "refused", "WRONG") if stats[k, o]} for k in kinds}
    print(json.dumps(result, indent=1), bad[:3])
    return result


async def real():
    """Real tables through the container. SLOT: the reference's own filters, then its last column read in steps, against
    the reference answer. SEL: columns read in steps, against the server's get_ tool."""
    import benchmark_runner as bench

    logging.disable(logging.CRITICAL)
    cfg, rng, rows = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1], random.Random(0), []
    by_domain = collections.defaultdict(lambda: {"SLOT": [], "SEL": []})
    for domain, uuid, o in training():
        calls = o["sequence"]["tool_call"][1:]
        names = {c["name"] for c in calls}
        if names <= {"filter_data", "sort_data", "retrieve_data"} and [c["name"] for c in calls].count("retrieve_data") == 1 \
                and calls[-1]["name"] == "retrieve_data" and isinstance(calls[-1]["arguments"]["key_name"], str) \
                and calls[-1]["arguments"].get("limit", -1) == -1 and isinstance(o["answer"], list) and 3 < len(o["answer"]):
            by_domain[domain]["SLOT"].append((uuid, o, calls))
        elif any(n.startswith("get_") for n in names):
            by_domain[domain]["SEL"].append((uuid, o, calls))
    lost = []
    for domain, found in by_domain.items():
        try:
            async with bench.create_client_and_connect(cfg, domain) as session:
                async def call(name, args):
                    return (await session.call_tool(name, args)).content[0].text
                for style in ("SLOT", "SEL"):
                    for uuid, o, calls in rng.sample(found[style], min(4 if style == "SLOT" else 2, len(found[style]))):
                        peek = json.loads(await call("get_data", {"tool_universe_id": uuid}))
                        label, tests = peek["handle"], []
                        if style == "SLOT":
                            try:
                                for c in calls[:-1]:
                                    label = json.loads(await call(c["name"], {k: v for k, v in c["arguments"].items() if k != "data"} | {"data_label": label}))["handle"]
                            except ValueError:
                                continue
                            last = calls[-1]["arguments"]
                            tests.append((last["key_name"], o["answer"], last.get("distinct", False)))
                        else:
                            tools = {t.name for t in (await session.list_tools()).tools}
                            for k in rng.sample(peek["key_details"], min(4, len(peek["key_details"]))):
                                if f"get_{k['name']}s" in tools and peek["num_records"] < 200000:
                                    tests.append((k["name"], json.loads(await call(f"get_{k['name']}s", {"data_label": label})), False))
                        for column, truth, distinct in tests:
                            steps = []

                            async def counted(name, args):
                                steps.append(name)
                                return await call(name, args)
                            try:
                                got = await check.read_column(counted, style, label, column)
                                if not got["complete"]:
                                    outcome = "too large"
                                elif distinct:
                                    outcome = "exact" if {plain(v) for v in got["values"]} == {plain(v) for v in truth if not check.is_empty(v)} else "WRONG"
                                else:
                                    outcome = "exact" if same(got, truth) else "WRONG"
                            except ValueError as e:
                                got, outcome = {"error": str(e)[:200]}, "refused"
                            rows.append({"domain": domain, "uuid": uuid, "style": style, "column": column, "values": len(truth), "distinct": distinct,
                                         "calls": len(steps), "outcome": outcome, "repeats": bool(got.get("repeated")), "empty": got.get("empty", 0),
                                         **({"error": got["error"]} if "error" in got and outcome != "too large" else {})})
            print("DONE", domain, collections.Counter(r["outcome"] for r in rows if r["domain"] == domain), flush=True)
        except Exception as e:  # the server process ended, for example out of memory
            lost.append(domain)
            print("DONE", domain, "server lost:", str(e)[:120], flush=True)
    result = {}
    for style in ("SLOT", "SEL"):
        mine = [r for r in rows if r["style"] == style]
        good = [r for r in mine if r["outcome"] == "exact"]
        result[style] = {"tables": len(mine), **collections.Counter(r["outcome"] for r in mine), "exact with repeated values": sum(r["repeats"] for r in good),
                         "exact with empty values": sum(r["empty"] > 0 for r in good), "exact and at most 19 calls": sum(r["calls"] <= 19 for r in good)}
    print("RESULT", json.dumps(result, indent=1))
    print("RESULT not exact", [r for r in rows if r["outcome"] in ("WRONG", "refused")][:12])
    return {**result, "server lost": lost, "details": rows}


async def judge_view():
    """What the official evaluator sees when it replays a prediction (its own functions, no judge)."""
    import benchmark_runner as bench
    sys.path.insert(0, "evaluator")
    from constant import N_TOOL_CALLS_PER_TURN
    from evaluator import _prepend_get_data_to_batch
    from mcp_tools import execute_tools_batch, extract_toolcalls_for_mcp

    logging.disable(logging.CRITICAL)
    cfg, result = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1], {}
    for title, file in (("before the check", REPO / "results/subtask1/mcp1/baseline/predictions/music_tracker.json"), ("after the check", Path(sys.argv[4]))):
        prediction = json.loads(file.read_text(encoding="utf-8"))[0]
        reference = json.loads((DATA / "capability_1_bi_apis/output/music_tracker.json").read_text())[0]["output"][0]["answer"]
        tools = _prepend_get_data_to_batch([extract_toolcalls_for_mcp(prediction, limit_last_n=N_TOOL_CALLS_PER_TURN)], [prediction["uuid"]])
        async with bench.create_client_and_connect(cfg, "music_tracker") as session:
            schemas = {t.name: t.inputSchema for t in (await session.list_tools()).tools}
            replies = (await execute_tools_batch(session, tools, schemas))[0][0]
        seen = {v for r in replies[2:] or replies[1:] for k in json.loads(r)["key_details"] if k["name"] == "groupName" for v in k["first_3_values"]}
        result[title] = {"calls saved": len(prediction["output"][0]["sequence"]["tool_call"]), "calls replayed": len(tools[0][0]) - 1,
                         "errors": sum("rror" in r[:40] for r in replies), "reference values visible to the judge": f"{len(seen & set(reference))}/{len(reference)}"}
    print("RESULT", json.dumps(result, indent=1))
    return result


async def fallback():
    """If the second round fails or is too slow, the first answer must come back unchanged."""
    from langchain_core.messages import AIMessage, HumanMessage, ToolMessage

    first = [HumanMessage("List all names."), AIMessage("", tool_calls=[{"id": "1", "name": "filter_data", "args": {}}]),
             ToolMessage(json.dumps({"handle": "t", "num_records": 9, "key_details": []}), tool_call_id="1"), AIMessage("a, b, c")]

    class Agent:
        def __init__(self, action):
            self.action = action

        async def ainvoke(self, *_, **__):
            return await self.action()

    async def good():
        return {"messages": first}

    async def fails():
        raise RuntimeError("Error code: 524")

    async def slow():
        await asyncio.sleep(30)

    owner = type("Owner", (), {"_initial_data_peek": None})()
    tool = type("Tool", (), {"name": "filter_data"})()
    result = {}
    for title, action in (("error", fails), ("time limit", slow)):
        events = []
        agent = check.Checked(Agent(good), owner, [tool], lambda name, **row: events.append(row["event"]), 6)
        agent.second_agent = lambda real, reads, action=action: Agent(action)
        out = await agent.ainvoke({"messages": first[:1]})
        result[title] = {"first answer kept": out["messages"] is first, "events": events}
    print("RESULT", json.dumps(result))
    return result


if __name__ == "__main__":
    name = sys.argv[1]
    result = asyncio.run(globals()[name]()) if asyncio.iscoroutinefunction(globals()[name]) else globals()[name]()
    path = OUT / "results.json"
    everything = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    everything[name] = result
    path.write_text(json.dumps(everything, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
