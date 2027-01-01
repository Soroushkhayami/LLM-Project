"""Run IBM VAKRA's evaluator on the paired K=40 mini_dev runs. Linux, Python 3.10+.
Usage: sg docker -c 'python3 ~/vakra4_allturns.py paired'
V3 checks every turn and carries forward validated V2 results only.
Confirmed HTTP 413 judge failures stay ungraded. Run status to see them.
Repeat the same command to resume. No agent inference. Keep raw outputs private.
"""
import argparse
import re
from collections import Counter
import csv
import fcntl
import getpass
import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import sys
import tempfile
import time

HOME = Path.home()
ROOT = HOME / "LLM-Project/vakra-advanced"
V = ROOT / "vendor/vakra"
PY = V / ".venv/bin/python"
GT = ROOT / "data/splits/mini_dev/capability_4_multiturn/output"
PAIR = HOME / "vakra4-k40-paired-v1"
ARMS = ("baseline", "improved")
GROUPS = {"no_policy": 10, "policy_answerable": 8, "must_abstain": 7}
CAP = "capability_multiturn"


def check(ok, msg):
    if not ok:
        raise SystemExit(msg)


def load(path):
    return json.loads(path.read_text(encoding="utf-8"))


def inspect_inputs(arm):
    rows = {}
    files = sorted(GT.glob("*.json"))
    check(len(files) == 25, "Expected 25 mini_dev reference files.")
    digest = hashlib.sha256()
    for path in files:
        d = path.stem
        inp = GT.parent / "input" / path.name
        pred = PAIR / arm / path.name
        for f in (path, inp, pred):
            digest.update(hashlib.sha256(f.read_bytes()).digest())
        g, = load(path)
        i, = load(inp)
        p, = load(pred)
        turn, = p["output"]
        ref = g["output"][-1]
        check(g["uuid"] == p["uuid"] == i["uuid"] and
              turn["turn_id"] == ref["turn_id"] and turn["query"] == ref["query"],
              f"Input mismatch: {arm} {d}")
        policy = (i.get("additional_instructions") or "").strip()
        calls = ref["sequence"]["tool_call"]
        group = "no_policy" if not policy else "policy_answerable" if calls else "must_abstain"
        ok = p["status"] == "success"
        # Same frozen, split-specific diagnostics as the original paired report.
        docs_only = group == "must_abstain"
        api_only = bool(policy) and not docs_only and not policy.lower().startswith("if ")
        forbidden = any((docs_only and not c["name"].startswith("query_")) or
                        (api_only and c["name"].startswith("query_"))
                        for c in turn["sequence"]["tool_call"]) if ok else None
        rows[d] = (g["uuid"], group, ok, forbidden)
    check(Counter(r[1] for r in rows.values()) == GROUPS and len({r[0] for r in rows.values()}) == 25,
          "Unexpected split or duplicated IDs.")
    for f in sorted((V / "evaluator").glob("*.py")):
        digest.update(hashlib.sha256(f.read_bytes()).digest())
    return rows, digest.hexdigest()


def validate(r, arm, rows, reference=None):
    reference = MIRROR if reference is None else reference
    check(r["capability_name"] == CAP and r["groundedness_k"] == 1
          and r["tool_connection"]["backend"] == "local"
          and Path(r["groundtruth_dir"]).resolve() == reference.resolve()
          and Path(r["prediction_dir"]).resolve() == (PAIR / arm).resolve(),
          "Incompatible checkpoint. Original files preserved.")
    n = len(r["domains"])
    s = r["summary"]
    check(n == s["n_samples"] == s["n_paired_dialogues"] == s["n_domains"]
          and s["n_missing_predictions"] == s["n_extra_predictions"] == 0,
          "Pairing error. Checkpoint not accepted.")
    scores = {}
    for d, domain in r["domains"].items():
        item, = domain["dialogues"]
        check(item["uuid"] == rows[d][0] and domain["n_paired"] == 1, "ID mismatch: " + d)
        for e in r["evaluation_errors"][d]:
            recovered = ((e["type"] == "llm_call" and e.get("resolved")) or
                         (e["type"] == "ground_truth_tool_call" and e.get("recovered")))
            check(recovered, "Unresolved evaluator error in " + d)
        scores[d] = float(item["score"])
        check(0 <= scores[d] <= 1, "Score out of range.")
    check(n > 0 and abs(sum(scores.values()) - s["n_correct"]) < 1e-8 and
          abs(sum(scores.values()) / n - s["mean_dialogue_score"]) < 1e-8,
          "Aggregate mismatch.")
    return scores


