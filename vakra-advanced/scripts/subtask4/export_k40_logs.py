#!/usr/bin/env python3
"""Offline K=40 mini_dev export. Run beside compare_topic_v1.py on the original VM.
Writes one new ZIP at home. No model, network, GPU, Docker, credentials or Git needed.
Only aggregate diagnostics, fixed labels, public IDs, and tool names are exported.
"""
import csv
from collections import Counter
import hashlib
import io
import json
import math
import os
from pathlib import Path
import re
import sys
import zipfile

sys.dont_write_bytecode=True
sys.path.insert(0,str(Path(__file__).resolve().parent))
import compare_topic_v1 as score

HOME=Path.home()
BASE=score.BASE
AC=HOME/"vakra4-k40-ac-v1"
V1=HOME/"vakra4-k40-retry-v1"
V2=HOME/"vakra4-k40-retry-v2"
LABELS=set("supported insufficient disabled outside_shortlist no_evidence no_allowed_tools unknown unparsed agent_refusal BOTH DOCS API UNKNOWN ORIGINAL first second".split())
read,require=score.read,score.require


def label(s):
    if not s:
        return ""
    return s if s in LABELS else "other"


def tools(seq):
    # Exclude argument values, result bodies, error details and free-form text.
    names=[]
    for call in seq:
        n=call["name"]
        names.append(n if re.fullmatch(r"[a-zA-Z_][a-zA-Z0-9._-]{0,110}",n) and
                     not re.search("token|secret|password|api_key|^sk-",n,re.I) else "redacted")
    return " / ".join(names)


def number(n):
    if n is None:
        return ""
    require(type(n) in (float,int,bool) and math.isfinite(n) and n>=0,"Unexpected numeric field")
    return int(n) if isinstance(n,bool) else n


def table(rows):
    buf=io.StringIO(newline="")
    writer=csv.DictWriter(buf,fieldnames=rows[0].keys())
    writer.writeheader()
    writer.writerows(rows)
    return buf.getvalue()


def state(r):
    if not r["completed"]:
        return r["status"]
    return "refusal" if r["refused"] else "answer"


def describe(raw):
    t=str(raw or "").strip().strip("`").strip().upper()
    if not t:
        return "empty"
    if re.match(r"^SUPPORTED\b",t):
        return "starts_supported"
    if re.match(r"^INSUFFICIENT\b",t):
        return "starts_insufficient"
    return "other"


