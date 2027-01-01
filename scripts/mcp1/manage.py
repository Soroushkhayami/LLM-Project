"""Settings, checks and summary for the Subtask 1 runs with mcp 1.x. No model is called here.

prepare: write config.json (settings, package versions, SHA-256 hashes) for the runs, before they start.
verify:  stop if anything differs from config.json, then note the start in runs.jsonl.
summary: timeouts, HTTP 524s, times and cut-off replies per question.
Run from the VAKRA folder, in its environment.
"""
import argparse
import collections
import datetime
import hashlib
import importlib.metadata
import json
import os
import platform
import re
import subprocess
import sys
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
CONTAINER = "capability_1_bi_apis"
RUNS = {"baseline": None, "max_tokens_512": 512, "max_tokens_1024": 1024}
OURS = ["scripts/mcp1/" + n for n in ("runner.py", "manage.py", "check_tools.py", "run.sh", "evaluate.sh")] + [
    "scripts/subtask1_mini_dev.py"]
VAKRA = ["benchmark_runner.py", "agents/agent_interface.py", "agents/llm.py", "agents/mcp_tool_wrapper.py",
         "agents/components/tool_shortlister.py", "benchmark/mcp_client.py",
         "benchmark/runner_helpers.py", "benchmark/mcp_connection_config.yaml", "scripts/error_analysis_script.py",
         "evaluator/evaluator.py", "evaluator/mcp_tools.py", "environment/configs/mcp_tool_universe_id_mapping.yaml"]
PACKAGES = ["mcp", "langchain", "langchain-core", "langchain-openai", "langgraph", "openai", "pydantic"]


def sha(data):
    """SHA-256 with CRLF replaced by LF, so hashes match on Windows and Linux."""
    data = data.encode() if isinstance(data, str) else Path(data).read_bytes()
    return hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()


def command(*args):
    return subprocess.run(args, check=True, capture_output=True, text=True).stdout.strip()


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def rows(path):
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines()] if Path(path).exists() else []


def now():
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def state(data):
    """Everything that can be measured now and must stay the same until the run."""
    return {
        "python": platform.python_version(),
        "packages": {p: importlib.metadata.version(p) for p in PACKAGES},
        "pip_freeze_sha256": sha(command(sys.executable, "-m", "pip", "freeze") + "\n"),
        "vakra_commit": command("git", "rev-parse", "HEAD"),
        "vakra_image": command("docker", "inspect", CONTAINER, "--format", "{{.Image}}"),
        "container_mcp": command("docker", "exec", CONTAINER, "python", "-c",
                                 "import importlib.metadata as m; print(m.version('mcp'))"),
        "questions_sha256": sha(REPO / "data/mini_dev/capability_1_mini_dev.json"),
        "input_sha256": {p.name: sha(p) for p in sorted(Path(data, CONTAINER, "input").glob("*.json"))},
        "code_sha256": {**{n: sha(REPO / n) for n in OURS}, **{"vakra/" + n: sha(Path(n)) for n in VAKRA}},
    }


def prepare(root, data):
    old, measured = load(REPO / "results/subtask1/mini_dev_config.json"), state(data)
    for key in ("vakra_commit", "vakra_image", "questions_sha256", "input_sha256"):
        if measured[key] != old[key]:
            raise SystemExit(f"{key} differs from the old baseline.")
    for name, digest in old["code_sha256"].items():
        if name in measured["code_sha256"] and measured["code_sha256"][name] != digest:
            raise SystemExit(f"{name} differs from the old baseline.")
    if measured["pip_freeze_sha256"] != sha(REPO / "results/subtask1/mcp1/pip_freeze.txt"):
        raise SystemExit("The installed packages differ from pip_freeze.txt.")
    same = ("system", "split", "capability_id", "questions", "questions_file", "model", "max_model_len", "model_host",
            "provider", "temperature", "top_k_tools", "max_iterations", "agent_timeout_seconds", "tool_host",
            "vakra_local_changes")
    for name, cap in RUNS.items():
        folder = Path(root, name)
        if (folder / "predictions").exists():
            raise SystemExit(f"{folder} already has results; not changing its config.")
        folder.mkdir(parents=True, exist_ok=True)
        config = {"prepared": now(), "run": name, "max_tokens": cap,
                  "change": "mcp 1.x instead of 2.4.0 (old baseline: results/subtask1/mini_dev)" if cap is None
                  else f"max_tokens={cap}; everything else as in results/subtask1/mcp1/baseline",
                  **{k: old[k] for k in same},
                  "judge_model": "openai/gpt-oss-120b", "judge_backend": "groq", "judge_temperature": 0, "k": 1,
                  "command": f"bash scripts/mcp1/run.sh {name}", "ids": old["ids"], **measured,
                  "hash_notes": ["SHA-256 with CRLF replaced by LF, so hashes match on Windows and Linux.",
                                 "All hashes were recorded before the run; run.sh stops if one has changed.",
                                 "pip_freeze_sha256 is the hash of results/subtask1/mcp1/pip_freeze.txt."]}
        (folder / "config.json").write_text(json.dumps(config, indent=2) + "\n", encoding="utf-8")
        print("Prepared", folder / "config.json")


