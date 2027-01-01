"""Real column values for Subtask 1: before the agent starts, show the stored values that are close to the question.

Independent of full_result_check.py and text_tool_call_check.py.

Problem: a filter with a wrong value gives no hint. It returns 0 rows, or a table for another value ("Finance" instead of
"Financial Information"), and the model goes on.

  1. lookup (no model): for each question, a separate VAKRA session compares phrases of the question with the text columns.
     A column with at most 5 different values is shown in full; otherwise at most 5 values that contain the longest phrase.
     The code gets only the question, its id and VAKRA's own tools. It never opens the reference answers.
     A separate session is needed because VAKRA numbers its tables per session (filtered_x_1, filtered_x_2, ...). Extra calls
     in the agent's session would change these numbers, and the official evaluator could no longer replay the calls.
  2. run: the values are added to the end of the system message. Nothing else changes: no call, value or argument name is
     corrected, and the model decides itself whether it uses a value.
The lookup time is taken off the question's 300 s. If the lookup finds nothing or fails, the message is as in the baseline.

VAKRA's files are not changed: the text is added in memory.

Usage (from the VAKRA folder, in its environment; normally through run_value_hints.sh):
  python value_hints.py lookup <folder with input/*.json> <hints.json>
  python value_hints.py run <run folder> [benchmark_runner.py options]
  python value_hints.py prepare|verify|report <run folder> <data folder>
"""
import asyncio
import collections
import difflib
import json
import os
import re
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LOOKUP_SECONDS = 60  # per question; what was found until then is kept
START_SECONDS = 90   # to start the session and load the table; after that there are no values for the question
SHOW = 5             # values per column
COLLECT = 15         # matches read per column before the closest SHOW are chosen
MAX_VALUE = 150      # longer values are not shown
MAX_TEXT = 3000      # characters added to the system message
MAX_WORDS = 8        # longest phrase
NUMBERS = re.compile(r"[\d\s:./,+\-TZ]*")  # dates, times and numbers stored as text
STOP = set("""a an the of in on at to for with and or is are was were be been being by from as that which who whom whose what when
where why how many much list show give state tell provide find name names calculate count identify indicate mention describe
all any each every some please their there these those this it its they them he she his her do does did have has had can could
will would should not no than then more most less least greater fewer higher highest lower lowest larger largest smallest over
under above below between among during after before into out about also only other another same different full complete total
number numbers average mean percentage percent ratio sum amount value values type types called named using used belong belongs
if so but both either while since per one two three first last""".split())


def phrases(question):
    """Phrases of the question by length in words, longest first. Text in quotes comes before everything."""
    quoted = [next(filter(None, m)).strip() for m in re.findall(r"\"([^\"]+)\"|“([^”]+)”|(?<!\w)'([^']+)'(?!\w)", question)]
    words = [re.sub(r"['’]s$", "", w.strip(".,;:?!()[]\"“”'")) for w in question.split()]
    ends = [bool(re.search(r"[,;:?!]$", w)) for w in question.split()]
    found = {}
    if quoted:
        found[MAX_WORDS + 1] = [q for q in dict.fromkeys(quoted) if q]
    for n in range(min(MAX_WORDS, len(words)), 0, -1):
        for i in range(len(words) - n + 1):
            part = words[i:i + n]
            title = i > 0 and n > 1 and part[0] in ("The", "A", "An") and part[1][:1].isupper()  # as in "The Prophet"
            if not part[0] or not part[-1] or part[0].lower() in STOP and not title or part[-1].lower() in STOP or any(ends[i:i + n - 1]):
                continue
            text = " ".join(part)
            if n == 1 and len(text) < 4 and not re.search(r"[A-Z0-9]", text):
                continue
            if n == 1 and len(text) < 2:
                continue
            found.setdefault(n, []).append(text)
    return {n: list(dict.fromkeys(p)) for n, p in found.items()}


def pattern(texts):
    """VAKRA's "contains" ignores upper and lower case and reads its value as a regular expression. A phrase must start at the
    start of a word but may end inside one ("Russia" finds "Russian Federation"), and a plural finds the singular."""
    return "|".join(r"(?<!\w)" + re.escape(t[:-1] if len(t) > 4 and t[-1] == "s" else t) for t in texts)


