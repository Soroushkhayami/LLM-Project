#!/usr/bin/env python3
"""S4-4. check: offline proxy audit and rule comparison. run: separate mini_dev experiment.
status: inspect checkpoints. Only run uses Docker and the model. Requires topic_check.py
and the original K40 paired experiment. The map is frozen before reference inspection.
"""
import argparse
import asyncio
from collections import Counter
import fcntl
import hashlib
import json
import logging
import os
from pathlib import Path
import shlex
import subprocess
import sys
import tempfile
import time

SELF = Path(__file__).resolve()
HOME = Path.home()
BASE = HOME / "vakra4-k40-paired-v1"
OUT = HOME / "vakra4-k40-topic-v1"
CODE = HOME / "vakra4-night"
if not (CODE / "run.py").is_file():
    CODE = SELF.parent
MAP_SHA = "3b5179436dc9280588368fd7db70fd7d184375fb75d0e1697a5a2bea4626fd4a"
ARM = "topic_v1"


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def sha(path):
    require(path.is_file(), f"Missing file: {path}")
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read(path):
    require(path.is_file(), f"Missing file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def audit_disagreements(t, root):
    pred, _ = t.predict(root)
    fingerprint = hashlib.sha256(json.dumps(pred, sort_keys=True).encode()).hexdigest()
    summaries = [read(p) for p in HOME.glob("vakra4-topic-v1-*/summary.json")]
    matches = [s for s in summaries if s.get("prediction_sha256") == fingerprint
               and s.get("script_sha256") == MAP_SHA]
    require(matches and all(s == matches[0] for s in matches),
            "No consistent matching audit. Check the original topic_check.py and summary.")
    summary = matches[0]
    print("Frozen map and training predictions match the audit.")
    print("Proxy agreement:", summary["correct"], "/", summary["scorable"])
    train = root / "vendor/vakra/data/train" / t.CAP
    totals = Counter()
    for domain, count in sorted(summary["errors_by_domain"].items()):
        wanted = {u for u, v in pred.items() if v[0] == domain}
        require(wanted, "Unexpected domain in summary")
        topics = {r["uuid"]: t.parse(r["additional_instructions"])[0]
                  for r in read(train/"input"/(domain+".json")) if r["uuid"] in wanted}
        seen, errors = set(), 0
        for uid, record in t.selected_outputs(train/"output"/(domain+".json"), wanted):
            require(uid not in seen and record is not None, "Duplicate or unavailable reference")
            seen.add(uid)
            _, turn_id, restriction, rule = pred[uid]
            turn, = [v for v in record["output"] if v["turn_id"] == turn_id]
            proxy = t.infer_reference(turn, restriction)
            if proxy not in ("yes", "no"):
                continue
            require(rule in {"BOTH", "API", "DOCS"}, "Unexpected rule")
            if (rule != "BOTH") == (proxy == "yes"):
                continue
            kind = "FN" if proxy == "yes" else "FP"
            errors += 1
            totals[kind] += 1
            print(f"{kind} | {domain} | database={t.DB[domain]} | policy={topics[uid]} "
                  f"| if active={restriction} | predicted={rule}")
        require(seen == wanted and errors == count, "Audit mismatch: "+domain)
    require(all(totals[k] == summary["confusion"][k] for k in ("FP", "FN")),
            "Disagreement counts changed")


def preview(t, r, ids):
    changes, conditional = [], 0
    for d, uid in sorted(ids.items()):
        row, = read(r.SPLIT/"input"/(d+".json"))
        full, = read(BASE/"improved"/(d+".json"))
        require(row["domain"] == d and full["uuid"] == row["uuid"] == uid, "Mismatch: "+d)
        text = row.get("additional_instructions")
        active_topic, _ = t.parse(text)
        conditional += int(active_topic is not None)
        old, new = full["decision"]["rule"], t.source_rule(d, text)
        require(new != "UNKNOWN", "Unrecognized policy: "+d)
        if old != new:
            changes.append(d)
            print(f"mini_dev {d}: {old} -> {new}")
    print(f"mini_dev: {len(ids)} IDs, {conditional} conditional, {len(changes)} rules changed")


def runtime(r):
    # Re-enter this launcher rather than falling back to the original paired entry point.
    py = r.V / ".venv/bin/python"
    require(py.is_file(), "Missing VAKRA environment")
    cmd = [str(py), "-Bu", str(SELF), *sys.argv[1:]]
    if Path(sys.prefix).resolve() != py.parent.parent.resolve():
        os.execv(cmd[0], cmd)
    if subprocess.run(["docker", "info"], capture_output=True).returncode:
        require(not os.environ.get("SUBTASK4_SG"), "Docker unavailable")
        os.environ["SUBTASK4_SG"] = "1"
        os.execlp("sg", "sg", "docker", "-c", shlex.join(cmd))


async def experiment(t, r, ids):
    import benchmark_runner as br
    from policy import guarded_factory
    items, _ = br.load_benchmark_data(capability_id=4)
    require(len(items) == 25 and {i.domain: i.uuid for i in items} == ids,
            "The runner loaded different items")
    by_domain = {i.domain: i for i in items}
    cfg = br.load_mcp_config(br.DEFAULT_MCP_CONFIG)[4]
    model = br.create_llm(provider="openai", model=r.MODEL, temperature=0.0)
    original = br._get_agent
    dest = OUT / ARM
    dest.mkdir(exist_ok=True)
    streak = 0
    for d in r.pending(ARM, ids):
        item = by_domain[d]
        tmp = Path(tempfile.mkdtemp(prefix=d+"-", dir=dest))
        print("Starting", ARM, d, flush=True)
        started = time.monotonic()
        rule = t.source_rule(item.domain, item.additional_instructions)
        trace = dict(rule=rule, policy_seconds=round(time.monotonic()-started, 6), arm=ARM)
        require(rule != "UNKNOWN", "Unrecognized policy: "+d)
        log = br.CapabilityLogger(4, tmp/"run.log")
        try:
            br._get_agent = guarded_factory(original, model, item, trace)
            results = await br.run_benchmark_for_domain(
                domain=d, items=[item], cfg=cfg, capability_id=4, llm=model,
                tlog=log, top_k_tools=40, max_iterations=None)
        finally:
            br._get_agent = original
            log.close()
        require(len(results) == 1 and results[0].uuid == ids[d] and results[0].domain == d,
                "Unexpected result for "+d)
        result = results[0]
        result.shortlisted_tools = trace.get("offered", [])
        br.save_results_ground_truth(results, tmp)
        br.save_tools_log(results, tmp)
        r.save(tmp/"trace.json", trace)
        error = str(result.error or "").lower()
        require(not r.transport(error) and not any(s in error for s in
                ("rate limit", "connection reset", "connection refused")),
                "Connection failed. Restore Colab and restart this command. Attempt retained.")
        row, = read(tmp/(d+".json"))
        require(row["uuid"] == ids[d], "Export mismatch")
        row["decision"] = {k:v for k,v in trace.items() if k not in ("draft","offered")}
        r.save(dest/(d+".json"), [row])
        streak = 0 if result.status == "success" else streak + 1
        print(f"Recorded {ARM} {25-len(r.pending(ARM, ids))}/25 {d} {result.status}", flush=True)
        require(streak < 3, "Paused after three failures. Inspect local logs.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=("check","run","status"))
    mode = parser.parse_args().mode
    os.umask(0o077)
    sys.dont_write_bytecode = True
    require(sha(SELF.with_name("topic_check.py")) == MAP_SHA, "Original topic_check.py required")
    base = read(BASE/"config.json")
    for f in ("policy.py","run.py"):
        require(sha(CODE/f) == base["code_sha256"][f], "Paired code changed: "+f)
    sys.path.insert(0, str(SELF.parent))
    import topic_check as t
    sys.path.insert(0, str(CODE))
    import run as r
    with tempfile.TemporaryDirectory() as work:
        r.OUT = Path(work)
        ids = r.check_inputs()
        require(read(r.OUT/"config.json") == base, "Paired inputs or sources changed")
    r.OUT = OUT
    config = dict(base, arm=ARM, map_sha256=MAP_SHA, launcher_sha256=sha(SELF))
    path = OUT/"config.json"
    if path.exists():
        require(read(path) == config, "Topic configuration changed. Old files preserved.")
    else:
        require(not (OUT/ARM).exists(), "Existing results without a configuration")
    remaining = r.pending(ARM, ids)
    if mode == "check":
        audit_disagreements(t, r.ROOT)
        preview(t, r, ids)
        print("CHECK OK. No inference or evaluation started.")
        return
    print(ARM, len(ids)-len(remaining), "/ 25 recorded")
    if mode == "status" or not remaining:
        return
    runtime(r)
    OUT.mkdir(exist_ok=True)
    with (OUT/".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another topic experiment is running")
        if path.exists():
            require(read(path) == config, "Topic configuration changed")
        else:
            r.save(path, config)
        r.prepare()
        r.connect()
        logging.basicConfig(level=logging.WARNING)
        asyncio.run(experiment(t, r, ids))
        print("Topic v1 recorded. Evaluation is separate.")


if __name__ == "__main__":
    main()
