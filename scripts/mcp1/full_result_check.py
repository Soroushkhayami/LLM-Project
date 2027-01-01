"""Full-result check for Subtask 1: before a list question is answered, the model must get the whole list.

Problem: VAKRA returns every table, also from retrieve_data, as a preview of its first 3 rows, and the model
treats the preview as the full result.

What happens when the model gives its final answer (at most once per question):
  1. The check fires only if the last table has more than 3 rows, the question asks for a list (not for a count or
     another single value), and it is a SLOT question.
  2. The model is told how many rows it has not seen and gets one extra tool, get_full_column. The model chooses the
     table and the column; nothing here reads the reference answers.
  3. The tool sorts the column and reads it 3 rows at a time with VAKRA's own tools. filter "greater_than" drops
     repeated and empty values, so both are counted from the row counts, and the total must equal the table's rows.
  4. The real VAKRA calls are saved in the prediction, so the unchanged official evaluator can replay them.
If the second round fails or runs out of time, the first answer is kept.

Why SLOT only: this is a choice for a clean experiment, not a technical limit. Reading a column in steps also works
with the SEL tools (offline_tests: 70 SEL columns exact, none wrong). But SEL has its own tools for full columns
(get_...), which the runner does not show to the model. That is a separate open problem, and a second route to full
columns in SEL would mix the two effects. In SLOT no VAKRA tool returns a full column. SEL cases are logged only.

VAKRA's files are not changed: the check is added in memory.

Usage (from the VAKRA folder, in its environment; normally through run_full_result_check.sh):
  python full_result_check.py run <log folder> [benchmark_runner.py options]
  python full_result_check.py prepare|verify|report <run folder> <data folder>
"""
import asyncio
import json
import math
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
PREVIEW = 3        # rows VAKRA shows of a table
MAX_VALUES = 300   # more different values than this are not worth reading to the model
STYLES = {  # sort, greater than, equal to, extra arguments of the sort and of the filters
    "SLOT": ("sort_data", "filter_data", "filter_data", {"ascending": True}, {"condition": "greater_than"}, {"condition": "equal_to"}),
    "SEL": ("sort_data_ascending", "select_data_greater_than", "select_data_equal_to", {}, {}, {}),
}
ENABLED = {"SLOT"}

SINGLE = re.compile(r"\b(how (many|much|old|long|tall|big|large|far|often)|(total|average|mean|exact) (number|amount|count)"
                    r"|what (is|was) the (total|average|mean|number|percent\w*|proportion|ratio|difference|sum)"
                    r"|(calculate|count|compute|find out the number)\b|what percent\w*|in percentage)", re.I)
LIST = re.compile(r"\b(list|all (the|of|\w+s)\b|names of|ids of|what are|what were|who are|who were|enumerate"
                  r"|(which|what) (\w+ ){0,3}?\w+s (are|were|have|had|do|did|has|in|with|that)\b)", re.I)


def wants_list(question):
    """Does the question ask for several values? Uses only the text of the question."""
    return bool(LIST.search(question)) and not SINGLE.search(question)


def parse(text):
    try:
        return json.loads(text)
    except (TypeError, ValueError):
        return None


def as_table(text):
    data = parse(text)
    return data if isinstance(data, dict) and "handle" in data and "num_records" in data else None


def last_table(messages, initial=None):
    """The table the answer rests on: the last tool result, looking past errors. None after a single value or list."""
    for m in reversed(messages):
        if m.type != "tool":
            continue
        data, text = parse(m.content), str(m.content)
        if as_table(text):
            return data
        if isinstance(data, dict) and "error" in data or re.match(r"(Input validation )?Error", text, re.I):
            continue
        return None
    return initial if isinstance(initial, dict) and "handle" in initial else None


def is_empty(value):
    return value is None or isinstance(value, float) and math.isnan(value)


