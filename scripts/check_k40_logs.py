"""Recompute the public K=40 diagnostic tables. No dependencies or network."""
from collections import Counter
import csv
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "vakra-advanced/results/subtask4"
DATA = OUT / "k40_experiments"
ARMS = ("Baseline", "A", "B", "C", "Full", "Topic", "V1", "V2")


def read(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def require(ok, msg):
    if not ok:
        raise ValueError(msg)


def flag(row, key):
    value = row[key]
    require(value in ("0","1"), key)
    return int(value)


def main():
    ids = {x["domain"]: x for x in read(ROOT / "data/mini_dev/subtask4.csv")}
    require(len(ids)==len({x["uuid"] for x in ids.values()})==25,"ID counts")
    cases = read(DATA/"cases.csv")
    table = {(r["version"],r["domain"]):r for r in cases}
    require(len(table)==len(cases)==200 and set(table)=={(a,d) for a in ARMS for d in ids},"Panel")
    summaries = read(DATA/"summary.csv")
    require(len(summaries)==8 and {r["version"] for r in summaries}==set(ARMS),"Arm set")
    for s in summaries:
        arm=s["version"]
        rows=[table[arm,d] for d in ids]
        for r in rows:
            d=r["domain"]
            req=ids[d]["group"]=="must_abstain"
            require(r["uuid"]==ids[d]["uuid"] and flag(r,"must_refuse")==req,d)
            require(r["origin"]==("reconstructed" if arm=="B" else "run"), "Origin")
            ok=r["status"]=="success"
            refused=r["response_type"]=="refusal"
            require(r["response_type"] in (("answer","refusal") if ok else (r["status"],)),d)
            require(flag(r,"required_refusal")==int(req and refused),d)
            require(flag(r,"unnecessary_refusal")==int(not req and refused),d)
            require(flag(r,"strict_refusal")==int(req and refused and r["calls"]=="0"),d)
            require(flag(r,"path_match")<=flag(r,"ordered_match")<=int(ok),d)
            if ok:
                names=r["tool_names"].split(" / ") if r["tool_names"] else []
                require(len(names)==int(r["calls"]),d)
                require(flag(r,"forbidden_item") in (0,1), d)
            else:
                require(not r["forbidden_item"] and not r["calls"],"Unobserved trace")
        require(int(s["n"])==25 and int(s["completed"])==sum(r["status"]=="success" for r in rows),arm)
        for k in ("forbidden_item","required_refusal","unnecessary_refusal","strict_refusal","ordered_match","path_match"):
            require(int(s[k])==sum(int(r[k] or 0) for r in rows),arm+" "+k)
        if arm=="B":
            require(not s["agent_min"] and all(not r["seconds"] for r in rows),"Inherited times")
            for r in rows:
                require(all(r[k]==table["Full",r["domain"]][k] for k in ("tool_names","status","path_match")),"B")
        else:
            require(abs(float(s["agent_min"])-sum(float(r["seconds"]) for r in rows)/60)<0.0051,arm+" time")
    for original in read(OUT/"k40/cases.csv"):
        key=("Full" if original["arm"]=="improved" else "Baseline",original["domain"])
        r=table[key]
        for old,new in (("uuid","uuid"),("exact_calls","path_match"),("ordered_names","ordered_match"),
                ("forbidden_item","forbidden_item"),("refused_answerable","unnecessary_refusal")):
            require(original[old]==r[new],str(key)+" "+old)
    pairs=read(DATA/"topic_vs_v2.csv")
    require(len(pairs)==25 and {r["domain"] for r in pairs}==set(ids),"Pairs")
    for r in pairs:
        d=r["domain"]
        for a in ("Topic","V1","V2"):
            require(r[a.lower()]==table[a,d]["response_type"],d)
        require(r["topic"]==r["v2"],"Decision changed")
        if flag(r,"both_completed"):
            require(table["Topic",d]["tool_names"]==table["V2",d]["tool_names"],"Names")
            require(flag(r,"same_calls_and_values")==1,"Call equality flag")
            require(flag(r,"same_answer_text")==int(d!="ice_hockey_draft"),"Text equality flag")
        else:
            require(not r["same_calls_and_values"] and not r["same_answer_text"],"Missing flag")
    require(sum(flag(r,"both_completed") for r in pairs)==22,"Common items")
    for v,n in (("V1",20),("V2",9)):
        started=[r for r in cases if r["version"]==v and r["retry_started"]=="1"]
        require(len(started)==n and all(r["retry_finished"]=="1" and r["retry_calls"]=="0" for r in started),v)
        print(v, n, "finished retries with zero additional recorded calls")
    checks=read(DATA/"rechecks.csv")
    require(Counter(x["domain"] for x in checks)==Counter({d:int(table["V2",d]["rechecks"]) for d in ids}),"Rechecks")
    require(Counter(x["stage"] for x in checks)=={"first":11,"second":1},"Stages")
    require(all(x["effective"]=="supported" and x["initial_shape"]=="starts_supported" for x in checks),"Shapes")
    print("Verified 200 records, 8 summaries, 25 paired flags and 12 format rechecks.")
    print("Text and argument equality rely on the exported flags. No answer judging.")


if __name__=="__main__":
    main()
