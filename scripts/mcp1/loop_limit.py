"""Loop limit for Subtask 1. Independent of full_result_check.py, text_tool_call_check.py and value_hints.py.

Problem: the model sometimes repeats a tool call that cannot give anything new, until the time is over.

A call is useless only in these three cases:
  same call   same tool and arguments as an earlier call, and the same tables of its arguments existed then
  same filter the table was already made with this filter, directly or through earlier tables, and its column is unchanged
  same sort   the table is still in the order of this sort
VAKRA's tables never change after they are made (every tool returns a new table), so "state" means: which tables exist, and
which filters and which sort a table already went through. Any other repeat is run as usual.

What happens:
  1. A useless call is not run. The model gets the earlier result or error, word for word, and a short note.
  2. This happens in at most MAX_NOTES replies of a question. In the next reply with a useless call the tools are closed, and
     the model gives its final answer from the results it has.
  3. Backstop: the last of MAX_REPLIES replies has no tools.
Exception: a useless call is run if a later call of the same reply uses a table that does not exist yet. The model then
counts on this call to make that table, and leaving it out would turn a good call into an error.
Both numbers are EXPERIMENTAL settings, not proven best values.

Calls that were not run are written to loop_limit.jsonl and left out of the saved prediction. Otherwise the official evaluator
would run them, and VAKRA's table numbers (filtered_x_1, filtered_x_2, ...) would no longer match the saved arguments.
No argument is corrected, no reference answer is used, and VAKRA's files are not changed: the limit is added in memory.

Usage (from the VAKRA folder, in its environment; normally through run_loop_limit.sh):
  python loop_limit.py run <log folder> [benchmark_runner.py options]
  python loop_limit.py prepare|verify|report <run folder> <data folder>
"""
import asyncio
import json
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
MAX_NOTES = 2     # experimental: replies that only get a note
MAX_REPLIES = 15  # experimental: replies of the model per question, with the final answer
LABELS = ("data_label", "data_label_1", "data_label_2")
CLOSED = ("\n\nNo more tool calls are possible for this question. Give your final answer now, based on the results above.")


def is_filter(name):
    return name == "filter_data" or name.startswith("select_data_")


def is_sort(name):
    return name == "sort_data" or name.startswith("sort_data_")


def signature(name, args):
    """The call without its table."""
    return json.dumps([name, {k: v for k, v in args.items() if k not in LABELS}], sort_keys=True, ensure_ascii=False)


class Tables:
    """What is known about the tables of one question, from the replies of the tools only."""

    def __init__(self):
        self.known = {}  # label -> {"text": reply that made it, "columns", "filters": {signature: column}, "sort": (signature, column)}
        self.seen = {}   # call -> (which of its tables existed, reply)

    @staticmethod
    def call(name, args):
        return json.dumps([name, args], sort_keys=True, ensure_ascii=False)

    def state(self, args):
        return [args.get(k) in self.known if isinstance(args.get(k), str) else None for k in LABELS]

    def useless(self, name, args):
        """(kind, earlier result with a note, advice) if the call cannot give anything new, otherwise None."""
        before = self.seen.get(self.call(name, args))
        if before and before[0] == self.state(args):
            return ("same call", before[1] + "\n\nNote: you already made exactly this call. It was not run again; this is its earlier result.",
                    " Use it, change the arguments, or give the final answer.")
        table = self.known.get(args.get("data_label")) if isinstance(args.get("data_label"), str) else None
        if table and args.get("key_name") in table["columns"]:
            what = signature(name, args)
            if is_filter(name) and what in table["filters"]:
                return ("same filter", table["text"] + f"\n\nNote: {args['data_label']} was already made with exactly this filter, so filtering it again "
                        "changes nothing. The call was not run.", f" Go on with {args['data_label']}, or give the final answer.")
            if is_sort(name) and table["sort"] and table["sort"][0] == what:
                return ("same sort", table["text"] + f"\n\nNote: {args['data_label']} is already sorted exactly like this. The call was not run.",
                        f" Go on with {args['data_label']}, or give the final answer.")
        return None

    def add(self, name, args, text):
        """Remember a call that was run."""
        if name == "get_data":  # may load another set of tables: nothing from before is certain
            self.known, self.seen = {}, {}
            return
        self.seen[self.call(name, args)] = (self.state(args), text)
        try:
            result = json.loads(text)
        except (TypeError, ValueError):
            return
        if not isinstance(result, dict) or not isinstance(result.get("handle"), str):
            return
        nothing = {"filters": {}, "sort": None}
        parents = [self.known.get(args[k], nothing) if isinstance(args.get(k), str) else nothing for k in LABELS if k in args] or [nothing]
        filters, sort, column = dict(parents[0]["filters"]), parents[0]["sort"], args.get("key_name")
        if is_filter(name):
            filters[signature(name, args)] = column
        elif is_sort(name):
            sort = None if args.get("ranking_array") else (signature(name, args), column)
        elif name.startswith("transform_data"):
            filters = {f: c for f, c in filters.items() if c != column}
            sort = None if sort and sort[1] == column else sort
        elif name == "concatenate_data":
            filters, sort = {f: c for f, c in filters.items() if f in parents[-1]["filters"]}, None
        elif name != "retrieve_data" and not name.startswith("get_"):  # unknown effect
            filters, sort = {}, None
        self.known[result["handle"]] = {"text": text, "columns": {k["name"] for k in result.get("key_details", [])}, "filters": filters, "sort": sort}


