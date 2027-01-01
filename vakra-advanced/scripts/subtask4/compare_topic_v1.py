"""Offline diagnostic report for the frozen capability 4 K=40 mini_dev experiment.

Read the retained results only. Never feed these labels into the agent.
No network access, model, credentials or Docker required. Python 3.10+.
"""
import csv
import hashlib
import json
import os
from pathlib import Path
import re
import tempfile

HOME = Path.home()
BASE = HOME / "vakra4-k40-paired-v1"
TOPIC = HOME / "vakra4-k40-topic-v1"
ROOT = Path(os.environ.get("VAKRA_ADVANCED", "~/LLM-Project/vakra-advanced")).expanduser()
SPLIT = ROOT / "data/splits/mini_dev/capability_4_multiturn"
ARMS = {"Baseline": BASE/"baseline", "Full": BASE/"improved", "Topic": TOPIC/"topic_v1"}


def require(ok, msg):
    if not ok:
        raise SystemExit(msg)


def read(path):
    require(path.is_file(), f"Missing file: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def refusal(text):
    return re.sub("[^a-z]", "", str(text).lower()) in {"icannotanswer","icantanswer"}


def signature(calls):
    result = []
    for c in calls:
        name = c["name"]
        if name.startswith("retriever_clapnq_"):
            name = "query_" + name.removeprefix("retriever_clapnq_")
        args = {} if name.startswith("query_") else {
            k: str(v) for k,v in c["arguments"].items()}
        result.append((name,args))
    return result


def inspect(domain, uid):
    f = domain+".json"
    inp, = read(SPLIT/"input"/f)
    gold, = read(SPLIT/"output"/f)
    last = inp["dialogue"]["turns"][-1]
    ref, = [v for v in gold["output"] if v["turn_id"] == last["turn_id"]]
    require(uid == inp["uuid"] == gold["uuid"] and ref["query"] == last["query"],
            "Reference mismatch: "+domain)
    expected = signature(ref["sequence"]["tool_call"])
    policy = (inp.get("additional_instructions") or "").strip().lower()
    must = bool(policy and not expected)
    require(not must or refusal(ref["answer"]), "Check refusal reference: "+domain)
    # This audited mapping applies only to the 25 pinned IDs, independent of the model's rule.
    rule = "DOCS" if must else "BOTH" if not policy or policy.startswith("if ") else "API"
    records = {}
    for arm, folder in ARMS.items():
        row, = read(folder/f)
        pred, = row["output"]
        require(row["uuid"] == uid and pred["query"] == last["query"]
                and pred["turn_id"] == last["turn_id"], "Unpaired record: "+arm+" "+domain)
        ok = row["status"] == "success"
        err = str(row.get("error") or "").lower()
        reason = "success" if ok else "timeout" if "timed out" in err else (
            "context" if "context length" in err else "error")
        actual = signature(pred["sequence"]["tool_call"]) if ok else []
        names = [name for name, _ in actual]
        denied = sum((rule == "DOCS" and not n.startswith("query_")) or
                     (rule == "API" and n.startswith("query_")) for n in names)
        declined = ok and refusal(pred["answer"])
        records[arm] = dict(arm=arm, domain=domain, status=reason, must=must,
            rule=row.get("decision",{}).get("rule",""), expected=rule,
            seconds=round(row["duration_s"],2), completed=ok,
            forbidden=bool(denied) if ok else None, refused=declined,
            required=declined and must, unnecessary=declined and not must,
            strict=declined and must and not actual, calls=len(actual) if ok else None,
            ordered=ok and names==[name for name,_ in expected], exact=ok and actual==expected)
    return records


def write(path, rows):
    with path.open("x", encoding="utf-8", newline="") as stream:
        writer=csv.DictWriter(stream,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)


def main():
    config = read(BASE/"config.json")
    new = read(TOPIC/"config.json")
    ids = config["ids"]
    require(all(new.get(k)==v for k,v in config.items()) and new.get("arm")=="topic_v1"
            and config["top_k"]==40 and config["split"]=="mini_dev"
            and len(ids)==len(set(ids.values()))==25, "Configuration mismatch")
    digest = hashlib.sha256()
    for path in sorted((SPLIT/"input").glob("*.json")):
        digest.update(path.name.encode())
        digest.update(path.read_bytes())
    require(digest.hexdigest()==config["input_sha256"]==
            "961faa8b849609e64ae97b91148c60e8ff0258b659b8673d05d44203589a5cb5",
            "Wrong mini_dev inputs")
    pairs = {d:inspect(d,u) for d,u in sorted(ids.items())}
    require(sum(p["Topic"]["must"] for p in pairs.values())==7,"Group mismatch")
    print("Matched 25/25 IDs and final turns across all three versions.")
    cases, totals = [], []
    for arm in ARMS:
        rows=[p[arm] for p in pairs.values()]
        cases.extend(rows)
        metrics={k:sum(bool(r[k]) for r in rows) for k in (
            "completed","forbidden","required","strict","unnecessary","ordered","exact")}
        totals.append(dict(arm=arm,**metrics,agent_minutes=round(sum(r["seconds"] for r in rows)/60,2)))
        print(arm, metrics)
    def domains(key):
        return [d for d,p in pairs.items() if p["Topic"][key]]
    print("Topic failures:",{d:p["Topic"]["status"] for d,p in pairs.items() if not p["Topic"]["completed"]})
    for key in ("forbidden","required","unnecessary"):
        print("Topic",key,domains(key))
    both=[p for p in pairs.values() if p["Full"]["completed"] and p["Topic"]["completed"]]
    print("Full and Topic both completed:",len(both))
    for k in ("forbidden","required","unnecessary"):
        print(k,"on common completions, Full -> Topic:",
              sum(p["Full"][k] for p in both),"->",sum(p["Topic"][k] for p in both))
    for d,p in pairs.items():
        a,b=p["Full"],p["Topic"]
        if a["rule"]!=b["rule"]:
            print(d,a["rule"],"->",b["rule"],b["status"],"calls",b["calls"],"refused",b["refused"])
    print("Forbidden attempts are observable only on completed items. Refusals use the canonical phrase.")
    print("Tool-path diagnostics only. Official answer evaluation is separate.")
    dest=Path(tempfile.mkdtemp(prefix="vakra4-topic-comparison-",dir=HOME))
    write(dest/"cases.csv",cases)
    write(dest/"summary.csv",totals)
    print("Saved:",dest)


if __name__=="__main__":
    main()
