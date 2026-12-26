"""Check the frozen, public mini_dev tables offline. No credentials or model required."""
import csv
import hashlib
import json
from pathlib import Path

HERE = Path(__file__).resolve().parent
DATA = HERE.parents[1] / "results/subtask4/k40"
ARMS = ("baseline", "improved")
SIZES = {"no_policy": 10, "policy_answerable": 8, "must_abstain": 7, "all": 25}


def require(test, label):
    if not test:
        raise ValueError(f"Check failed for {label}")


def table(filename, keys):
    with (DATA / filename).open(encoding="utf-8", newline="") as stream:
        rows = list(csv.DictReader(stream))
    data = {tuple(row[k] for k in keys): row for row in rows}
    require(len(data) == len(rows), f"duplicate row in {filename}")
    return data


def main():
    config = json.loads((DATA / "config.json").read_text(encoding="utf-8"))
    require(config["split"] == "mini_dev" and config["top_k"] == 40, "experiment")
    for filename in ("run.py", "policy.py"):
        digest = hashlib.sha256((HERE / filename).read_bytes()).hexdigest()
        require(digest == config["code_sha256"][filename], f"{filename} differs from the run")
    ids = config["ids"]
    require(len(ids) == len(set(ids.values())) == 25, "unique IDs")
    cases = table("cases.csv", ("arm", "domain"))
    pairs = table("answer_review.csv", ("domain",))
    scores = table("scores.csv", ("arm", "group"))
    summary = table("review_summary.csv", ("arm", "group"))
    require(set(pairs) == {(d,) for d in ids}, "paired answer labels")
    require(set(cases) == {(a, d) for a in ARMS for d in ids}, "case coverage")
    require(set(scores) == set(summary) == {(a, g) for a in ARMS for g in SIZES}, "groups")
    for (arm, domain), row in cases.items():
        p = pairs[domain,]
        require(p["uuid"] == row["uuid"] == ids[domain], domain)
        require(p["group"] == row["group"], f"group for {domain}")
        completed = int(row["completed"])
        require(completed == (row["outcome"] == "completed"), f"completion for {domain}")
        require(int(row["exact_calls"]) <= int(row["ordered_names"]) <= completed, domain)
        label = int(p[arm + "_match"])
        require(label in (0, 1) and label <= completed, f"review for {domain}")
        require(int(p["improved_match"]) - int(p["baseline_match"]) == int(p["delta"]), domain)
        if completed:
            require(int(row["forbidden_item"]) == (int(row["forbidden_attempts"]) > 0), domain)
            require(not (label and int(row["forbidden_item"])), domain)
            required = row["group"] == "must_abstain"
            refused = bool(int(row["canonical_refusal"]))
            strict = required and refused and int(p[arm + "_calls"]) == 0
            require(int(row["strict_correct_refusal"]) == strict, domain)
            require(int(row["refused_answerable"]) == (refused and not required), domain)
        else:
            require(p[arm + "_calls"] == row["forbidden_item"] == "", domain)
    for (arm, group), sums in scores.items():
        rows = [r for (a, _), r in cases.items() if arm == a and group in ("all", r["group"])]
        s = summary[arm, group]
        require(len(rows) == SIZES[group] == int(sums["n"]) == int(s["n"]), group)
        for key in set(sums) - {"arm", "group", "n"}:
            require(sum(int(r[key] or 0) for r in rows) == int(sums[key]), f"{arm}/{group}/{key}")
        hits = [r for r in rows if int(pairs[r["domain"],][arm + "_match"])]
        require(len(hits) == int(s["review_matches"]), group)
        require(round(100 * len(hits) / len(rows), 1) == float(s["review_pct"]), group)
        require(sum(int(r["exact_calls"]) for r in hits) == int(s["review_and_exact_call_match"]), group)
    print("Verified 25 pairs, 50 outcomes, 8 group totals and source fingerprints.")
    print("This checks published arithmetic. Semantic judgments require the private data.")


if __name__ == "__main__":
    main()