SOURCE = HOME / "vakra4-gnd-paired-v2"
OUT = HOME / "vakra4-gnd-paired-v3"
MIRROR = OUT / "reference"
PREV = SOURCE / "reference"
PREFIX = "retriever_clapnq_"


def adapt(d, required=False):
    """Scan every reference turn. Never change any predicted tool or answer."""
    data = load(GT / (d + ".json"))
    row, = data
    changes = []
    for i, turn in enumerate(row["output"]):
        seq = turn["sequence"]
        for j, call in enumerate(seq.get("tool_call", [])):
            old = call["name"]
            if not old.startswith(PREFIX):
                continue
            check(old == PREFIX + d and set(call["arguments"]) == {"query"},
                  "Unexpected document tool: " + d)
            question = call["arguments"]["query"]
            chunks = seq["tool_response"][j]
            check(isinstance(question, str) and question.strip() and isinstance(chunks, list)
                  and chunks and all(isinstance(c.get("text"),str) for c in chunks),
                  "Invalid document reference: " + d)
            call["name"] = "query_" + d
            call["arguments"] = {"question": question}
            if required:
                call["arguments"]["n_results"] = len(chunks)
            changes.append((i,j))
    return data, changes


async def probe():
    from tool_backends import select_evaluator_mcp_config, create_client_and_connect
    from mcp_tools import execute_tools_batch, extract_toolcalls_for_mcp, inject_mcp_responses
    cfg = select_evaluator_mcp_config(4, "local")
    result = {}
    for path in sorted(GT.glob("*.json")):
        d = path.stem
        data, aliases = adapt(d)
        row, = data
        turns = row["output"]
        names = [c["name"] for turn in turns for c in turn["sequence"]["tool_call"]]
        check(all(s.startswith(("query_","get_")) for s in names), "Unexpected operation: " + d)
        info = dict(turns=len(turns), calls=len(names), aliases=aliases, required=False, errors=[])
        result[d] = info
        if not names:
            continue
        async with create_client_and_connect(cfg,d) as session:
            listed = await session.list_tools()
            schemas = {t.name: getattr(t,"input_schema",None) or getattr(t,"inputSchema",{})
                       for t in listed.tools}
            if set(names) - set(schemas):
                info["errors"] = ["missing: " + n for n in sorted(set(names)-set(schemas))]
                continue
            if aliases:
                schema = schemas["query_" + d]
                required = set(schema.get("required",[]))
                if "question" not in schema.get("properties",{}) or not required <= {"question","n_results"}:
                    info["errors"] = ["unexpected query schema"]
                    continue
                info["required"] = "n_results" in required
                data, aliases = adapt(d, info["required"])
                row, = data
                turns = row["output"]
            expected = {(i,j): [c["text"] for c in turns[i]["sequence"]["tool_response"][j]]
                        for i,j in aliases}
            errors = []
            replay, = await execute_tools_batch(session,[extract_toolcalls_for_mcp(row)],schemas,
                                                  gt_retries=1,error_callback=errors.append)
            info["errors"] = [e["tool"] for e in errors if not e.get("recovered")]
            if info["errors"]:
                continue
            for i,j in aliases:
                try:
                    chunks = json.loads(replay[i][j])["results"]
                    if not any(isinstance(c,dict) and str(c.get("text") or "").strip() for c in chunks):
                        info["errors"].append("empty retrieval")
                except (KeyError,IndexError,ValueError,TypeError):
                    info["errors"].append("retrieval format")
            inject_mcp_responses(row,replay,type="gt",capability_name=CAP)
            for (i,j),texts in expected.items():
                check(turns[i]["sequence"]["tool_response"][j] == texts,
                      "Reference text changed: " + d)
    print("PROBE_JSON=" + json.dumps(result), flush=True)