def others(seen):
    """Matches every value except the ones already seen, so the next 3 values become visible."""
    return r"\A(?!(?-i:" + "|".join(re.escape(v) for v in seen) + r")\Z)"


class OutOfTime(Exception):
    pass


async def lookup(call, question, peek, seconds=LOOKUP_SECONDS):
    """Values close to the question. `call(name, args)` runs one VAKRA tool in a separate session
    and returns its text; `peek` is the reply of get_data."""
    made, columns, failed, start = collections.Counter(), {}, [], time.monotonic()
    slot = "filter_data" in call.tools

    async def tool(name, **args):
        made[name] += 1
        return await call(name, args)

    async def ask(name, **args):
        left = seconds - (time.monotonic() - start)
        if left <= 0:
            raise OutOfTime
        try:
            return await asyncio.wait_for(tool(name, **args), left)
        except asyncio.TimeoutError:
            raise OutOfTime from None

    label = peek["handle"]
    text_columns = [k["name"] for k in peek["key_details"] if k["dtype"] in ("object", "str", "string")]
    found = phrases(question)

    async def table(name, column, **args):
        text = await ask(name, key_name=column, **args)
        try:
            data = json.loads(text)
        except ValueError:
            data = None
        if not isinstance(data, dict) or "handle" not in data:
            raise ValueError(str(text)[:200])
        key = next((k for k in data["key_details"] if k["name"] == column), None) or {"first_3_values": []}
        return data["handle"], data["num_records"], key["first_3_values"]

    async def contains(handle, column, value):
        if slot:
            return await table("filter_data", column, data_label=handle, value=value, condition="contains")
        return await table("select_data_contains", column, data_label=handle, value=value)

    async def read(handle, rows, page, column, limit):
        """Different values of a table, 3 rows at a time. Empty values are left out."""
        values = []
        while rows:
            fresh = [v for v in dict.fromkeys(page) if isinstance(v, str) and v not in values]
            values += fresh
            if not fresh or rows <= 3 or len(values) >= limit:
                break
            handle, rows, page = await contains(handle, column, others(values))
        return values[:limit]

    def keep(column, kind, words, values):
        columns[column] = {"kind": kind, "words": words, "values": values, "at": round(time.monotonic() - start, 1)}

    def closest(values, groups):
        """The longest phrase that occurs in any of the values, and the values with it, closest first."""
        for length, group in groups.items():
            hit = [v for v in values if re.search(pattern(group), v, re.I)]
            if hit:
                near = lambda v: max(difflib.SequenceMatcher(None, v.lower(), p.lower()).ratio() for p in group)
                return length, sorted(hit, key=near, reverse=True)[:SHOW]
        return 0, []

    async def distinct(handle, column):
        text = await ask("compute_data_count", data_label=handle, key_name=column, distinct=True)
        if not str(text).strip().isdigit():
            raise ValueError(str(text)[:200])
        return int(text)

    async def search(column):
        page = next(k["first_3_values"] for k in peek["key_details"] if k["name"] == column)
        handle, rows = label, peek["num_records"]
        if slot:  # a small table with each value once
            handle, rows, page = await table("retrieve_data", column, data_label=label, distinct=True, limit=-1)
        different = rows if slot else await distinct(label, column)
        if different <= SHOW + 1:  # one of them may be the empty value
            values = await read(handle, rows, page, column, SHOW + 1)
            if 0 < len(values) <= SHOW:
                keep(column, "all", closest(values, found)[0], values)
                return
        groups, sample = found, [v for v in page if isinstance(v, str) and v]
        if sample and all(NUMBERS.fullmatch(v) for v in sample):  # only phrases with a digit can occur here
            groups = {n: d for n, g in found.items() if (d := [p for p in g if re.search(r"\d", p)])}
        if not groups:
            return
        # A phrase can only occur where its first word occurs. This short pattern is much faster than all phrases at once.
        first = list(dict.fromkeys(p.split()[0] for g in groups.values() for p in g))
        handle, rows, page = await contains(handle, column, pattern(first))
        if not rows:
            return
        if (rows if slot else await distinct(handle, column)) <= COLLECT:
            words, values = closest(await read(handle, rows, page, column, COLLECT), groups)
            if values:
                keep(column, "close", words, values)
            return
        several = [p for n, g in groups.items() if n > 1 for p in g]
        part = await contains(handle, column, pattern(several)) if several else (handle, 0, [])
        for length, group in groups.items():
            if length > 1 and not part[1]:
                continue
            hit, count, page = await contains(part[0] if length > 1 else handle, column, pattern(group))
            if count:
                keep(column, "close", length, closest(await read(hit, count, page, column, COLLECT), {length: group})[1])
                return

    complete = True
    try:
        for c in text_columns:
            try:
                await search(c)
            except ValueError as e:  # one column failed; go on with the next one
                failed.append({"column": c, "error": str(e)[:200]})
    except OutOfTime:
        complete = False
    return {"style": "SLOT" if slot else "SEL", "rows": peek["num_records"], "text_columns": len(text_columns), "complete": complete,
            "columns": columns, "failed_columns": failed, "calls": sum(made.values()), "calls_by_tool": dict(made),
            "seconds": round(time.monotonic() - start, 1), "text": render(columns)}