def main():
    os.umask(0o077)
    cfg=read(BASE/"config.json")
    ids=cfg["ids"]
    require(cfg["model"]=="Qwen/Qwen2.5-7B-Instruct-AWQ" and cfg["split"]=="mini_dev"
            and cfg["top_k"]==40 and cfg["temperature"]==0 and cfg["agent_timeout_s"]==300
            and len(ids)==len(set(ids.values()))==25, "Expected shared K=40 configuration")
    h=hashlib.sha256()
    for f in sorted((score.SPLIT/"input").glob("*.json")):
        h.update(f.name.encode())
        h.update(f.read_bytes())
    require(h.hexdigest()==cfg["input_sha256"]=="961faa8b849609e64ae97b91148c60e8ff0258b659b8673d05d44203589a5cb5",
            "Input fingerprint mismatch")
    for folder in (AC,score.TOPIC,V1,V2):
        test=read(folder/"config.json")
        require(all(test.get(k)==v for k,v in cfg.items()),"Different setup: "+folder.name)
    candidates=[f for f in BASE.glob("ablation-B-*") if f.is_dir()]
    require(len(candidates)==1,"Expected one saved reconstruction for B, found "+str(len(candidates)))
    score.ARMS.clear()
    score.ARMS.update(Baseline=BASE/"baseline",A=AC/"A",B=candidates[0],C=AC/"C",
                      Full=BASE/"improved",Topic=score.TOPIC/"topic_v1",V1=V1/"retry_v1",V2=V2/"retry_v2")
    for arm,folder in score.ARMS.items():
        missing=[d for d in ids if not (folder/(d+".json")).is_file()]
        require(not missing,arm+" missing retained items: "+str(len(missing)))
    cases,changes,rechecks=[],[],[]
    for d,uid in sorted(ids.items()):
        require(re.fullmatch(r"[a-z][a-z0-9_]*",d) and re.fullmatch(r"[a-f0-9]{12}-[a-f0-9]{12}",uid),
                "Unexpected identifier")
        pair=score.inspect(d,uid)
        saved={}
        for arm,folder in score.ARMS.items():
            row,=read(folder/(d+".json"))
            out,=row["output"]
            saved[arm]=out
            r=pair[arm]
            m=row.get("decision",{})
            ok=r["completed"]
            calls=out["sequence"]["tool_call"] if ok else []
            checks=m.get("judge_v2",[])
            for e in checks:
                if e.get("original")=="unparsed":
                    rechecks.append(dict(domain=d,stage=label(e["stage"]),
                         initial_shape=describe(e.get("raw")),effective=label(e.get("effective"))))
            cases.append(dict(version=arm,domain=d,uuid=uid,origin="reconstructed" if arm=="B" else "run",
                 must_refuse=int(r["must"]),status=r["status"],response_type=state(r),
                 seconds="" if arm=="B" else number(r["seconds"]),rule=label(m.get("rule")),
                 first_check=label(m.get("first_check")),final_check=label(m.get("check")),
                 retry_started=number(m.get("retry_started")),retry_finished=number(m.get("retry_finished")),
                 retry_seconds=number(m.get("retry_seconds")),retry_calls=number(m.get("retry_calls")),
                 rechecks=sum(e.get("original")=="unparsed" for e in checks) if arm=="V2" else "",
                 calls=number(r["calls"]),tool_names=tools(calls),
                 forbidden_item=number(r["forbidden"]),required_refusal=int(r["required"]),
                 unnecessary_refusal=int(r["unnecessary"]),strict_refusal=int(r["strict"]),
                 ordered_match=int(r["ordered"]),path_match=int(r["exact"])))
        require(saved["Full"]["sequence"]["tool_call"]==saved["B"]["sequence"]["tool_call"]
                and pair["Full"]["status"]==pair["B"]["status"],"B reconstruction mismatch: "+d)
        a,b=pair["Topic"],pair["V2"]
        both=a["completed"] and b["completed"]
        old,new=saved["Topic"],saved["V2"]
        changes.append(dict(domain=d,must_refuse=int(a["must"]),topic=state(a),v1=state(pair["V1"]),
                 v2=state(b),both_completed=int(both),
                 same_answer_text=int(str(old["answer"]).strip()==str(new["answer"]).strip()) if both else "",
                 same_calls_and_values=int(old["sequence"]["tool_call"]==new["sequence"]["tool_call"]) if both else "",
                 topic_match=int(a["exact"]),v2_match=int(b["exact"])))
    require(len(cases)==200 and len({(c["version"],c["uuid"]) for c in cases})==200,
            "Expected 200 unique version-ID pairs")
    require(sum(c["must_refuse"] for c in changes)==7,"Reference groups changed")
    summary=[]
    for arm in score.ARMS:
        part=[c for c in cases if c["version"]==arm]
        vals={k:sum(r[k] or 0 for r in part) for k in ("forbidden_item","required_refusal",
            "unnecessary_refusal","strict_refusal","ordered_match","path_match")}
        summary.append(dict(version=arm,n=len(part),completed=sum(r["status"]=="success" for r in part),
            **vals,agent_min="" if arm=="B" else round(sum(x["seconds"] for x in part)/60,2)))
    info="""Subtask 4 | K=40 mini_dev | Qwen/Qwen2.5-7B-Instruct-AWQ | temperature 0 | timeout 300 s
25 matched IDs for each version. The six pilot cases count once within V2.
A restores instructions. B reconstructs the draft before Full verification and inherits Full failures.
B has no independent runtime. C restores instructions and verifies without filtering.
Full also filters. Topic uses the frozen database map. V1 checks arguments and retries once.
V2 rechecks unparsed decisions. Rechecks count events, potentially multiple per item.
Canonical refusals use the normalized refusal phrase. Answer means a completed non-refusal.
Answer text equality trims outer whitespace only. Call equality compares recorded ordered calls
including parameter values. Reference path matching uses normalized document names and API arguments.
Forbidden attempts can be checked only on completed items. Failed path matches count as misses.
Blank fields are unavailable or inapplicable. These are diagnostics, not official answer grades.
No prompts, answer text, parameter values, raw logs, keys or endpoint addresses are exported.
"""
    files={"cases.csv":table(cases),"summary.csv":table(summary),"topic_vs_v2.csv":table(changes),
           "rechecks.csv":table(rechecks) if rechecks else "domain,stage,initial_shape,effective\n",
           "README.txt":info}
    for contents in files.values():
        require(not re.search(r"(?i)trycloudflare|PRIVATE KEY|Bearer |sk-[a-zA-Z0-9]{10}|https?://",contents),
                "Unexpected sensitive pattern. No archive created.")
    target=HOME/"subtask4-k40-logs.zip"
    payload=io.BytesIO()
    with zipfile.ZipFile(payload,"w",zipfile.ZIP_DEFLATED) as z:
        for name,content in files.items():
            z.writestr(name,content)
    with zipfile.ZipFile(payload) as z:
        require(z.testzip() is None,"Archive validation failed")
    if target.exists():
        with zipfile.ZipFile(target) as old:
            require(set(old.namelist())==set(files) and all(old.read(k)==v.encode() for k,v in files.items()),
                    "Existing archive differs. Move the old subtask4-k40-logs.zip before exporting.")
    else:
        with target.open("xb") as f:
            f.write(payload.getvalue())
    print("Validated 200 records, 25 IDs, 8 versions including reconstructed B.")
    print("Topic vs V2 status or refusal changes:",[c["domain"] for c in changes if c["topic"]!=c["v2"]])
    print("Different answer text on common completions:",[c["domain"] for c in changes if c["same_answer_text"]==0])
    print("Different calls or values:",[c["domain"] for c in changes if c["same_calls_and_values"]==0])
    print("V2 rechecks:",dict(Counter(e["effective"] for e in rechecks)))
    print("Saved:",target)


if __name__=="__main__":
    main()