class Limit:
    """The loop limit of one question. It sees every tool call, one at a time, in the order of the model."""

    def __init__(self, write=lambda *_, **__: None, query=None, first=()):
        self.tables, self.write, self.query, self.first = Tables(), write, query, first  # first: name of the table that the question starts with
        self.lock, self.closed, self.skipped, self.noted = asyncio.Lock(), None, set(), []

    async def __call__(self, name, args, call_id, reply, later, execute):
        """reply: number of the model reply; later: arguments of the calls after this one in the same reply; execute() runs the tool."""
        async with self.lock:
            found = self.tables.useless(name, args)
            if found and any(isinstance(a.get(k), str) and a[k] not in self.tables.known and a[k] not in self.first for a in later for k in LABELS):
                # A later call of this reply uses a table that does not exist yet. The model counts on this call to make it.
                self.write("loop_limit.jsonl", event="useless but run", query=self.query, reply=reply, kind=found[0], tool=name, args=args)
                found = None
            if found:
                kind, text, advice = found
                self.skipped.add(call_id)
                if reply not in self.noted:
                    self.noted.append(reply)
                    if len(self.noted) > MAX_NOTES:
                        self.close("useless calls", reply)
                self.write("loop_limit.jsonl", event="not run", query=self.query, reply=reply, kind=kind, tool=name, args=args)
                text += "" if self.closed else advice
            else:
                text = await execute()  # an exception goes on as in the baseline, and the call is not remembered
                self.tables.add(name, args, text)
            if not later and reply >= MAX_REPLIES - 1:
                self.close("reply limit", reply)
            return (text + CLOSED if self.closed and not later else text), bool(found)

    def close(self, reason, reply):
        if not self.closed:
            self.closed = reason
            self.write("loop_limit.jsonl", event="tools closed", query=self.query, reply=reply, reason=reason)


def without_skipped(messages, skipped):
    """The messages as they are saved: calls that were not run are left out."""
    out = []
    for m in messages:
        if m.type == "tool" and m.tool_call_id in skipped:
            continue
        if m.type == "ai" and any(c["id"] in skipped for c in m.tool_calls):
            m = m.model_copy(update={"tool_calls": [c for c in m.tool_calls if c["id"] not in skipped]})
        out.append(m)
    return out


class Limited:
    """Stands in for VAKRA's LangGraph agent. Each question gets its own limit; the graph and the requests are the same."""

    def __init__(self, llm, tools, write, first=lambda: None):
        self.llm, self.tools, self.write, self.first = llm, tools, write, first

    async def ainvoke(self, inputs, config=None):
        from langchain_core.messages import ToolMessage
        from langchain_core.runnables import RunnableLambda
        from langgraph.prebuilt import ToolNode, create_react_agent

        query = next((m.content for m in reversed(inputs["messages"]) if m.type == "human"), None)
        limit = Limit(self.write, query, (self.first(),))
        with_tools = self.llm.bind_tools(self.tools)
        without_tools = self.llm | RunnableLambda(lambda m: m.model_copy(update={"tool_calls": []}) if m.tool_calls else m)

        async def one_call(request, execute):
            replies = [m for m in request.state["messages"] if m.type == "ai"]
            call, message = request.tool_call, None

            async def run_tool():
                nonlocal message
                message = await execute(request)
                return message.content

            same_reply = replies[-1].tool_calls
            later = [c["args"] for c in same_reply[next(i for i, c in enumerate(same_reply) if c["id"] == call["id"]) + 1:]]
            text, skipped = await limit(call["name"], call["args"], call["id"], len(replies), later, run_tool)
            if skipped:
                return ToolMessage(content=text, name=call["name"], tool_call_id=call["id"])
            return message if text == message.content else message.model_copy(update={"content": text})

        graph = create_react_agent(lambda state, runtime: without_tools if limit.closed else with_tools, ToolNode(self.tools, awrap_tool_call=one_call))
        result = await graph.ainvoke(inputs, config=config)
        self.write("loop_limit.jsonl", event="finished", query=query, replies=sum(m.type == "ai" for m in result["messages"]),
                   calls_not_run=len(limit.skipped), notes=len(limit.noted), tools_closed=limit.closed)
        return {**result, "messages": without_skipped(result["messages"], limit.skipped)}


