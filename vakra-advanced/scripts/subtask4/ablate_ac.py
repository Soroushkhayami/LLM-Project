#!/usr/bin/env python3
"""K=40 ablations for Issue 4. Use 'check' before 'A', 'C' or 'both'.

A restores single-turn instructions. C also applies the original final verifier.
Neither arm removes tools before the original shortlist. No gold answers are read.
Use the same pinned environment and Colab model as the paired experiment.
"""
import argparse
import asyncio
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

SELF = Path(__file__).resolve()
HOME = Path.home()
BASE = HOME / "vakra4-k40-paired-v1"
OUT = HOME / "vakra4-k40-ac-v1"
CODE = HOME / "vakra4-night"
if not (CODE / "run.py").is_file():
    CODE = SELF.parent
ARMS = ("A", "C")


def read(p):
    return json.loads(p.read_text(encoding="utf-8"))


def digest(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def require(ok, message):
    if not ok:
        raise SystemExit(message)


def verify_b(ids):
    candidates = sorted(BASE.glob("ablation-B-*"))
    if len(candidates) != 1:
        print("B audit skipped: expected one reconstruction, found", len(candidates))
        return
    folder = candidates[0]
    require({p.stem for p in folder.glob("*.json")} == set(ids), "B file set mismatch")
    changed, failed = [], []
    for d, uid in sorted(ids.items()):
        final, = read(BASE / "improved" / (d + ".json"))
        before, = read(folder / (d + ".json"))
        final.pop("decision", None)
        require(final["uuid"] == before["uuid"] == uid, "B UUID mismatch: " + d)
        matches = [p for p in (BASE / "improved").glob(d + "-*/trace.json")
                   if read(p.parent / (d + ".json")) == [final]]
        require(len(matches) == 1, "Ambiguous trace: " + d)
        draft = read(matches[0]).get("draft")
        if final["status"] == "success":
            target, = final["output"]
            actual, = before["output"]
            require(draft and draft == actual["answer"], "B draft mismatch: " + d)
            if draft != target["answer"]:
                changed.append(d)
            target["answer"] = draft
        else:
            require(not draft, "Unexpected draft for failed run: " + d)
            failed.append(d)
        require(final == before, "B call history or metadata changed: " + d)
    print(f"B verified: {len(ids)-len(failed)} drafts, {len(failed)} failures, {len(changed)} changed answers")
    print("B uses timing and failures from Full. It is a reconstruction.")


def factory_a(original, trace):
    from agents.agent_interface import Message

    def make(capability_id, llm, tools, top_k_tools, max_iterations=None):
        agent = original(capability_id, llm, tools, top_k_tools, max_iterations)
        invoke = agent.run

        async def run(input, additional_instructions=None):
            if isinstance(input, str) and (additional_instructions or "").strip():
                input = [Message(role="user", content=input)]
            response = await invoke(input=input, additional_instructions=additional_instructions)
            trace["offered"] = response.shortlisted_tools
            trace["draft"] = response.content
            trace["check"] = "disabled"
            return response

        agent.run = run
        return agent
    return make


def enter_runtime(r):
    # Re-execute this entry point before run.prepare(), which otherwise starts run.py.
    py = r.V / ".venv/bin/python"
    require(py.is_file(), "Missing VAKRA environment")
    cmd = [str(py), "-Bu", str(SELF), *sys.argv[1:]]
    if Path(sys.prefix).resolve() != py.parent.parent.resolve():
        os.execv(cmd[0], cmd)
    if subprocess.run(["docker", "info"], capture_output=True).returncode:
        require(not os.environ.get("SUBTASK4_SG"), "Docker unavailable")
        os.environ["SUBTASK4_SG"] = "1"
        os.execlp("sg", "sg", "docker", "-c", shlex.join(cmd))


async def run_arms(r, arms, ids):
    import benchmark_runner as br
    from policy import guarded_factory
    items, _ = br.load_benchmark_data(capability_id=4)
    require(len(items) == 25 and {i.domain: i.uuid for i in items} == ids,
            "The runner loaded different items")
    by_domain = {i.domain: i for i in items}
    cfg = br.load_mcp_config(br.DEFAULT_MCP_CONFIG)[4]
    model = br.create_llm(provider="openai", model=r.MODEL, temperature=0.0)
    original = br._get_agent
    for arm in arms:
        folder = OUT / arm
        folder.mkdir(exist_ok=True)
        streak = 0
        for d in r.pending(arm, ids):
            item = by_domain[d]
            tmp = Path(tempfile.mkdtemp(prefix=d + "-", dir=folder))
            trace = {"arm": arm, "rule": "BOTH", "policy_seconds": 0.0}
            log = br.CapabilityLogger(4, tmp / "run.log")
            try:
                # The original BOTH rule passes every candidate and skips classification.
                br._get_agent = (factory_a(original, trace) if arm == "A" else
                                 guarded_factory(original, model, item, trace))
                results = await br.run_benchmark_for_domain(
                    domain=d, items=[item], cfg=cfg, capability_id=4, llm=model,
                    tlog=log, top_k_tools=40, max_iterations=None)
            finally:
                br._get_agent = original
                log.close()
            require(len(results) == 1 and results[0].uuid == ids[d] and results[0].domain == d,
                    "Unexpected result for " + d)
            result = results[0]
            br.save_results_ground_truth(results, tmp)
            br.save_tools_log(results, tmp)
            r.save(tmp / "trace.json", trace)
            error = str(result.error or "").lower()
            require(not r.transport(error) and not any(x in error for x in
                    ("error code: 429", "rate limit", "connection reset", "connection refused")),
                    "Connection failed. Restore Colab and restart the same command. Attempt retained.")
            data = read(tmp / (d + ".json"))
            require(len(data) == 1 and data[0]["uuid"] == ids[d], "Export mismatch")
            data[0]["decision"] = {k:v for k,v in trace.items() if k not in ("draft","offered")}
            r.save(folder / (d + ".json"), data)
            streak = 0 if result.status == "success" else streak + 1
            print(f"Recorded {arm} {25-len(r.pending(arm, ids))}/25 {d} {result.status}", flush=True)
            require(streak < 3, "Paused after three failures. Inspect local logs.")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["check", "status", "A", "C", "both"])
    mode = parser.parse_args().mode
    os.umask(0o077)
    sys.dont_write_bytecode = True
    previous = read(BASE / "config.json")
    for f in ("run.py", "policy.py"):
        require((CODE/f).is_file() and digest(CODE/f) == previous["code_sha256"][f],
                "Missing or changed paired runner: " + str(CODE/f))
    sys.path.insert(0, str(CODE))
    import run as r
    r.OUT = OUT
    arms = ARMS if mode == "both" else (mode,)
    if mode == "status":
        for arm in ARMS:
            print(arm, 25-len(r.pending(arm, previous["ids"])), "/ 25 recorded")
        return
    if mode != "check" and any(r.pending(arm, previous["ids"]) for arm in arms):
        enter_runtime(r)
    OUT.mkdir(exist_ok=True)
    with (OUT / ".lock").open("a") as lock:
        try:
            fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except BlockingIOError:
            raise SystemExit("Another A/C process is active")
        # Validate in a disposable directory so the paired configuration stays read-only.
        with tempfile.TemporaryDirectory() as work:
            r.OUT = Path(work)
            ids = r.check_inputs()
            require(read(r.OUT/"config.json") == previous, "Base configuration or sources changed")
            r.OUT = OUT
        settings = dict(previous, launcher_sha256=digest(SELF),
                        arms={"A": "delivery", "C": "delivery + original verifier"},
                        stage1_filtering=False)
        path = OUT / "config.json"
        if path.exists():
            require(read(path) == settings, "A/C configuration changed. Old files preserved.")
        elif any((OUT / arm).exists() for arm in ARMS):
            raise SystemExit("Existing A/C folders without a configuration")
        verify_b(ids)
        print("K=40 inputs and source hashes match. Output:", OUT)
        if mode == "check":
            print("CHECK OK. No inference or evaluation started.")
            return
        if not any(r.pending(arm, ids) for arm in arms):
            print("Selected runs already recorded.")
            return
        if not path.exists():
            r.save(path, settings)
        r.prepare()
        r.connect()
        logging.basicConfig(level=logging.WARNING)
        asyncio.run(run_arms(r, arms, ids))
        print("Selected runs recorded. Evaluation is separate.")


if __name__ == "__main__":
    main()