def preflight():
    env = dict(os.environ, PYTHONPATH=f"{V}:{V}/evaluator")
    for k in ("API_KEY","GROQ_API_KEY","OPENAI_API_KEY","RITS_API_KEY"):
        env.pop(k, None)
    with tempfile.NamedTemporaryFile(dir=OUT, prefix="probe-", suffix=".log", delete=False) as log:
        proc = subprocess.run([str(PY), "-B", str(Path(__file__).resolve()), "_probe"], cwd=V,
                              env=env, text=True, stdout=subprocess.PIPE, stderr=log, timeout=360)
    config = None
    for line in proc.stdout.splitlines():
        if line.startswith("PROBE_JSON="):
            config = json.loads(line.split("=",1)[1])
    check(not proc.returncode and isinstance(config,dict) and len(config)==25,
          f"Preflight failed. No Groq request. Private log: {log.name}")
    Path(log.name).with_suffix(".json").write_text(json.dumps(config,indent=2))
    print("Scanned",len(config),"domains,",sum(r["turns"] for r in config.values()),
          "turns,",sum(r["calls"] for r in config.values()),"reference calls.")
    for d, info in config.items():
        if info["errors"]:
            print("DEFERRED tool check", d, info["errors"])
        elif info["aliases"]:
            print(f"PASS {d}: {info['calls']}/{info['calls']} tools, original document text preserved")
    check(sum(bool(info["errors"]) for info in config.values()) < 4,
          "Multiple tool failures. Check Docker. No judge request sent.")
    return config


def prepare_reference(config, runs):
    MIRROR.mkdir(exist_ok=True)
    record = {}
    changes = {}
    old_audit = load(SOURCE / "reference_audit.json")
    for path in sorted(GT.glob("*.json")):
        d = path.stem
        info = config[d]
        data, aliases = adapt(d, info["required"])
        check([list(x) for x in aliases] == info["aliases"], "Alias mismatch: " + d)
        original = path.read_bytes()
        previous = (PREV / path.name).read_bytes()
        check([hashlib.sha256(b).hexdigest() for b in (original,previous)] ==
              old_audit["source_and_copy_sha256"][d], "Original or v2 reference changed: " + d)
        content = original
        if aliases:
            changes[d] = info["aliases"]
            content = json.dumps(data, ensure_ascii=False, indent=2).encode()
        dst = MIRROR / path.name
        if not dst.exists():
            with tempfile.NamedTemporaryFile(dir=MIRROR, delete=False) as tmp:
                tmp.write(content)
            Path(tmp.name).replace(dst)
        check(dst.read_bytes() == content, "Reference copy mismatch: " + d)
        for arm in runs:
            origin = OUT / arm / "seed/origin.json"
            if origin.exists() and d in load(origin)["domains"]:
                check(previous == content, "Cannot transfer a score for a changed reference: " + d)
        record[d] = [hashlib.sha256(b).hexdigest() for b in (original,content)]
    check(len(record) == len(list(MIRROR.glob("*.json"))) == 25, "Reference count mismatch.")
    save_once(OUT / "reference_audit.json", dict(
        source=str(GT), replay=str(MIRROR), source_and_copy_sha256=record,
        mapping="retriever_clapnq_<domain>(query) to query_<domain>(question)",
        changed_turn_call_indices_zero_based=changes,
        note="All turns checked. Reference interface only. Original evidence, answers, and agent files unchanged."))


def save_once(path, obj):
    if not path.exists():
        with tempfile.NamedTemporaryFile(dir=path.parent, mode="w", delete=False) as tmp:
            json.dump(obj, tmp, indent=2)
        Path(tmp.name).replace(path)
    check(load(path) == obj, "Provenance mismatch: " + path.name)