async def read_column(call, style, label, column):
    """Read a whole column 3 rows at a time. `call(name, args)` runs a VAKRA tool and returns its text."""
    sort, greater, equal, sort_args, greater_args, equal_args = STYLES[style]

    async def table(name, **args):
        text = await call(name, args)
        found = as_table(text)
        if found is None:
            raise ValueError(str(text)[:300])
        keys = [k for k in found["key_details"] if k["name"] == column] or found["key_details"][:1]
        if keys[0]["name"] != column:
            raise ValueError(f"no column {column}")
        return found["handle"], found["num_records"], keys[0]["first_3_values"]

    handle, rows, page = await table(sort, data_label=label, key_name=column, **sort_args)
    total = rows
    if rows > MAX_VALUES:
        text = await call("aggregate_data" if style == "SLOT" else "compute_data_count",
                          {"data_label": label, "key_name": column, "aggregation_operation": "count", "distinct": True})
        if not str(text).strip().isdigit() or int(text) > MAX_VALUES:
            return {"column": column, "rows": total, "complete": False,
                    "error": f"The table has {total} rows with {text} different values, too many to read. Check your filters."}
    counts, empty, first = [], 0, True
    while rows:
        seen = [v for v in page if not is_empty(v)]
        if rows <= PREVIEW:  # the page is the whole rest
            empty += len(page) - len(seen)
            for v in seen:
                if counts and counts[-1][0] == v:
                    counts[-1][1] += 1
                else:
                    counts.append([v, 1])
            break
        if not seen:  # empty values are sorted last, so only they are left
            empty += rows
            break
        last = seen[-1]
        value = last if isinstance(last, str) else json.dumps(last)
        nxt, left, page = await table(greater, data_label=handle, key_name=column, value=value, **greater_args)
        if left >= rows:
            raise ValueError("the filter did not move forward")
        for v in seen:
            if counts and counts[-1][0] == v:
                counts[-1][1] += 1
            else:
                counts.append([v, 1])
        hidden = rows - left - len(seen)  # rows the filter dropped without showing them: repeats of `last` or empty
        if hidden and first:  # empty values disappear with the first filter, so only here the two can be mixed
            _, same, _ = await table(equal, data_label=handle, key_name=column, value=value, **equal_args)
            repeats = same - counts[-1][1]
            empty += hidden - repeats
            hidden = repeats
        counts[-1][1] += hidden
        handle, rows, first = nxt, left, False
    found = sum(n for _, n in counts) + empty
    if found != total or len({json.dumps(v) for v, _ in counts}) != len(counts) or min([empty] + [n for _, n in counts]) < 0:
        raise ValueError(f"read {found} of {total} rows")
    return {"column": column, "rows": total, "complete": True, "different_values": len(counts), "empty": empty,
            "values": [v for v, _ in counts], "repeated": {str(v): n for v, n in counts if n > 1}}


NOTE = ('Your answer is not final yet. The question asks for a list, and the last result "{handle}" has {rows} rows, but you '
        "have seen only the first 3. Call get_full_column with the data_label and the key_name of the column the question "
        "asks for. Then give the complete final answer with all values.")


