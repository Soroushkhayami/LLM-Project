"""Extra list questions for the retrieval check of Subtask 1: selection, settings, report and comparison. No model here.

Three variants on the same questions:
  A  new baseline                               answers before the check, from the run full_result_check
  B  a sentence below the preview               run preview_sentence (preview_sentence.py)
  C  check in code before the final answer      run full_result_check (full_result_check.py, unchanged)

Selection rule, fixed before any model run:
  1. VAKRA's training split, without every ID of mini_dev and final (only the IDs of final are read).
  2. SLOT questions whose reference answer is a list with 4 to 45 different values. The judge replays only the last
     20 calls, and a call shows 3 rows: 45 values need about 15 calls, which leaves 5 for the model's own. With more calls
     the first filters are cut off, and the judge sees only errors, whatever the answer is. So longer lists are not measured.
  3. The reference path runs on the real server and returns as many rows as the reference answer, with values from it
     (the order of the rows may differ).
  4. No question text twice, and none that is also in mini_dev.
  5. All questions of the half that was not used to write the rule for list questions, then questions of the other half
     in the order of a hash, until there are 30.
Whether the check would fire plays no role. Reference answers are used here to select and to score, never during a run.

Usage (from the VAKRA folder, in its environment):
  python list_questions.py select <questions.json>
  python list_questions.py prepare <results root> <data folder>
  python list_questions.py verify|report <run folder> <data folder>
  python list_questions.py judge_set <results root> <data folder> <A|B|C> <output folder>
  python list_questions.py compare <results root> <data folder>
"""
import asyncio
import collections
import hashlib
import html
import json
import math
import os
import re
import shutil
import statistics
import subprocess
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parents[1]
sys.path[:0] = [os.getcwd(), str(HERE)]
import manage

CAP = manage.CONTAINER
TRAIN = Path("data/train") / CAP
SPLITS = "origin/setup/project-structure:vakra-advanced/eval/splits.json"  # IDs of the shared splits
QUESTIONS = REPO / "results/subtask1/list_questions/questions.json"
NUMBER, LEAST, MOST, JUDGE_CALLS = 30, 4, 45, 20
SLOT_TOOLS = {"filter_data", "sort_data", "aggregate_data", "transform_data", "retrieve_data", "group_data_by", "initialize_active_data"}
CODE = ["scripts/mcp1/" + n for n in ("list_questions.py", "preview_sentence.py", "full_result_check.py",
                                      "run_list_questions.sh", "evaluate_list_questions.sh")]
RUNS = {"full_result_check": "A and C: full-result check; the answers before the check are the baseline",
        "preview_sentence": "B: a sentence such as 'Showing 3 of 55 rows.' below each preview; everything else as in the new baseline"}


def save(path, data):
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8", newline="\n")


def half(uuid):
    return "used for the rule" if int(hashlib.sha256(uuid.encode()).hexdigest(), 16) % 2 else "not used for the rule"


# --- selection ---------------------------------------------------------------------------------------------------

def ids_to_avoid():
    text = subprocess.run(["git", "-C", str(REPO), "show", SPLITS], check=True, capture_output=True, text=True).stdout
    found, todo = {q["uuid"] for q in manage.load(REPO / "data/mini_dev/capability_1_mini_dev.json")}, [json.loads(text)]
    while todo:
        x = todo.pop()
        if isinstance(x, dict):
            todo += [*x.keys(), *x.values()]
        elif isinstance(x, list):
            todo += x
        else:
            found.add(str(x))
    return found


async def path_is_right(session, uuid, out):
    """Does the reference path give the reference answer on this server?"""
    async def call(name, args):
        return json.loads((await session.call_tool(name, args)).content[0].text)
    try:
        table = await call("get_data", {"tool_universe_id": uuid})
        for c in out["sequence"]["tool_call"][1:]:
            args = {k: v for k, v in c["arguments"].items() if k not in ("data", "data_source")}
            table = await call(c["name"], {**args, "data_label": table["handle"]})
        return table["num_records"] == len(out["answer"]) and set(plain(table["key_details"][0]["first_3_values"])) <= set(plain(out["answer"]))
    except (ValueError, KeyError, TypeError, IndexError):
        return False