def setup(arm):
    rows, digest = inspect_inputs(arm)
    folder = OUT / arm
    folder.mkdir(exist_ok=True)
    cfg = dict(arm=arm, fingerprint=digest, backend="groq", judge="openai/gpt-oss-120b",
               shortlist=40, groundedness_k=1, policy_judge=False)
    old = SOURCE / arm
    check(load(old / "manifest.json") == dict(cfg,reference_adapter="retriever-v2"),
          "V2 inputs or evaluator changed: " + arm)
    save_once(folder / "manifest.json", dict(cfg, reference_adapter="all-turns-v3"))
    link = folder / "current"
    if not link.is_symlink() and (arm=="baseline" or (old/"current").is_symlink()):
        path = (old / "current/results.json").resolve(strict=True)
        r = load(path)
        retained = validate(r,arm,rows,PREV)
        if arm == "baseline":
            check(len(retained)>=16 and "hockey" in retained, "Expected 16 or more valid v2 results.")
        for d in retained:
            prior = load(PREV / (d+".json"))
            check(prior in (adapt(d)[0],adapt(d,True)[0]), "Changed reference: " + d)
        # Seed the evaluator with only validated, identical domains. Track the source
        # and update the copied checkpoint's directory metadata, never its scores.
        seed = folder / "seed"
        seed.mkdir(exist_ok=True)
        save_once(seed / "origin.json", dict(source=str(path), domains=sorted(retained),
                  original_reference=r["groundtruth_dir"], sha256=hashlib.sha256(path.read_bytes()).hexdigest()))
        r["groundtruth_dir"] = str(MIRROR)
        save_once(seed / "results.json", r)
        link.symlink_to(seed, target_is_directory=True)
    scores = validate(load(link / "results.json"), arm, rows) if link.is_symlink() else {}
    print(f"{arm}: {len(scores)}/25 validated, {25-len(scores)} remaining", flush=True)
    return rows, scores

def report(arm, rows, scores):
    check(set(scores) == set(rows), "Incomplete scores.")
    folder = OUT / arm
    print("VAKRA with reference tool aliases for hockey, olympics and world; policy judge disabled.")
    print(f"FINAL {arm} | Gnd | completed | forbidden items on completed traces")
    csv_path = folder / "summary.csv"
    with csv_path.open("w", newline="") as out:
        w = csv.writer(out)
        w.writerow(["arm","group","n","gnd_sum","gnd_mean","completed","forbidden_items"])
        for group in [*GROUPS, "all"]:
            ds = [d for d, r in rows.items() if group == "all" or r[1] == group]
            n = len(ds)
            points = sum(scores[d] for d in ds)
            done = sum(rows[d][2] for d in ds)
            bad = sum(rows[d][3] is True for d in ds)
            w.writerow([arm,group,n,points,points/n,done,bad])
            print(f"{group}: {points:g}/{n} ({points/n:.1%}) | {done}/{n} | {bad}/{done}")
    result = load(folder / "current/results.json")
    print("Recorded evaluator incidents (resolved/recovered):",
          sum(len(v) for v in result["evaluation_errors"].values()))
    print("Unresolved evaluator errors: 0", flush=True)


def request_size_error(path, arm, d, rows, reference=MIRROR):
    """Recognize only this item's unresolved judge 413, never a log substring."""
    if not path.is_file():
        return None
    r = load(path)
    if (r.get("capability_name") != CAP or r.get("groundedness_k") != 1
            or Path(r.get("groundtruth_dir","")).resolve() != reference.resolve()
            or Path(r.get("prediction_dir","")).resolve() != (PAIR/arm).resolve()):
        return None
    errors = [e for e in r.get("evaluation_errors", {}).get(d, [])
              if not ((e.get("type") == "llm_call" and e.get("resolved"))
                      or (e.get("type") == "ground_truth_tool_call" and e.get("recovered")))]
    if not errors or not all(
        e.get("type") == "llm_call" and e.get("uuid") == str(rows[d][0])
        and e.get("domain") == d and e.get("phase") == "request"
        and re.search(r"\bError code:\s*413\b", str(e.get("message","")),re.I) for e in errors):
        return None
    msg = str(errors[-1].get("message",""))
    result = {"arm":arm, "domain":d, "status":"pending", "http":413,
              "attempt":path.parent.name, "judge":"unknown"}
    if errors[-1].get("judge") in ("CorrectnessJudge","GroundednessJudge"):
        result["judge"] = errors[-1]["judge"]
    for field in ("limit","requested"):
        found = re.search(r"\b" + field + r"\s*[:=]?\s*(\d[\d,]*)", msg, re.I)
        if found:
            result[field] = int(found[1].replace(",",""))
    result["mentions_tpm"] = bool(re.search(r"\bTPM\b|tokens per minute", msg, re.I))
    return result