class Checked:
    """Stands in for the LangGraph agent: runs it, checks the final answer, and runs it once more if needed."""

    def __init__(self, inner, owner, tools, write, limit):
        self.inner, self.owner, self.tools = inner, owner, {t.name: t for t in tools}
        self.write, self.limit = write, limit
        self.style = "SLOT" if "filter_data" in self.tools else "SEL"

    async def ainvoke(self, inputs, config=None):
        from langchain_core.messages import HumanMessage

        start = time.time()
        result = await self.inner.ainvoke(inputs, config=config)
        messages = result["messages"]
        query = next(m.content for m in messages if m.type == "human")
        table = last_table(messages, self.owner._initial_data_peek)
        rows = table["num_records"] if table else None
        reason = ("no table" if not table else "3 rows or fewer" if rows <= PREVIEW else "not a list question"
                  if not wants_list(query) else "SEL is logged only" if self.style not in ENABLED else None)
        before = dict(query=query, style=self.style, rows=rows, handle=table and table["handle"], fired=reason is None,
                      reason=reason, answer_before=final_answer(messages), calls_before=calls_of(messages))
        self.write("checks.jsonl", event="check", **before)
        if reason:
            return result
        real, reads = {}, []
        try:
            again = self.second_agent(real, reads)
            note = HumanMessage(content=NOTE.format(handle=table["handle"], rows=rows))
            left = max(self.limit - (time.time() - start) - 5, 1)  # keep 5 s to return the first answer
            second = await asyncio.wait_for(again.ainvoke({"messages": [*messages, note]}, config=config), left)
        except Exception as e:  # never lose the first answer because of the check
            self.write("checks.jsonl", event="kept first answer", query=query, error=f"{type(e).__name__}: {e}"[:300], reads=reads)
            return result
        after = second["messages"]
        self.write("checks.jsonl", event="done", query=query, answer_after=final_answer(after), reads=reads,
                   model_calls=[c for c in calls_of(after) if c["name"] != "get_full_column"],
                   vakra_calls=sum(map(len, real.values())), extra_seconds=round(time.time() - start, 1))
        return {**second, "messages": expand(after, real)}

    def second_agent(self, real, reads):
        from langchain_core.tools import InjectedToolCallId, StructuredTool
        from langgraph.prebuilt import create_react_agent
        from typing import Annotated

        async def get_full_column(data_label: str, key_name: str, tool_call_id: Annotated[str, InjectedToolCallId]) -> str:
            """Return ALL values of one column of a table, not only the first 3. Values are sorted.

            Args:
                data_label: handle of the table
                key_name: name of the column
            """
            done = real.setdefault(tool_call_id, [])

            async def call(name, args):
                text = await self.tools[name].ainvoke(args)
                text = text if isinstance(text, str) else json.dumps(text)
                parts = parse(text)
                if isinstance(parts, list) and parts and isinstance(parts[0], dict) and "text" in parts[0]:
                    text = parts[0]["text"]  # MCP text content, as in benchmark_runner.py
                done.append((name, args, text))
                return text

            try:
                answer = await read_column(call, self.style, data_label, key_name)
            except Exception as e:
                answer = {"column": key_name, "complete": False, "error": str(e)[:400]}
            reads.append({"data_label": data_label, "vakra_calls": len(done), **answer})
            return json.dumps(answer, ensure_ascii=False)

        extra = StructuredTool.from_function(coroutine=get_full_column, name="get_full_column")
        return create_react_agent(self.owner._llm, [*self.tools.values(), extra])


def final_answer(messages):
    return next((m.content for m in reversed(messages) if m.type == "ai" and m.content), "")


def calls_of(messages):
    """Calls that got a result, in order, as benchmark_runner.py saves them."""
    args = {c["id"]: c for m in messages if m.type == "ai" for c in m.tool_calls}
    return [{"name": args[m.tool_call_id]["name"], "arguments": args[m.tool_call_id]["args"]}
            for m in messages if m.type == "tool" and m.tool_call_id in args]


def expand(messages, real):
    """Replace each get_full_column call by the VAKRA calls behind it; the evaluator knows only VAKRA's tools."""
    from langchain_core.messages import ToolMessage

    out = []
    for m in messages:
        if m.type == "ai" and any(c["id"] in real for c in m.tool_calls):
            calls = []
            for c in m.tool_calls:
                calls += [{"id": f"{c['id']}-{i}", "name": n, "args": a, "type": "tool_call"}
                          for i, (n, a, _) in enumerate(real[c["id"]])] if c["id"] in real else [c]
            out.append(m.model_copy(update={"tool_calls": calls}))
        elif m.type == "tool" and m.tool_call_id in real:
            out += [ToolMessage(content=t, name=n, tool_call_id=f"{m.tool_call_id}-{i}")
                    for i, (n, _, t) in enumerate(real[m.tool_call_id])]
        else:
            out.append(m)
    return out


def run(logs, options):
    sys.argv = ["runner.py", "none", logs, *options]
    sys.path.insert(0, str(HERE))
    import logging

    import runner  # logs replies and HTTP statuses exactly as in the baseline

    bench = runner.benchmark_runner
    agent = bench.LangGraphReActAgent
    build = agent._build_agent
    agent._build_agent = lambda self, tools: Checked(build(self, tools), self, tools, runner.write, bench.AGENT_TIMEOUT_SECONDS)
    bench.create_llm = runner.create_llm
    client = logging.getLogger("openai._base_client")
    client.setLevel(logging.DEBUG)
    client.addHandler(runner.HttpLog())
    sys.argv = ["benchmark_runner.py", *options]
    bench.main()


NEW_CODE = ("full_result_check.py", "run_full_result_check.sh")


