"""Prepare and score the shared Subtask 1 questions with a local VAKRA checkout.

prepare: copy the listed questions and their reference answers from VAKRA's
         training split into the folder layout the runner and scorer read.
score:   run VAKRA's scripts/error_analysis_script.py and count a question as
         passed only when all its reference calls pass.
set-aside: move results that failed because the model was unreachable out of the
         run folder, so that the next run repeats those questions.
"""
import argparse
import collections
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

CAP = "capability_1_bi_apis"  # the scorer looks for this name in the input path
METRICS = {"Tool": "tool_name", "ArgN": "arg_name", "ArgV": "arg_value"}


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def prepare(questions, vakra, out):
    wanted = collections.defaultdict(list)
    for q in load(questions):
        wanted[q["domain"]].append(q["uuid"])
    root = Path(out) / CAP
    if root.exists():
        shutil.rmtree(root)
    for part in ("input", "output"):
        (root / part).mkdir(parents=True)
        for domain, uuids in wanted.items():
            records = {r["uuid"]: r for r in load(Path(vakra) / "data/train" / CAP / part / f"{domain}.json")}
            missing = [u for u in uuids if u not in records]
            if missing:
                raise SystemExit(f"{part}/{domain}.json has no record for {missing}")
            (root / part / f"{domain}.json").write_text(
                json.dumps([records[u] for u in uuids]), encoding="utf-8")
    print(f"Prepared {sum(map(len, wanted.values()))} questions from {len(wanted)} domains in {root}")


def score(vakra, data, predictions, out):
    root = Path(data) / CAP
    with tempfile.TemporaryDirectory() as tmp:
        empty, analysis = Path(tmp) / "results.json", Path(tmp) / "analysis.json"
        empty.write_text('{"domains": {}}')  # no judge scores yet
        subprocess.run([sys.executable, str(Path(vakra) / "scripts/error_analysis_script.py"),
                        "--input-dir", str(root / "input"), "--gt-output-dir", str(root / "output"),
                        "--prediction-dir", str(predictions), "--results-file", str(empty),
                        "--output-file", str(analysis)], check=True, stdout=subprocess.DEVNULL)
        samples = load(analysis)
    if isinstance(samples, dict):
        samples = samples["samples"]
    rows, statuses = [], {}
    for path in Path(predictions).glob("*.json"):
        if not path.stem.endswith("_tools"):
            statuses.update({r["uuid"]: r["status"] for r in load(path)})
    for s in samples:
        calls = s["compare_tool_call"]
        rows.append({"uuid": s["uuid"], "domain": s["domain"], "style": s["question_type"].strip("()"),
                     "status": statuses.get(s["uuid"], "missing"), "query": s["query"],
                     **{m: bool(calls) and all(c[k] == 1 for c in calls) for m, k in METRICS.items()}})
    summary = {}
    for style in ("SLOT", "SEL", "all"):
        group = [r for r in rows if style in (r["style"], "all")]
        summary[style] = {"questions": len(group), **{m: sum(r[m] for r in group) for m in METRICS},
                          "status": dict(collections.Counter(r["status"] for r in group))}
        print(style, summary[style])
    Path(out).write_text(json.dumps({"summary": summary, "questions": rows}, indent=2, ensure_ascii=False) + "\n",
                         encoding="utf-8")


def set_aside(predictions, to):
    moved = []
    for path in sorted(Path(predictions).glob("*.json")):
        if path.stem.endswith("_tools"):
            continue
        if any(re.search(r"Connection error|Error code: 5(?!24)\d\d", r["error"] or "") for r in load(path)):
            Path(to).mkdir(parents=True, exist_ok=True)
            for f in (path, path.with_name(f"{path.stem}_tools.json")):
                if f.exists():
                    shutil.move(str(f), str(Path(to) / f.name))
            moved.append(path.stem)
    if moved:
        raise SystemExit(f"The model was unreachable for {len(moved)} questions, moved to {to}: {', '.join(moved)}\n"
                         "Restart the model, save its new address and key, then run this again to finish them.")


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = p.add_subparsers(dest="cmd", required=True)
    a = sub.add_parser("prepare")
    for name in ("--questions", "--vakra", "--out"):
        a.add_argument(name, required=True)
    b = sub.add_parser("score")
    for name in ("--vakra", "--data", "--predictions", "--out"):
        b.add_argument(name, required=True)
    c = sub.add_parser("set-aside")
    for name in ("--predictions", "--to"):
        c.add_argument(name, required=True)
    args = vars(p.parse_args())
    {"prepare": prepare, "score": score, "set-aside": set_aside}[args.pop("cmd")](**args)