def install(write):
    """Add the limit to VAKRA's agent, in memory."""
    from agents.agent_interface import LangGraphReActAgent

    LangGraphReActAgent._build_agent = lambda self, tools: Limited(self._llm, tools, write, lambda: self._initial_data_handle)


def run(logs, options):
    sys.argv = ["runner.py", "none", logs, *options]
    sys.path.insert(0, str(HERE))
    import logging

    import runner  # logs replies and HTTP statuses exactly as in the baseline

    bench = runner.benchmark_runner
    install(runner.write)
    bench.create_llm = runner.create_llm
    client = logging.getLogger("openai._base_client")
    client.setLevel(logging.DEBUG)
    client.addHandler(runner.HttpLog())
    sys.argv = ["benchmark_runner.py", *options]
    bench.main()


NEW_CODE = ("loop_limit.py", "run_loop_limit.sh")


def prepare(folder, data):
    import manage

    folder = Path(folder)
    if (folder / "predictions").exists():
        raise SystemExit(f"{folder} already has results; not changing its config.")
    base = manage.load(HERE.parents[1] / "results/subtask1/mcp1/baseline/config.json")
    for key, value in manage.state(data).items():
        if value != base[key]:
            raise SystemExit(f"{key} differs from the new baseline.")
    config = {**base, "prepared": manage.now(), "run": "loop_limit",
              "change": "useless repeated tool calls are not run, and after a few of them the tools are closed; everything else as in the new "
                        "baseline, without the full-result check, the text-call check and the column values",
              "loop_limit": {"max_notes": MAX_NOTES, "max_replies": MAX_REPLIES, "status": "experimental settings, not proven best values",
                             "corrects_arguments": False, "uses_reference": False},
              "command": "bash scripts/mcp1/run_loop_limit.sh",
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
    """After the run: what the limit did per question, and the costs next to the baseline."""
    import manage

    folder, base = Path(folder), HERE.parents[1] / "results/subtask1/mcp1/baseline"
    manage.summary(folder, data)
    events, questions = manage.rows(folder / "loop_limit.jsonl"), []
    runs = {name: ({q["domain"]: q for q in manage.load(f / "summary.json")["questions"]}, manage.rows(f / "replies.jsonl")) for name, f in (("baseline", base), ("loop limit", folder))}
    for domain in manage.load(folder / "config.json")["ids"]:
        query = manage.load(Path(data, manage.CONTAINER, "input", f"{domain}.json"))[0]["dialogue"]["turns"][0]["query"]
        mine = [e for e in events if e["query"] == query]
        last = max((r["attempt"] for r in runs["loop limit"][1] if r["query"] == query), default=None)  # a repeated question counts once
        mine = [e for e in mine if e["attempt"] == last]
        skipped = [e for e in mine if e["event"] == "not run"]
        row = {"domain": domain, "calls_not_run": len(skipped), "kinds": {k: sum(e["kind"] == k for e in skipped) for k in ("same call", "same filter", "same sort")},
               "replies_with_useless_calls": len({e["reply"] for e in skipped}), "tools_closed": next((e["reason"] for e in mine if e["event"] == "tools closed"), None)}
        for name, (summary, log) in runs.items():
            q = summary[domain]
            replies = [r for r in log if r["query"] == query]
            attempt = max((r["attempt"] for r in replies), default=None)
            row[name] = {**{k: q.get(k) for k in ("status", "timeout", "seconds", "replies", "reply_tokens", "tool_calls", "answer_is_a_tool_call_as_text")},
                         "prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in replies if r["attempt"] == attempt)}
        questions.append(row)
    total = {"questions with a useless call": sum(q["calls_not_run"] > 0 for q in questions), "calls not run": sum(q["calls_not_run"] for q in questions),
             "tools closed": {r: sum(q["tools_closed"] == r for q in questions) for r in ("useless calls", "reply limit")},
             **{name: {k: round(sum(q[name][k] or 0 for q in questions), 1) for k in ("timeout", "seconds", "replies", "reply_tokens", "prompt_tokens", "tool_calls")} for name in runs}}
    (folder / "loop_report.json").write_text(json.dumps({"totals": total, "questions": questions}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(total, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3:])
    else:
        sys.path.insert(0, str(HERE))
        {"prepare": prepare, "verify": verify, "report": report}[sys.argv[1]](sys.argv[2], sys.argv[3])