def prepare(folder, data):
    import manage

    folder = Path(folder)
    if (folder / "predictions").exists():
        raise SystemExit(f"{folder} already has results; not changing its config.")
    base = manage.load(HERE.parents[1] / "results/subtask1/mcp1/baseline/config.json")
    for key, value in manage.state(data).items():
        if value != base[key]:
            raise SystemExit(f"{key} differs from the new baseline.")
    config = {**base, "prepared": manage.now(), "run": "full_result_check",
              "change": "full-result check before the final answer of SLOT list questions; everything else as in the new baseline",
              "check": {"preview_rows": PREVIEW, "max_values": MAX_VALUES, "enabled_for": sorted(ENABLED), "times_per_question": 1},
              "command": "bash scripts/mcp1/run_full_result_check.sh",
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


def share(answer, reference):
    """Share of the different reference values that appear in the answer. Our own measure, not VAKRA's."""
    values = {str(v).lower() for v in reference}
    text = str(answer).lower()
    return round(sum(bool(re.search(rf"(?<!\w){re.escape(v)}(?!\w)", text)) for v in values) / len(values), 3)


def report(folder, data):
    """After the run: the answers before the check as a second set of predictions, and what the check changed."""
    import manage

    folder, config = Path(folder), manage.load(Path(folder, "config.json"))
    manage.summary(folder, data)
    events = {}
    for row in manage.rows(folder / "checks.jsonl"):
        if row["event"] == "check":  # a repeated question counts once, with its last attempt
            events[row["query"]] = {}
        events[row["query"]][row["event"]] = row
    for sub in ("before/predictions", "model_calls"):
        (folder / sub).mkdir(parents=True, exist_ok=True)
    questions = []
    for domain in config["ids"]:
        record = manage.load(folder / "predictions" / f"{domain}.json")
        out = manage.load(Path(data, manage.CONTAINER, "output", f"{domain}.json"))[0]["output"][0]
        event = events.get(out["query"], {})
        check, done = event.get("check"), event.get("done")
        for sub in ("before/predictions", "model_calls"):  # model_calls: without the calls made by get_full_column
            copy = json.loads(json.dumps(record))
            if check and check["fired"] and copy[0]["output"]:
                turn = copy[0]["output"][-1]
                if sub == "model_calls":
                    turn["sequence"]["tool_call"] = done["model_calls"] if done else check["calls_before"]
                else:
                    turn.update(answer=check["answer_before"], sequence={"tool_call": check["calls_before"]})
                    copy[0].update(status="success", error="")
            (folder / sub / f"{domain}.json").write_text(json.dumps(copy, indent=2) + "\n", encoding="utf-8")
        row = {"domain": domain, "fired": bool(check and check["fired"]), "reason": check["reason"] if check else "no final answer",
               "rows": check and check["rows"]}
        if row["fired"]:
            row.update(outcome="second answer" if done else "kept first answer", reads=(done or event.get("kept first answer", {})).get("reads"),
                       extra_seconds=done and done["extra_seconds"], vakra_calls=done and done["vakra_calls"])
        if isinstance(out["answer"], list):
            row.update(reference_values=len(out["answer"]), share_before=share(check["answer_before"] if check else "", out["answer"]),
                       share_after=share(record[0]["output"][-1]["answer"] if record[0]["output"] else "", out["answer"]))
        questions.append(row)
    summary = manage.load(folder / "summary.json")
    own = sum(c["name"] == "get_full_column" and set(c["args"]) == {"data_label", "key_name"}
              for r in manage.rows(folder / "replies.jsonl") for c in r.get("tool_calls") or [])
    note = f"summary.json counts the {own} correct get_full_column calls as unknown arguments, because it lists only VAKRA's tools." if own else None
    (folder / "check_report.json").write_text(json.dumps(
        {"fired": sum(q["fired"] for q in questions), "calls_with_unknown_arguments": summary["summary"]["calls_with_unknown_arguments"] - own,
         "note": note, "questions": questions}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print("Check fired for:", ", ".join(q["domain"] for q in questions if q["fired"]) or "none")


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3:])
    else:
        sys.path.insert(0, str(HERE))
        {"prepare": prepare, "verify": verify, "report": report}[sys.argv[1]](sys.argv[2], sys.argv[3])