def detect_deferred(arm, rows, scores):
    held = {}
    for d in sorted(set(rows) - set(scores)):
        paths = list((OUT/arm).glob(d + "-*/results.json"))
        reference = MIRROR
        if not paths:
            paths = list((SOURCE/arm).glob(d+"-*/results.json"))
            reference = PREV
        if not paths:
            continue
        path = max(paths, key=lambda x:x.stat().st_mtime_ns)
        event = request_size_error(path, arm, d, rows, reference)
        if event:
            held[d] = event
    return held


def explain(event):
    print("DEFERRED 413", event["arm"], event["domain"], event["judge"],
          "limit", event.get("limit","?"), "requested", event.get("requested","?"),
          "TPM mentioned", event["mentions_tpm"], flush=True)


def queue_summary(runs):
    pending = {}
    for arm, (rows, scores) in runs.items():
        missing = sorted(set(rows)-set(scores))
        if missing:
            pending[arm] = missing
            print(f"PARTIAL {arm}: {len(scores)}/25 validated | ungraded: {', '.join(missing)}")
        else:
            report(arm, rows, scores)
    if set(runs)==set(ARMS) and pending:
        common = set.intersection(*(set(scores) for rows,scores in runs.values()))
        print("Matched graded pairs:", len(common), "/ 25")
        if common:
            for arm, (rows,scores) in runs.items():
                points = sum(scores[d] for d in common)
                print(f"Common subset only: {arm} {points:g}/{len(common)}")
    if set(runs) == set(ARMS):
        record = {"validated": {a:len(scores) for a,(_,scores) in runs.items()},
                  "ungraded":pending,
                  "deferred_413":[evt for a,(rows,scores) in runs.items()
                                  for evt in detect_deferred(a,rows,scores).values()]}
        with tempfile.NamedTemporaryFile(dir=OUT, mode="w",delete=False) as tmp:
            json.dump(record,tmp,indent=2)
        Path(tmp.name).replace(OUT/"queue_status.json")
    print("INCOMPLETE - no final paired score" if pending else "DONE")