def verify(folder, data):
    config = load(Path(folder, "config.json"))
    for key, value in state(data).items():
        if value != config[key]:
            detail = [k for k in {**value, **config[key]} if value.get(k) != config[key].get(k)] if isinstance(value, dict) else value
            raise SystemExit(f"{key} differs from config.json: {detail}")
    served = json.loads(os.environ["MODELS"])["data"][0]
    if (served["id"], served["max_model_len"]) != (config["model"], config["max_model_len"]):
        raise SystemExit("The served model differs from config.json.")
    row = {"started": now(), "model_server_started": os.environ.get("SERVER_START") or None}
    if row["model_server_started"]:
        row["model_server_started"] = datetime.datetime.fromtimestamp(float(row["model_server_started"])).astimezone().isoformat(timespec="seconds")
    with open(Path(folder, "runs.jsonl"), "a", encoding="utf-8") as f:
        f.write(json.dumps(row) + "\n")
    print("Settings, packages, files and model match config.json.")


def summary(folder, data):
    folder, seen = Path(folder), {}
    config = load(folder / "config.json")
    logs = {n: rows(folder / f"{n}.jsonl") for n in ("replies", "http")}
    known = {d: {t["tool"]: set(t["server"]) for t in v["details"]}
             for d, v in load(REPO / "results/subtask1/mcp1/tools_after.json")["domains"].items()}
    questions = []
    for domain, uuid in config["ids"].items():
        path = folder / "predictions" / f"{domain}.json"
        if not path.exists():
            questions.append({"domain": domain, "uuid": uuid, "status": "missing"})
            continue
        r = next(x for x in load(path) if x["uuid"] == uuid)
        asked = next(x for x in load(Path(data, CONTAINER, "input", f"{domain}.json")) if x["uuid"] == uuid)
        query, mine = asked["dialogue"]["turns"][0]["query"], {}
        for n, all_rows in logs.items():
            hits = [x for x in all_rows if x["query"] == query]
            last = max((x["attempt"] for x in hits), default=None)  # a repeated question counts once
            mine[n] = [x for x in hits if x["attempt"] == last]
        replies, http, error = mine["replies"], mine["http"], r.get("error") or ""
        answer = (r["output"][-1].get("answer") if r["output"] else "") or ""
        calls = [c for x in replies for c in x.get("tool_calls") or []]
        questions.append({
            "domain": domain, "uuid": uuid, "status": r["status"], "error": error[:200] or None,
            "seconds": round(r["duration_s"], 1), "timeout": error.startswith("Agent timed out"),
            "http_524": sum(x["status"] == 524 for x in http),
            "other_http_problems": [x["status"] or x["error"] for x in http if x["status"] not in (200, 524)],
            "replies": len(replies), "cut_off_replies": sum(x.get("finish_reason") == "length" for x in replies),
            "reply_tokens": sum(x.get("reply_tokens") or 0 for x in replies),
            "longest_reply_tokens": max((x.get("reply_tokens") or 0 for x in replies), default=0),
            "tool_calls": len(calls),
            "calls_with_unknown_arguments": sum(not set(c["args"]) <= known[domain].get(c["name"], set()) for c in calls),
            "answer_is_a_tool_call_as_text": bool(re.search(r"<tool_call>|\"arguments\"\s*:", str(answer))),
            "crash_on_tool_arguments": "ValidationError" in error})
    done = [q for q in questions if q["status"] != "missing"]
    total = {"questions": len(questions), "finished": len(done),
             "status": dict(collections.Counter(q["status"] for q in questions)),
             "timeouts": sum(q["timeout"] for q in done), "questions_with_http_524": sum(q["http_524"] > 0 for q in done),
             **{k: sum(q[k] for q in done) for k in (
                 "http_524", "replies", "cut_off_replies", "reply_tokens", "tool_calls", "calls_with_unknown_arguments",
                 "answer_is_a_tool_call_as_text", "crash_on_tool_arguments")},
             "seconds_total": round(sum(q["seconds"] for q in done), 1),
             "seconds_per_question": round(sum(q["seconds"] for q in done) / max(len(done), 1), 1)}
    (folder / "summary.json").write_text(json.dumps({"summary": total, "questions": questions}, indent=2, ensure_ascii=False) + "\n",
                                         encoding="utf-8")
    print(json.dumps(total, indent=2))
    if bad := [q["domain"] for q in done if q["other_http_problems"]]:
        print("CHECK: connection problems other than a 524 in:", ", ".join(bad))


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    p.add_argument("cmd", choices=["prepare", "verify", "summary"])
    p.add_argument("folder", help="prepare: results root; otherwise the folder of one run")
    p.add_argument("data", help="folder made by subtask1_mini_dev.py prepare")
    a = p.parse_args()
    {"prepare": prepare, "verify": verify, "summary": summary}[a.cmd](a.folder, a.data)
