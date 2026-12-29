#!/usr/bin/env python3
"""Compute Subtask 2 metrics (Tool / ArgN / ArgV / Grounded / Shortlist Recall@k / Tokens)
and classify failures for any VAKRA Capability 2 prediction + eval directory.
"""

from __future__ import annotations

import argparse
import json
import os
from collections import Counter
from pathlib import Path
from typing import Any, Dict, List


def _norm_val(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, (int, float)):
        return str(int(v)) if float(v).is_integer() else str(v)
    return str(v).strip().lower()


def _extract_calls(record: dict) -> List[dict]:
    turns = record.get("output") or []
    if not turns:
        return []
    seq = turns[0].get("sequence") or {}
    return [c for c in (seq.get("tool_call") or []) if isinstance(c, dict)]


def analyze_run(pred_dir: Path, gt_dir: Path, eval_file: str = "eval_results.json") -> Dict[str, Any]:
    eval_path = Path(eval_file) if Path(eval_file).is_absolute() else (pred_dir / eval_file)
    eval_data = json.loads(eval_path.read_text(encoding="utf-8")) if eval_path.exists() else {}
    eval_domains = eval_data.get("domains", {})

    domain_summaries: Dict[str, Any] = {}
    all_samples: List[dict] = []
    failure_counts: Counter = Counter()

    pred_files = sorted(
        p for p in pred_dir.glob("*.json")
        if not p.name.endswith(("_tools.json", "_telemetry.json"))
        and not p.name.startswith("eval_")
        and p.name not in ("config.json", "eval_results.json", "eval_results.errors.json", "run_meta.json", "analysis_summary.json")
    )

    for pred_file in pred_files:
        domain = pred_file.stem
        gt_file = gt_dir / f"{domain}.json"
        if not gt_file.exists():
            continue

        preds = json.loads(pred_file.read_text(encoding="utf-8"))
        gts = {r["uuid"]: r for r in json.loads(gt_file.read_text(encoding="utf-8"))}

        tools_log_path = pred_dir / f"{domain}_tools.json"
        tools_by_uuid = {}
        if tools_log_path.exists():
            for entry in json.loads(tools_log_path.read_text(encoding="utf-8")):
                tools_by_uuid[entry["uuid"]] = entry

        telemetry_path = pred_dir / f"{domain}_telemetry.json"
        tel_by_uuid = {}
        if telemetry_path.exists():
            for entry in json.loads(telemetry_path.read_text(encoding="utf-8")):
                tel_by_uuid[entry["uuid"]] = entry

        eval_dialogues = {
            d["uuid"]: d for d in eval_domains.get(domain, {}).get("dialogues", [])
        }

        d_rows = []
        for pr in preds:
            uid = pr["uuid"]
            gt = gts.get(uid)
            if not gt:
                continue

            gt_calls = _extract_calls(gt)
            pr_calls = _extract_calls(pr)
            gt_tool_names = [c["name"] for c in gt_calls]
            pr_tool_names = [c["name"] for c in pr_calls]

            # Shortlister Recall@k: are all gold tools in shortlisted_tools?
            tlog = tools_by_uuid.get(uid, {})
            shortlisted = set(tlog.get("shortlisted_tools", []))
            recall_hit = all(name in shortlisted for name in gt_tool_names) if shortlisted else None

            # Tool / ArgN / ArgV match against primary gold tool call(s)
            tool_match = False
            argn_match = False
            argv_match = False
            gt_keys: set[str] = set()
            matching_calls: List[dict] = []
            empty_matching_calls = 0

            if gt_calls:
                gt_c = gt_calls[0]
                gt_name = gt_c["name"]
                gt_args = gt_c.get("arguments") or {}
                gt_keys = set(gt_args.keys())
                gt_norm = {k: _norm_val(v) for k, v in gt_args.items()}

                matching_calls = [c for c in pr_calls if c.get("name") == gt_name]
                if matching_calls:
                    tool_match = True
                    empty_matching_calls = sum(
                        1 for c in matching_calls if not (c.get("arguments") or {})
                    )
                    for c in matching_calls:
                        p_args = c.get("arguments") or {}
                        if set(p_args.keys()) == gt_keys:
                            argn_match = True
                            p_norm = {k: _norm_val(v) for k, v in p_args.items()}
                            if p_norm == gt_norm:
                                argv_match = True
                                break

            n_tool_calls = len(pr_calls)
            n_empty_arg_calls = sum(1 for c in pr_calls if not (c.get("arguments") or {}))

            ev = eval_dialogues.get(uid, {})
            grounded_score = float(ev.get("score", 0.0)) if ev else 0.0
            turn_meta = {}
            per_turn = (ev.get("details") or {}).get("per_turn") or []
            if per_turn:
                turn_meta = per_turn[0].get("metadata") or {}

            tel = tel_by_uuid.get(uid, {})
            tok = tel.get("token_usage") or {}
            comp = tel.get("compaction") or {}
            err_msg = tel.get("error", "")

            # Failure classification (distinguishes empty_args from wrong_arg_names)
            if grounded_score >= 1.0:
                category = "success"
            elif "maximum context length" in err_msg or "400" in err_msg:
                category = "context_overflow"
            elif err_msg and not pr_calls:
                category = "runtime_error"
            elif recall_hit is False:
                category = "shortlist_miss"
            elif not pr_calls:
                category = "no_tool_called"
            elif not tool_match:
                category = "wrong_tool"
            elif not argn_match:
                if (
                    gt_keys
                    and matching_calls
                    and empty_matching_calls > 0
                    and empty_matching_calls * 2 >= len(matching_calls)
                ):
                    category = "empty_args"
                else:
                    category = "wrong_arg_names"
            elif not argv_match:
                category = "wrong_arg_values"
            else:
                category = "misread_or_ungrounded_output"

            failure_counts[category] += 1

            row = {
                "uuid": uid,
                "domain": domain,
                "query": (gt.get("output") or [{}])[0].get("query", ""),
                "gt_tool": gt_tool_names[0] if gt_tool_names else "",
                "pred_tools": pr_tool_names,
                "n_tool_calls": n_tool_calls,
                "n_empty_arg_calls": n_empty_arg_calls,
                "shortlist_recall": recall_hit,
                "tool_match": tool_match,
                "argn_match": argn_match,
                "argv_match": argv_match,
                "grounded_score": grounded_score,
                "exactmatch_score": turn_meta.get("exactmatch_score"),
                "category": category,
                "prompt_tokens": tok.get("prompt_tokens", 0),
                "completion_tokens": tok.get("completion_tokens", 0),
                "total_tokens": tok.get("total_tokens", 0),
                "est_tokens_saved_by_compaction": comp.get("est_tokens_saved", 0),
                "n_all_tools": len(tlog.get("all_tools", [])),
                "n_shortlisted_tools": len(tlog.get("shortlisted_tools", [])),
            }
            d_rows.append(row)
            all_samples.append(row)

        n = len(d_rows)
        if n:
            recall_vals = [r["shortlist_recall"] for r in d_rows if r["shortlist_recall"] is not None]
            domain_summaries[domain] = {
                "n_samples": n,
                "n_all_tools": d_rows[0]["n_all_tools"],
                "n_shortlisted_tools": d_rows[0]["n_shortlisted_tools"],
                "shortlist_recall": round(sum(recall_vals) / len(recall_vals), 4) if recall_vals else None,
                "tool_acc": round(sum(r["tool_match"] for r in d_rows) / n, 4),
                "argn_acc": round(sum(r["argn_match"] for r in d_rows) / n, 4),
                "argv_acc": round(sum(r["argv_match"] for r in d_rows) / n, 4),
                "grounded_acc": round(sum(r["grounded_score"] for r in d_rows) / n, 4),
                "total_tool_calls": sum(r["n_tool_calls"] for r in d_rows),
                "empty_arg_calls": sum(r["n_empty_arg_calls"] for r in d_rows),
                "avg_prompt_tokens": round(sum(r["prompt_tokens"] for r in d_rows) / n, 1),
                "avg_completion_tokens": round(sum(r["completion_tokens"] for r in d_rows) / n, 1),
                "avg_total_tokens": round(sum(r["total_tokens"] for r in d_rows) / n, 1),
                "total_tokens": sum(r["total_tokens"] for r in d_rows),
                "est_tokens_saved_by_compaction": sum(r["est_tokens_saved_by_compaction"] for r in d_rows),
                "failures": dict(Counter(r["category"] for r in d_rows)),
            }

    total_n = len(all_samples)
    recall_all = [r["shortlist_recall"] for r in all_samples if r["shortlist_recall"] is not None]
    overall = {
        "n_samples": total_n,
        "shortlist_recall": round(sum(recall_all) / len(recall_all), 4) if recall_all else None,
        "tool_acc": round(sum(r["tool_match"] for r in all_samples) / total_n, 4) if total_n else 0.0,
        "argn_acc": round(sum(r["argn_match"] for r in all_samples) / total_n, 4) if total_n else 0.0,
        "argv_acc": round(sum(r["argv_match"] for r in all_samples) / total_n, 4) if total_n else 0.0,
        "grounded_acc": round(sum(r["grounded_score"] for r in all_samples) / total_n, 4) if total_n else 0.0,
        "total_tool_calls": sum(r["n_tool_calls"] for r in all_samples),
        "empty_arg_calls": sum(r["n_empty_arg_calls"] for r in all_samples),
        "avg_total_tokens": round(sum(r["total_tokens"] for r in all_samples) / total_n, 1) if total_n else 0.0,
        "total_tokens": sum(r["total_tokens"] for r in all_samples),
        "est_tokens_saved_by_compaction": sum(r["est_tokens_saved_by_compaction"] for r in all_samples),
        "failures": dict(failure_counts),
    }

    return {
        "pred_dir": str(pred_dir),
        "overall": overall,
        "domains": domain_summaries,
        "samples": all_samples,
    }