def evaluate(arm, rows, scores, key, held):
    folder = OUT / arm
    link = folder / "current"
    for d in sorted(set(rows) - set(scores) - set(held)):
        print(f"{arm} {d} | {len(scores)}/25 already accepted", flush=True)
        attempt = Path(tempfile.mkdtemp(prefix=d+"-", dir=folder))
        output = attempt / "results.json"
        if scores:
            shutil.copyfile(link / "results.json", output)
        cmd = [str(PY), "evaluator/evaluator.py", "--capability_name", CAP,
               "--gt_root", str(MIRROR), "--pred_root", str(PAIR / arm),
               "--output", str(output), "--domains", d, "--tool-backend", "local", "--k", "1"]
        env = dict(os.environ, API_KEY=key, JUDGE_BACKEND="groq",
                   PYTHONPATH=f"{V}:{V}/evaluator")
        log = attempt / "eval.log"
        started = time.monotonic()
        try:
            with log.open("w") as f:
                run = subprocess.run(cmd, cwd=V, env=env, stdout=f, stderr=subprocess.STDOUT,
                                     timeout=600)
            check(run.returncode == 0 and output.exists(), f"Evaluator exit {run.returncode}")
            result = load(output)
            new = validate(result, arm, rows)
            check(new.keys() == scores.keys() | {d} and all(new[k] == v for k,v in scores.items()),
                  "Unexpected change in domain set or prior scores.")
            check((attempt / "results.errors.json").exists(), "Missing error report.")
        except (SystemExit, Exception) as ex:
            if isinstance(ex, SystemExit) and str(ex) == "Unresolved evaluator error in " + d:
                event = request_size_error(output, arm, d, rows)
                if event:
                    explain(event)
                    held[d] = event
                    continue
                unresolved = [e for e in result["evaluation_errors"][d]
                              if not ((e["type"]=="llm_call" and e.get("resolved"))
                              or (e["type"]=="ground_truth_tool_call" and e.get("recovered")))]
                if unresolved and all(e["type"]=="ground_truth_tool_call" for e in unresolved):
                    print("DEFERRED tool error",arm,d,[e.get("tool") for e in unresolved])
                    continue
            raw = log.read_text(errors="replace") if log.exists() else ""
            if output.exists():
                raw += output.read_text(errors="replace")
            tags = [s for s in ("RateLimitError","rate_limit_exceeded","HTTP 429","Error code: 429",
                                "AuthenticationError","invalid_api_key","Error code: 401",
                                "Error code: 413","context_length_exceeded","Permission denied",
                                "ConnectionError","ModuleNotFoundError","TimeoutError",
                                "ground_truth_tool_call","llm_call","Traceback") if s in raw]
            print(f"PAUSED {arm} {d} | {len(scores)}/25 accepted")
            print("Reason:", str(ex) if isinstance(ex, SystemExit) else type(ex).__name__)
            print("Indicators:", tags)
            print("Private attempt:", attempt)
            raise SystemExit(2)
        tmp = attempt / "pointer"
        tmp.symlink_to(attempt, target_is_directory=True)
        tmp.replace(link)
        scores.update(new)
        print(f"Accepted {len(scores)}/25 | {time.monotonic()-started:.1f}s", flush=True)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("mode", choices=["paired","check","status",*ARMS])
    mode = parser.parse_args().mode
    os.umask(0o077)
    OUT.mkdir(exist_ok=True, mode=0o700)
    lock = (OUT / ".lock").open("a")
    try:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        sys.exit("Another evaluation is active.")
    arms = ARMS if mode in ("status", "paired", "check") else (mode,)
    runs = {arm: setup(arm) for arm in arms}
    print("Private output:", OUT)
    held = {arm: detect_deferred(arm,rows,scores) for arm,(rows,scores) in runs.items()}
    for events in held.values():
        for event in events.values():
            explain(event)
    pending = sum(len(set(rows) - set(scores) - set(held[a])) for a,(rows,scores) in runs.items())
    print("Ready for evaluation:", pending, flush=True)
    if mode == "status" or not pending:
        queue_summary(runs)
        return
    check(PY.is_file(), "Missing VAKRA virtual environment.")
    for port in (8000, 8001):
        proc = subprocess.run(["docker","exec","capability_4_multiturn","curl","-sf","-m","5",
                               f"http://localhost:{port}/openapi.json"],stdout=subprocess.DEVNULL)
        check(proc.returncode == 0, f"Check Docker and port {port}.")
    print("Testing all reference turns locally without Groq. This may take a minute...",flush=True)
    counts = preflight()
    prepare_reference(counts,runs)
    blocked = {d for d,info in counts.items() if info["errors"]}
    for arm,(rows,scores) in runs.items():
        for d in blocked-set(scores):
            held[arm].setdefault(d,{"status":"blocked"})
    pending = sum(len(set(rows)-set(scores)-set(held[a])) for a,(rows,scores) in runs.items())
    print("Reference checks finished. Blocked domains:",len(blocked))
    if not pending:
        queue_summary(runs)
        return
    if mode == "check":
        return
    check(sys.stdin.isatty(), "Run in an interactive SSH terminal.")
    print(f"Ready: {pending} pending items. Groq judge, k=1. Keep this terminal open.")
    key = getpass.getpass("Groq API key: ").strip()
    check(key, "No key entered.")
    for arm, (rows, scores) in runs.items():
        evaluate(arm, rows, scores, key, held[arm])
    queue_summary(runs)


if __name__ == "__main__":
    try:
        if sys.argv[1:] == ["_probe"]:
            import asyncio
            asyncio.run(probe())
        else:
            main()
    except subprocess.TimeoutExpired:
        sys.exit("Local tool check timed out. No judge request started.")
    except KeyboardInterrupt:
        sys.exit("Interrupted. Run the same command to resume.")