def plain(values):
    return [str(float(v)) if isinstance(v, (int, float)) else str(v) for v in values]


async def select(path):
    import logging

    import benchmark_runner as bench

    logging.disable(logging.CRITICAL)
    if Path(path).exists():
        raise SystemExit(f"{path} exists; the selection is not repeated.")
    avoid, steps, found = ids_to_avoid(), collections.Counter(), collections.defaultdict(list)
    mini = {q["uuid"]: q["domain"] for q in manage.load(REPO / "data/mini_dev/capability_1_mini_dev.json")}
    texts = {r["output"][0]["query"].strip().lower() for d in set(mini.values())
             for r in manage.load(TRAIN / "output" / f"{d}.json") if r["uuid"] in mini}
    for file in sorted((TRAIN / "output").glob("*.json")):
        for r in manage.load(file):
            steps["questions in the training split"] += 1
            if any(r["uuid"] == a or r["uuid"] in a for a in avoid):
                steps["left out: in mini_dev or final"] += 1
                continue
            out = r["output"][0]
            answer, names = out["answer"], {c["name"] for c in out["sequence"]["tool_call"]}
            if not names <= SLOT_TOOLS or not isinstance(answer, list) or len({str(v) for v in answer}) < LEAST:
                continue
            steps[f"SLOT, {LEAST} or more different values"] += 1
            if len({str(v) for v in answer}) > MOST:
                steps[f"left out: more than {MOST} different values"] += 1
                continue
            if out["query"].strip().lower() in texts:
                steps["left out: same text as another question"] += 1
                continue
            texts.add(out["query"].strip().lower())
            found[file.stem].append((r["uuid"], out))
    cfg, good = bench.load_mcp_config(bench.DEFAULT_MCP_CONFIG)[1], []
    for domain, items in found.items():
        async with bench.create_client_and_connect(cfg, domain) as session:
            for uuid, out in items:
                if await path_is_right(session, uuid, out):
                    good.append({"uuid": uuid, "domain": domain, "stratum": "slot", "half": half(uuid),
                                 "rows": len(out["answer"]), "different_values": len({str(v) for v in out["answer"]})})
                else:
                    steps["left out: reference path does not give the reference answer"] += 1
                    print("reference path fails:", domain, uuid)
    good.sort(key=lambda q: (q["half"] != "not used for the rule", hashlib.sha256(f"list-questions:{q['uuid']}".encode()).hexdigest()))
    chosen = sorted(good[:NUMBER], key=lambda q: (q["domain"], q["uuid"]))
    steps["usable"], steps["chosen"] = len(good), len(chosen)
    save(path, chosen)
    save(Path(path).with_name("selection.json"), {"selected": manage.now(), "rule": "see the head of scripts/mcp1/list_questions.py", "steps": steps,
                                                   "chosen_by_half": collections.Counter(q["half"] for q in chosen),
                                                   "chosen_by_domain": collections.Counter(q["domain"] for q in chosen)})
    print(json.dumps(steps, indent=2), collections.Counter(q["half"] for q in chosen))


# --- settings ----------------------------------------------------------------------------------------------------

base_state = manage.state


def state(data):
    return {**base_state(data), "questions_sha256": manage.sha(QUESTIONS), "list_code_sha256": {n: manage.sha(REPO / n) for n in CODE}}


def prepare(root, data):
    import full_result_check as check
    from preview_sentence import SENTENCE

    base, now = manage.load(REPO / "results/subtask1/mcp1/baseline/config.json"), state(data)
    for key in ("python", "packages", "pip_freeze_sha256", "vakra_commit", "vakra_image", "container_mcp", "code_sha256"):
        if now[key] != base[key]:
            raise SystemExit(f"{key} differs from the new baseline.")
    for name, change in RUNS.items():
        folder = Path(root, name)
        if (folder / "predictions").exists():
            raise SystemExit(f"{folder} already has results; not changing its config.")
        config = {**base, **now, "prepared": manage.now(), "run": name, "change": change, "questions": len(manage.load(QUESTIONS)),
                  "split": "training split, without mini_dev and final", "questions_file": QUESTIONS.relative_to(REPO).as_posix(),
                  "model_host": "vLLM on Google Colab, ngrok", "command": f"bash scripts/mcp1/run_list_questions.sh {name}",
                  "ids": [q["uuid"] for q in manage.load(QUESTIONS)]}
        config.update({"check": {"preview_rows": check.PREVIEW, "max_values": check.MAX_VALUES, "enabled_for": sorted(check.ENABLED),
                                 "times_per_question": 1}} if name == "full_result_check" else {"sentence": SENTENCE.strip()})
        save(folder / "config.json", config)
        print("Prepared", folder / "config.json")


