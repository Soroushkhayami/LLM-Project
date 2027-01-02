"""Final numbers of the extra list questions, after judging. No model and no Groq.

  evidence: replays the calls of one judged set with VAKRA's own evaluator, but with both judges replaced, and checks which
            reference values are in the text the groundedness judge receives (the last 20 tool results).
  summary:  Gnd, correctness, share, calls and time of A, B and C, leaving out questions that could not be judged.

Usage (in VAKRA's environment):
  python list_questions_summary.py evidence <judged set> <data folder> <output.json>
  python list_questions_summary.py summary <results folder>      (first run: list_questions.py compare)
"""
import json
import os
import re
import runpy
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import list_questions  # noqa: E402


def load(path):
    return json.loads(Path(path).read_text(encoding="utf-8"))


def save(path, data):
    Path(path).write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def contains(text, value):
    forms = {str(value).lower(), json.dumps(str(value))[1:-1].lower()}  # tool results are JSON, so "á" may be "\\u00e1"
    return any(re.search(rf"(?<!\w){re.escape(f)}(?!\w)", text) for f in forms)


def evidence(judged_set, data, out):
    os.environ.update(API_KEY="offline", JUDGE_BACKEND="groq")  # the judges below never send a request
    vakra = Path(os.environ.get("VAKRA_DIR", Path.home() / "vakra"))
    sys.path[:0] = [str(vakra / "evaluator"), str(vakra)]
    import judge
    from constant import N_TOOL_CALLS_PER_TURN
    from utils import GroundednessOutput, JudgeOutput

    seen = {}

    def grounded(self, inp):
        seen[inp.query] = [str(t).lower() for t in inp.pred_tool_responses]
        return GroundednessOutput(score=0.0, explanation="offline", pass_at_k=0.0, pass_power_k=0.0, trials=())

    judge.CorrectnessJudge.judge = lambda self, inp: JudgeOutput(score=1.0, explanation="offline")
    judge.GroundednessJudge.judge = grounded
    with tempfile.TemporaryDirectory() as tmp:
        sys.argv = ["evaluator.py", "--capability_name", "capability_bi_apis", "--gt_root", f"{judged_set}/gt",
                    "--pred_root", f"{judged_set}/pred", "--output", f"{tmp}/results.json", "--k", "1"]
        runpy.run_path(str(vakra / "evaluator/evaluator.py"), run_name="__main__")
    rows = {}
    for uuid, ref in list_questions.references(data).items():
        if ref["query"] in seen:
            values = {str(v) for v in ref["answer"]}
            text = " ".join(seen[ref["query"]][-N_TOOL_CALLS_PER_TURN:])
            rows[uuid] = {"reference_values": len(values), "in_judge_text": sum(contains(text, v) for v in values)}
    save(out, rows)


def summary(root):
    root = Path(root)
    data = load(root / "comparison.json")
    rows = data["questions"]
    unjudged = [r["uuid"] for r in rows if any(r[v]["gnd"] is None or r[v].get("judge_error") for v in "ABC")]
    judged = [r for r in rows if r["uuid"] not in unjudged]
    found = load(root / "full_result_check/judge_evidence.json")
    result = {"questions": len(rows), "judged": len(judged), "not_judged": unjudged, "variants": {}, "pairs": {}}
    for v in "ABC":
        s = data["summary"][v]
        result["variants"][v] = {"gnd": sum(r[v]["gnd"] for r in judged), "answer": sum(r[v]["answer"] for r in judged),
                                 **{k: s[k] for k in ("mean_share", "full_lists", "vakra_calls", "seconds", "changed_from_A")}}
    for x, y in ("AB", "AC", "BC"):
        pair = {"extra_vakra_calls": sum(r[y]["vakra_calls"] - r[x]["vakra_calls"] for r in rows),
                "extra_seconds": round(sum(r[y]["seconds"] - r[x]["seconds"] for r in rows), 1),
                "share_up": [r["uuid"] for r in rows if r[y]["share"] > r[x]["share"]],
                "share_down": [r["uuid"] for r in rows if r[y]["share"] < r[x]["share"]]}
        for k in ("gnd", "answer"):
            up, down = ([r["uuid"] for r in judged if r[y][k] - r[x][k] == s] for s in (1, -1))
            pair[k] = {"became_right": up, "became_wrong": down, "mcnemar_exact_p": round(list_questions.mcnemar(len(up), len(down)), 4)}
        result["pairs"][f"{x} to {y}"] = pair
    result["C_correct_but_not_grounded"] = {r["uuid"]: {**found[r["uuid"]], "vakra_calls": r["C"]["vakra_calls"]}
                                            for r in judged if r["C"]["answer"] and not r["C"]["gnd"]}
    result["C_full_list_but_incorrect"] = [r["uuid"] for r in judged if r["C"]["share"] == 1 and not r["C"]["answer"]]
    save(root / "final_summary.json", result)
    print(json.dumps(result, indent=2))


if __name__ == "__main__":
    {"evidence": evidence, "summary": summary}[sys.argv[1]](*sys.argv[2:])