HEAD = ("\nREAL COLUMN VALUES:\n- These stored values were found by comparing the question with the data. A filter needs the exact "
        "stored value, including upper and lower case.\n- They are only suggestions: some do not matter for the question.\n")


def render(columns):
    """The text for the system message. Longest matching phrase first; columns that do not fit are left out."""
    text = ""
    for name, c in sorted(columns.items(), key=lambda x: -max(x[1]["words"], 1.5 if x[1]["kind"] == "all" else 0)):
        values = [v for v in c["values"] if v.strip() and len(v) <= MAX_VALUE]
        line = f'- {name} ({"all values" if c["kind"] == "all" and len(values) == len(c["values"]) else "some values"}): {json.dumps(values, ensure_ascii=False)}\n'
        if values and len(HEAD) + len(text) + len(line) <= MAX_TEXT:
            text += line
    return HEAD + text if text else ""


class Caller:
    """Runs VAKRA's tools in one session and counts every call, also one that fails."""

    def __init__(self, session, tools):
        self.session, self.tools, self.made = session, tools, collections.Counter()

    async def __call__(self, name, args):
        self.made[name] += 1
        return (await self.session.call_tool(name, args)).content[0].text


async def lookup_one(cfg, domain, uuid, question, seconds=LOOKUP_SECONDS, start_seconds=START_SECONDS):
    """One question in its own session, which is closed afterwards. Any failure means: no values for this question."""
    import benchmark_runner as bench

    begin, result, ready, loaded = time.monotonic(), None, asyncio.Event(), None
    caller = Caller(None, set())

    async def session_of_its_own():
        nonlocal result, loaded
        async with bench.create_client_and_connect(cfg, domain) as session:
            caller.session = session
            peek = json.loads(await caller("get_data", {"tool_universe_id": uuid}))
            caller.tools = {t.name for t in (await session.list_tools()).tools}  # they depend on the question's tables
            loaded = time.monotonic()
            ready.set()
            result = await lookup(caller, question, peek, seconds)

    def nothing(error):
        used = min(time.monotonic() - loaded, seconds) if loaded else 0
        return {"complete": False, "columns": {}, "seconds": round(used, 1), "text": "", "error": error[:300]}

    work = asyncio.create_task(session_of_its_own())
    waiting = asyncio.create_task(ready.wait())
    await asyncio.wait({work, waiting}, timeout=start_seconds, return_when=asyncio.FIRST_COMPLETED)
    waiting.cancel()
    if ready.is_set():
        await asyncio.wait({work}, timeout=seconds + 15)  # 15 s to close the session
    late = not work.done()
    if late:
        work.cancel()
        await asyncio.wait({work}, timeout=15)
    if result is None:
        error = None if late or work.cancelled() else work.exception()
        result = nothing(f"{type(error).__name__}: {error}" if error else f"the table was not loaded in {start_seconds} s")
    elif work.done() and not work.cancelled():
        work.exception()  # errors of closing a session after a cancelled call do not matter; the values are complete
    result |= {"calls": sum(caller.made.values()), "calls_by_tool": dict(caller.made)}  # with get_data
    return {"domain": domain, "uuid": uuid, "query": question, **result, "seconds_with_start": round(time.monotonic() - begin, 1)}


