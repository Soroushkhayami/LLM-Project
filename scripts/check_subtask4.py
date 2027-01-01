"""Verify Subtask 4 and compare matched pairs offline. Run from any directory."""
import csv
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CODE = ROOT / "vakra-advanced/scripts/subtask4"
DATA = ROOT / "vakra-advanced/results/subtask4/k40"


def rows(path):
    with path.open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def main():
    for script in ("verify_results.py", "test_deref.py", "test_policy.py", "test_score.py", "test_topic_check.py", "test_retry_v1.py", "test_retry_v2.py"):
        subprocess.run([sys.executable, "-B", str(CODE / script)], check=True)
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/check_k40_logs.py")], check=True)
    subprocess.run([sys.executable, "-B", str(ROOT / "scripts/check_subtask4_gnd.py")], check=True)
    index = rows(ROOT / "data/mini_dev/subtask4.csv")
    reviews = rows(DATA / "answer_review.csv")
    keys = ("domain", "uuid", "group")
    expected = [{key: row[key] for key in keys} for row in reviews]
    if sorted(index, key=lambda x: x["domain"]) != sorted(expected, key=lambda x: x["domain"]):
        raise SystemExit("The mini_dev index disagrees with the paired review.")
    cases = {(r["domain"], r["arm"]): r for r in rows(DATA / "cases.csv")}
    print("\nManual reference review | K=40")
    print("Group                 N   Both   Gained   Lost   Neither   Both completed")
    for group in ("no_policy", "policy_answerable", "must_abstain", "all"):
        items = [r for r in reviews if group in ("all", r["group"])]
        pairs = [(r["baseline_match"], r["improved_match"]) for r in items]
        counts = [pairs.count(x) for x in (("1","1"), ("0","1"), ("1","0"), ("0","0"))]
        complete = sum(all(cases[r["domain"], arm]["completed"] == "1"
                           for arm in ("baseline", "improved")) for r in items)
        print(f"{group:20} {len(items):2} {counts[0]:6} {counts[1]:8} {counts[2]:6}"
              f" {counts[3]:9} {complete:16}")
    for change, label in (("1", "Gained"), ("-1", "Lost")):
        print(label, ", ".join(sorted(r["domain"] for r in reviews if r["delta"] == change))
              or "none", sep=": ")


if __name__ == "__main__":
    main()