def verify(folder, data):
    manage.state = state  # same check as for the earlier runs, with these questions and this code
    manage.verify(folder, data)


# --- after a run ---------------------------------------------------------------------------------------------------

def records(folder):
    return {r["uuid"]: r for p in Path(folder).glob("*.json") if not p.stem.endswith("_tools") for r in manage.load(p)}


def references(data):
    return {r["uuid"]: r["output"][0] for p in Path(data, CAP, "output").glob("*.json") for r in manage.load(p)}


def calls(record):
    turn = record["output"][-1] if record["output"] else {}
    return (turn.get("sequence") or {}).get("tool_call") or []


def answer_of(record):
    return (record["output"][-1].get("answer") if record["output"] else "") or ""


def share(answer, reference):
    """Share of the different reference values that are in the answer. Our own measure, not VAKRA's.
    Numbers of list items ("4. ...") do not count as values, and a shorter value does not count inside a longer one."""
    def norm(x):
        return re.sub(r"(?<![\w.])(\d+)\.0+(?![\d.]|\.\w)", r"\1", " ".join(html.unescape(str(x)).lower().split()))
    values = sorted({norm(v) for v in reference if v is not None and not (isinstance(v, float) and math.isnan(v))}, key=len, reverse=True)
    text, hits = norm(re.sub(r"(?m)^\s*\d+[.)]\s+", "", str(answer))), 0
    for v in values:
        text, n = re.subn(rf"(?<!\w)(?<!\d\.){re.escape(v)}(?!\w|\.\d)", "\x00", text)
        hits += n > 0
    return round(hits / len(values), 3)


def read_logs(folder):
    """Rows of each log per question; a question repeated after a lost connection counts once, with its last attempt."""
    logs, last = {n: manage.rows(Path(folder, f"{n}.jsonl")) for n in ("replies", "http", "checks", "sentences")}, {}
    for r in logs["replies"] + logs["http"]:
        last[r["query"]] = max(r["attempt"], last.get(r["query"], ""))
    found = {n: collections.defaultdict(list) for n in logs}
    for n, rows in logs.items():
        for r in rows:
            if r["attempt"] == last.get(r["query"]):
                found[n][r["query"]].append(r)
    return found