async def lookup_all(folder, out):
    """Reads only <folder>/input. Questions that are already in the file are kept."""
    import benchmark_runner as bench

    cfg = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1]
    out = Path(out)
    done = json.loads(out.read_text(encoding="utf-8")) if out.exists() else []
    for path in sorted(Path(folder, "input").glob("*.json")):
        for item in json.loads(path.read_text(encoding="utf-8")):
            if item["uuid"] in {d["uuid"] for d in done}:
                continue
            row = await lookup_one(cfg, path.stem, item["uuid"], item["dialogue"]["turns"][0]["query"])
            done.append(row)
            out.write_text(json.dumps(done, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
            print(f"{path.stem}: {row.get('rows')} rows, {len(row['columns'])} columns with values, {row['calls']} calls, "
                  f"{row['seconds']} s, complete: {row['complete']}{', ' + row['error'] if 'error' in row else ''}", flush=True)


def install(hints, write, limit):
    """Add the values to VAKRA's system message and take the lookup time off the time limit, in memory."""
    from agents.agent_interface import LangGraphReActAgent

    message, start = LangGraphReActAgent._build_system_message, LangGraphReActAgent.run

    async def run(self, input, *args, **kwargs):
        found = hints.get(input) if isinstance(input, str) else None
        self._value_hints = found["text"] if found else ""
        used = min(found["seconds"], LOOKUP_SECONDS) if found else 0
        write("hints_used.jsonl", query=input if isinstance(input, str) else None, characters=len(self._value_hints), seconds_taken_off=used)
        return await asyncio.wait_for(start(self, input, *args, **kwargs), limit - used)

    LangGraphReActAgent.run = run
    LangGraphReActAgent._build_system_message = lambda self: message(self) + getattr(self, "_value_hints", "")


def run(folder, options):
    sys.argv = ["runner.py", "none", folder, *options]
    sys.path.insert(0, str(HERE))
    import logging

    import runner  # logs replies and HTTP statuses exactly as in the baseline

    bench = runner.benchmark_runner
    hints = {h["query"]: h for h in json.loads(Path(folder, "hints.json").read_text(encoding="utf-8"))}
    install(hints, runner.write, bench.AGENT_TIMEOUT_SECONDS)
    bench.create_llm = runner.create_llm
    client = logging.getLogger("openai._base_client")
    client.setLevel(logging.DEBUG)
    client.addHandler(runner.HttpLog())
    sys.argv = ["benchmark_runner.py", *options]
    bench.main()


NEW_CODE = ("value_hints.py", "run_value_hints.sh")


def prepare(folder, data):
    """After the lookup and before the run: record the settings and the hash of the values."""
    import manage

    folder = Path(folder)
    if (folder / "predictions").exists():
        raise SystemExit(f"{folder} already has results; not changing its config.")
    base = manage.load(HERE.parents[1] / "results/subtask1/mcp1/baseline/config.json")
    for key, value in manage.state(data).items():
        if value != base[key]:
            raise SystemExit(f"{key} differs from the new baseline.")
    hints = manage.load(folder / "hints.json")
    if {h["uuid"] for h in hints} != set(base["ids"].values()):
        raise SystemExit("hints.json does not hold exactly the 25 questions.")
    config = {**base, "prepared": manage.now(), "run": "value_hints",
              "change": "stored column values close to the question are added to the system message; everything else as in the new "
                        "baseline, without the full-result check and the text-call check",
              "hints": {"seconds_per_question": LOOKUP_SECONDS, "seconds_to_load_the_table": START_SECONDS, "values_per_column": SHOW, "max_characters": MAX_TEXT,
                        "corrects_names": False, "corrects_values": False, "uses_reference": False},
              "command": "bash scripts/mcp1/run_value_hints.sh",
              "hints_sha256": {"hints.json": manage.sha(folder / "hints.json")},
              "check_code_sha256": {f"scripts/mcp1/{n}": manage.sha(HERE / n) for n in NEW_CODE}}
    (folder / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
    print("Prepared", folder / "config.json")


def verify(folder, data):
    import manage

    config = manage.load(Path(folder, "config.json"))
    for name, digest in {**config["check_code_sha256"], **config["hints_sha256"]}.items():
        if manage.sha(HERE.parents[1] / name if "/" in name else Path(folder, name)) != digest:
            raise SystemExit(f"{name} differs from config.json.")
    manage.verify(folder, data)


def filters_right(reference, calls):
    """Unofficial: which filters of the reference did the model make with the same tool, column, condition and value?"""
    def plain(v):
        try:
            return float(v)
        except (TypeError, ValueError):
            return str(v)

    key = lambda name, a: (name, str(a.get("key_name")), a.get("condition"), plain(a.get("value")))
    made = {key(c["name"], c.get("args") or c.get("arguments") or {}) for c in calls}
    return [key(c["name"], c["arguments"]) in made for c in reference if "value" in c["arguments"]]


def report(folder, data):
    """After the run: costs, and the unofficial filter measure next to the baseline. Only here the reference is read."""
    import manage

    folder = Path(folder)
    manage.summary(folder, data)
    config, base = manage.load(folder / "config.json"), HERE.parents[1] / "results/subtask1/mcp1/baseline"
    hints, questions = {h["uuid"]: h for h in manage.load(folder / "hints.json")}, []
    logs = {"baseline": manage.rows(base / "replies.jsonl"), "with values": manage.rows(folder / "replies.jsonl")}
    seconds = {n: {q["domain"]: q.get("seconds") for q in manage.load(f / "summary.json")["questions"]} for n, f in (("baseline", base), ("with values", folder))}
    for domain, uuid in config["ids"].items():
        h = hints[uuid]
        reference = manage.load(Path(data, manage.CONTAINER, "output", f"{domain}.json"))[0]["output"][0]["sequence"]["tool_call"]
        row = {"domain": domain, "style": h.get("style"), "lookup_calls": h["calls"], "lookup_seconds": h["seconds"], "lookup_complete": h["complete"], "characters": len(h["text"])}
        for name, log in logs.items():
            mine = [r for r in log if r["query"] == h["query"]]
            last = max((r["attempt"] for r in mine), default=None)
            mine = [r for r in mine if r["attempt"] == last]
            right = filters_right(reference, [c for r in mine for c in r.get("tool_calls") or []])
            row[name] = {"filters": len(right), "right": sum(right), "seconds": seconds[name].get(domain), "model_replies": len(mine),
                         "prompt_tokens": sum(r.get("prompt_tokens") or 0 for r in mine)}
        questions.append(row)
    total = {}
    for style in ("SLOT", "SEL", "all"):
        mine = [q for q in questions if style in (q["style"], "all")]
        total[style] = {"questions": len(mine), "lookup_calls": sum(q["lookup_calls"] or 0 for q in mine), "lookup_seconds": round(sum(q["lookup_seconds"] for q in mine), 1),
                        **{n: {"filters right (unofficial)": f"{sum(q[n]['right'] for q in mine)}/{sum(q[n]['filters'] for q in mine)}",
                               "prompt_tokens": sum(q[n]["prompt_tokens"] for q in mine),
                               "seconds_without_lookup": round(sum(q[n]["seconds"] or 0 for q in mine), 1)} for n in logs}}
    (folder / "hints_report.json").write_text(json.dumps({"totals": total, "questions": questions}, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(json.dumps(total, indent=1))


if __name__ == "__main__":
    if sys.argv[1] == "run":
        run(sys.argv[2], sys.argv[3:])
    else:
        sys.path[:0] = [str(HERE), os.getcwd()]
        if sys.argv[1] == "lookup":
            asyncio.run(lookup_all(sys.argv[2], sys.argv[3]))
        else:
            {"prepare": prepare, "verify": verify, "report": report}[sys.argv[1]](sys.argv[2], sys.argv[3])