def main() -> None:
    ap = argparse.ArgumentParser(description="Analyze Subtask 2 run metrics and failures.")
    ap.add_argument("--pred-dir", type=Path, required=True)
    ap.add_argument(
        "--gt-dir",
        type=Path,
        default=Path(os.environ.get("VAKRA_DIR", str(Path.home() / "vakra")))
        / "data" / "train" / "capability_2_dashboard_apis" / "output",
    )
    ap.add_argument("--eval-file", type=str, default="eval_results.json")
    ap.add_argument("--output", type=Path, default=None)
    args = ap.parse_args()

    report = analyze_run(
        args.pred_dir.expanduser().resolve(),
        args.gt_dir.expanduser().resolve(),
        eval_file=args.eval_file,
    )
    out_path = args.output or (args.pred_dir / "analysis_summary.json")
    out_path.write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")

    ov = report["overall"]
    print(f"\n=== Subtask 2 Analysis: {args.pred_dir.name} (n={ov['n_samples']}) ===")
    print(
        f"Recall@k={ov['shortlist_recall']} | Tool={ov['tool_acc']:.1%} | "
        f"ArgN={ov['argn_acc']:.1%} | ArgV={ov['argv_acc']:.1%} | "
        f"Grounded={ov['grounded_acc']:.1%} | EmptyCalls={ov['empty_arg_calls']}/{ov['total_tool_calls']} | "
        f"AvgTokens={ov['avg_total_tokens']}"
    )
    print(f"Failure breakdown: {ov['failures']}")
    for dom, ds in report["domains"].items():
        print(
            f"  - {dom:<12} ({ds['n_all_tools']:>3} tools -> {ds['n_shortlisted_tools']:>2}): "
            f"Recall={ds['shortlist_recall']} Tool={ds['tool_acc']:.0%} "
            f"ArgN={ds['argn_acc']:.0%} ArgV={ds['argv_acc']:.0%} "
            f"Grounded={ds['grounded_acc']:.0%} AvgTok={ds['avg_total_tokens']} {ds['failures']}"
        )
    print(f"Wrote: {out_path}")


if __name__ == "__main__":
    main()