def report(folder, data):
    """Per question: status, time, calls and share of correct values. For the check also the answers before it (variant A)."""
    folder, refs = Path(folder), references(data)
    preds, ids = records(folder / "predictions"), manage.load(folder / "config.json")["ids"]
    if missing := [u for u in ids if u not in preds]:
        raise SystemExit(f"{len(missing)} questions have no result: {missing}")
    logs = read_logs(folder)
    with_check, rows = manage.load(folder / "config.json")["run"] == "full_result_check", []
    copies = {s: collections.defaultdict(list) for s in ("before/predictions", "model_calls")} if with_check else {}
    for uuid in ids:
        record, ref = preds[uuid], refs[uuid]
        mine = {n: log.get(ref["query"], []) for n, log in logs.items()}
        row = {"uuid": uuid, "domain": record["domain"], "status": record["status"], "error": (record.get("error") or "")[:200] or None,
               "seconds": round(record["duration_s"], 1), "timeout": (record.get("error") or "").startswith("Agent timed out"),
               "vakra_calls": len(calls(record)), "more_calls_than_the_judge_sees": len(calls(record)) > JUDGE_CALLS, "replies": len(mine["replies"]),
               "http_problems": [x["status"] or x["error"] for x in mine["http"] if x["status"] != 200],
               "share": share(answer_of(record), ref["answer"]), "sentences": len(mine["sentences"])}
        if with_check:
            events = {e["event"]: e for e in mine["checks"]}
            first, done, kept = events.get("check"), events.get("done"), events.get("kept first answer")
            fired = bool(first and first["fired"])
            row.update(fired=fired, reason=first["reason"] if first else "no final answer", rows=first and first["rows"],
                       outcome=("second answer" if done else "first answer kept" if kept else "no end") if fired else None,
                       reads=(done or kept or {}).get("reads"))
            end = done or kept
            row["check_seconds"] = (datetime.fromisoformat(end["at"]) - datetime.fromisoformat(first["at"])).seconds if fired and end else 0
            for sub in copies:  # model_calls: without the calls made by get_full_column
                copy = json.loads(json.dumps(record))
                if fired and copy["output"]:
                    turn = copy["output"][-1]
                    if sub == "model_calls":
                        turn["sequence"]["tool_call"] = done["model_calls"] if done else first["calls_before"]
                    else:
                        turn.update(answer=first["answer_before"], sequence={"tool_call": first["calls_before"]})
                copies[sub][record["domain"]].append(copy)
                if sub == "before/predictions":
                    row.update(share_before=share(answer_of(copy), ref["answer"]), calls_before=len(calls(copy)))
        rows.append(row)
    for sub, domains in copies.items():
        for domain, items in domains.items():
            save(folder / sub / f"{domain}.json", items)
    total = {"questions": len(rows), "status": collections.Counter(r["status"] for r in rows), "timeouts": sum(r["timeout"] for r in rows),
             "seconds": round(sum(r["seconds"] for r in rows), 1), "vakra_calls": sum(r["vakra_calls"] for r in rows),
             "mean_share": round(statistics.mean(r["share"] for r in rows), 3), "questions_with_more_calls_than_the_judge_sees": sum(r["more_calls_than_the_judge_sees"] for r in rows),
             "questions_with_sentence": sum(r["sentences"] > 0 for r in rows),
             "questions_with_http_problems": sum(bool(r["http_problems"]) for r in rows)}
    if with_check:
        total.update(fired=sum(r["fired"] for r in rows), check_seconds=sum(r["check_seconds"] for r in rows),
                     mean_share_before=round(statistics.mean(r["share_before"] for r in rows), 3))
    save(folder / "report.json", {"summary": total, "questions": rows})
    print(json.dumps(total, indent=2))


# --- judging and comparison ------------------------------------------------------------------------------------------

def variants(root):
    return {"A": Path(root, "full_result_check/before"), "B": Path(root, "preview_sentence"), "C": Path(root, "full_result_check")}


def same(a, b):
    return answer_of(a) == answer_of(b) and [(c["name"], c["arguments"]) for c in calls(a)] == [(c["name"], c["arguments"]) for c in calls(b)]


def judge_set(root, data, variant, out):
    """What has to be judged: all of A, and the questions of B and C whose answer or calls differ from A.
    An identical prediction keeps A's verdict, so the judge's own variation cannot look like an effect."""
    if Path(out).exists():
        shutil.rmtree(out)
    folders = variants(root)
    base, mine = records(folders["A"] / "predictions"), records(folders[variant] / "predictions")
    wanted = [u for u in mine if variant == "A" or not same(base[u], mine[u])]
    for part, source in (("gt", {r["uuid"]: r for p in Path(data, CAP, "output").glob("*.json") for r in manage.load(p)}), ("pred", mine)):
        domains = collections.defaultdict(list)
        for u in wanted:
            domains[mine[u]["domain"]].append(source[u])
        for domain, items in domains.items():
            save(Path(out, part, f"{domain}.json"), items)
    print(f"{variant}: {len(wanted)} of {len(mine)} questions to judge")


