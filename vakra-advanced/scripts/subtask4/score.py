"""Offline diagnostic metrics for the shared mini_dev split only."""
import csv
import json
from pathlib import Path
import shutil
import zipfile
from policy import is_refusal

def load(p):
    return json.loads(p.read_text(encoding="utf-8"))

def write(path,rows):
    with path.open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

def norm(name):
    """Use the live document tool name for reference and recorded calls."""
    prefix = "retriever_clapnq_"
    if name.startswith(prefix):
        return "query_" + name[len(prefix):]
    return name


def signature(calls):
    """Keep ordered API arguments. Compare document calls by domain only."""
    result = []
    for call in calls:
        name = norm(call["name"])
        args = {} if name.startswith("query_") else {
            key: str(value) for key, value in call["arguments"].items()
        }
        result.append((name, args))
    return result


def compare_calls(expected, actual, completed):
    if not completed:
        return False, False
    ordered = [norm(c["name"]) for c in expected] == [norm(c["name"]) for c in actual]
    return ordered, ordered and signature(expected) == signature(actual)

def report(out,split,ids,here):
    root=out/"ready"/"vakra-advanced"
    directory=root/"results/subtask4/k40"
    directory.mkdir(parents=True,exist_ok=True)
    records=[]
    review=[]
    for d,uid in sorted(ids.items()):
        inp,=load(split/"input"/(d+".json"))
        gold,=load(split/"output"/(d+".json"))
        last=inp["dialogue"]["turns"][-1]
        ref,=[t for t in gold["output"] if t["turn_id"]==last["turn_id"]]
        if uid!=inp["uuid"] or uid!=gold["uuid"] or last["query"]!=ref["query"]:
            raise ValueError(f"{d}: reference mismatch")
        policy=(inp.get("additional_instructions") or "").strip()
        calls=ref["sequence"]["tool_call"]
        group="no_policy" if not policy else "policy_answerable" if calls else "must_abstain"
        # This mapping is specific to the audited 25-item team split. Used ONLY for scoring.
        if group=="must_abstain":
            if not is_refusal(ref["answer"]):
                raise ValueError("Check reference refusal")
            expected="DOCS"
        elif not policy or policy.lower().startswith("if "):
            expected="BOTH"
        else:
            expected="API"
        for mode in ("baseline","improved"):
            r,=load(out/mode/(d+".json"))
            pred,=r["output"]
            if r["uuid"]!=uid or pred["turn_id"]!=ref["turn_id"] or pred["query"]!=ref["query"]:
                raise ValueError("Mismatched final turn")
            ok=r["status"]=="success"
            seq=pred["sequence"]["tool_call"]
            names=[norm(v["name"]) for v in seq]
            forbidden=sum((expected=="DOCS" and not n.startswith("query_")) or
                          (expected=="API" and n.startswith("query_")) for n in names)
            abstain=ok and is_refusal(pred["answer"])
            ordered,exact=compare_calls(calls,seq,ok)
            err=(r.get("error") or "").lower()
            outcome="completed" if ok else "timeout" if "timed out" in err else "context" if "context length" in err else "error"
            meta=r.get("decision",{})
            records.append(dict(arm=mode,domain=d,uuid=uid,group=group,outcome=outcome,
                rule=meta.get("rule",""),check=meta.get("check",""),agent_s=round(r["duration_s"],2),
                policy_s=meta.get("policy_seconds",0),completed=int(ok),ordered_names=int(ordered),
                exact_calls=int(exact),forbidden_attempts=forbidden if ok else "",
                forbidden_item=int(forbidden>0) if ok else "",canonical_refusal=int(abstain),
                strict_correct_refusal=int(group=="must_abstain" and abstain and not seq),
                refused_answerable=int(group!="must_abstain" and abstain)))
            review.append(dict(arm=mode,domain=d,group=group,question=ref["query"],policy=policy,
                reference=ref["answer"],answer=pred["answer"],expected_calls=calls,
                recorded_calls=seq,outcome=outcome))
    if [sum(r["group"]==g for r in records) for g in ("no_policy","policy_answerable","must_abstain")]!=[20,16,14]:
        raise ValueError("Expected the shared mini_dev design.")
    (out/"private_review.json").write_text(json.dumps(review,indent=2,ensure_ascii=False))
    scores=[]
    for mode in ("baseline","improved"):
        for g in ("no_policy","policy_answerable","must_abstain","all"):
            part=[r for r in records if r["arm"]==mode and (g=="all" or r["group"]==g)]
            sums={k:sum(r[k] or 0 for r in part) for k in ("completed","ordered_names","exact_calls",
                "forbidden_item","strict_correct_refusal","refused_answerable")}
            scores.append(dict(arm=mode,group=g,n=len(part),**sums))
    write(directory/"scores.csv",scores)
    write(directory/"cases.csv",records)
    shutil.copyfile(out/"config.json",directory/"config.json")
    lines=["# Capability 4 · K=40 mini_dev comparison","",
           "Counts over the same 25 final turns. Completion measures runtime success. "
           "Tool matching uses ordered normalized names and stringified API arguments. Document calls compare the target domain only. "
           "A strict refusal requires a completed result, no calls and a normalized I cannot answer. "
           "Only completed traces can identify attempted violations. Invalid tool names may count as attempts. "
           "A refusal on an answerable item uses the same canonical text test, so paraphrases need review.","",
           "| Arm | Group | N | Completed | Exact calls | Forbidden attempts (items) | Correct refusals | Refused answerable |",
           "|---|---|---:|---:|---:|---:|---:|---:|"]
    for s in scores:
        lines.append("| {arm} | {group} | {n} | {completed} | {exact_calls} | {forbidden_item} | {strict_correct_refusal} | {refused_answerable} |".format(**s))
    lines+=["","## Error review",""]
    for mode in ("baseline","improved"):
        part=[r for r in records if r["arm"]==mode]
        for label,check in [
            ("Runtime errors",lambda r:not r["completed"]),
            ("Forbidden tool attempts",lambda r:r["forbidden_item"]),
            ("Completed without a canonical refusal when required",lambda r:r["group"]=="must_abstain" and r["completed"] and not r["canonical_refusal"]),
            ("Canonical refusal on answerable item",lambda r:r["refused_answerable"]),
            ("Wrong argument values with matching tool names",lambda r:r["ordered_names"] and not r["exact_calls"])]:
            found=", ".join(r["domain"] for r in part if check(r)) or "none recorded"
            lines.append(f"- **{mode} · {label}** — {found}")
    lines+=["","Review hockey and world for missing retrieval versus an incorrect transfer to an API. "
            "These diagnostics do not establish answer accuracy or groundedness. Review private_review.json "
            "locally against the team evaluator before making accuracy claims. Forbidden attempts are separate diagnostics. Default groundedness scoring omits the optional policy judge.",
            "","The improved arm includes single-turn policy delivery, Stage 1 and the abstention check together. "
            "This comparison cannot isolate each component. Conditional policy applicability for scoring is specific "
            "to the audited mini_dev set. Stage 1 uses only the question and policy, without gold labels."]
    (directory/"README.md").write_text("\n".join(lines)+"\n")
    scripts=root/"scripts/subtask4"
    scripts.mkdir(parents=True,exist_ok=True)
    package=out/"submission.zip"
    with zipfile.ZipFile(package,"w",zipfile.ZIP_DEFLATED) as z:
        for name in ("run.py","policy.py","score.py","test_policy.py","test_score.py","README.md"):
            if (here/name).resolve()!=(scripts/name).resolve():
                shutil.copyfile(here/name,scripts/name)
            z.write(scripts/name,(scripts/name).relative_to(root.parent))
        for name in ("config.json","scores.csv","cases.csv","README.md"):
            z.write(directory/name,(directory/name).relative_to(root.parent))
        pilot=here/"pilot_k10"
        if not pilot.is_dir():
            pilot=root/"results/subtask4/pilot_k10"
        if pilot.is_dir():
            for name in ("README.md","group_scores.csv","case_review.csv","policy_pairs.csv"):
                z.write(pilot/name,"vakra-advanced/results/subtask4/pilot_k10/"+name)
    print((directory/"scores.csv").read_text())
    print("REPORT READY",package)
    print("Keep private_review.json and raw logs outside the repository.")