def verdicts(folder):
    found = {}
    for path in [folder / "eval/results.json", *sorted((folder / "eval_judge_retry").glob("*/results.json"))]:  # retries only after a judge error
        for d in (manage.load(path)["domains"] if path.exists() else {}).values():
            for x in d["dialogues"]:
                m = (x["details"].get("per_turn") or [{}])[0].get("metadata") or {}
                if x["uuid"] not in found or found[x["uuid"]]["judge_error"]:
                    found[x["uuid"]] = {"gnd": int(m.get("groundedness_score") or 0), "answer": int(m.get("answer_score") or 0),
                                        "judge_error": "Judge Error" in str(m.get("score_explanation"))}
    return found


def mcnemar(better, worse):
    """Exact two-sided McNemar test on the questions that changed."""
    n = better + worse
    return min(1.0, 2 * sum(math.comb(n, k) for k in range(min(better, worse) + 1)) / 2 ** n) if n else 1.0


def compare(root, data):
    folders, refs = variants(root), references(data)
    preds = {v: records(f / "predictions") for v, f in folders.items()}
    reports = {n: {q["uuid"]: q for q in manage.load(Path(root, n, "report.json"))["questions"]} for n in RUNS}
    judged = {v: verdicts(f) for v, f in folders.items()}
    first = {n: {q: r[0] for q, r in read_logs(Path(root, n))["replies"].items()} for n in RUNS}
    rows = []
    for u in sorted(refs, key=lambda u: (preds["A"][u]["domain"], u)):
        c, b = reports["full_result_check"][u], reports["preview_sentence"][u]
        row = {"uuid": u, "domain": c["domain"], "query": refs[u]["query"], "fired": c["fired"], "sentences": b["sentences"],
               "first_reply_same_in_both_runs": all(first["full_result_check"].get(refs[u]["query"], {}).get(k) == first["preview_sentence"].get(refs[u]["query"], {}).get(k)
                                                     for k in ("text", "tool_calls")),
               "A": {"share": c["share_before"], "vakra_calls": c["calls_before"], "seconds": round(c["seconds"] - c["check_seconds"], 1)},
               "B": {k: b[k] for k in ("share", "vakra_calls", "seconds")}, "C": {k: c[k] for k in ("share", "vakra_calls", "seconds")}}
        for v in "ABC":
            row[v]["same_as_A"] = v == "A" or same(preds["A"][u], preds[v][u])
            row[v].update(judged["A" if row[v]["same_as_A"] else v].get(u, {"gnd": None, "answer": None}))
        rows.append(row)
    result = {"questions": len(rows), "first_replies_same_in_both_runs": sum(r["first_reply_same_in_both_runs"] for r in rows)}
    for v in "ABC":
        mine = [r[v] for r in rows]
        complete = all(m["gnd"] is not None and not m.get("judge_error") for m in mine)
        result[v] = {"gnd": sum(m["gnd"] for m in mine) if complete else None, "answer": sum(m["answer"] for m in mine) if complete else None,
                     "mean_share": round(statistics.mean(m["share"] for m in mine), 3), "full_lists": sum(m["share"] == 1 for m in mine),
                     "vakra_calls": sum(m["vakra_calls"] for m in mine), "seconds": round(sum(m["seconds"] for m in mine), 1),
                     "changed_from_A": sum(not m["same_as_A"] for m in mine)}
    for x, y in (("A", "B"), ("A", "C"), ("B", "C")):
        pair = {"share_up": sum(r[y]["share"] > r[x]["share"] for r in rows),
                "share_down": [r["uuid"] for r in rows if r[y]["share"] < r[x]["share"]]}
        for k in ("gnd", "answer"):
            if result[x][k] is not None and result[y][k] is not None:
                up, down = [[r["uuid"] for r in rows if r[y][k] - r[x][k] == s] for s in (1, -1)]
                pair[k] = {"became_right": up, "became_wrong": down, "mcnemar_exact_p": round(mcnemar(len(up), len(down)), 4)}
            else:
                pair[k] = "not judged completely"
        result[f"{x} to {y}"] = pair
    save(Path(root, "comparison.json"), {"summary": result, "questions": rows})
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    command = {"select": select, "prepare": prepare, "verify": verify, "report": report, "judge_set": judge_set, "compare": compare}[sys.argv[1]]
    done = command(*sys.argv[2:])
    if asyncio.iscoroutine(done):
        asyncio.run(done)
