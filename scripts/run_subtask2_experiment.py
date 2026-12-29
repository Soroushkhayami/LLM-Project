#!/usr/bin/env python3
"""Run Subtask 2 (Capability 2 — Dashboard APIs) experiments with token tracking.

Supports:
- baseline_raw:        no shortlisting (top_k=0), no compaction
- baseline_dense:      VAKRA built-in dense-only ToolShortlister (top_k=20), no compaction
- hybrid_rrf:          Layer 2 Hybrid RRF Shortlister (BM25 + Dense, top_k=20), no compaction
- hybrid_rrf_compact:  Layer 2 Hybrid RRF + Layer 3 compact_observation (full Subtask 2 system)

Saves VAKRA-compatible `<domain>.json` (for official evaluator/evaluator.py),
`<domain>_tools.json`, and `<domain>_telemetry.json` (token usage + compaction stats).
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import importlib.metadata
import json
import os
import subprocess
import sys
import time
from contextlib import AsyncExitStack
from datetime import datetime, timezone
from pathlib import Path
from typing import Dict, List, Optional

from dotenv import load_dotenv
from tqdm import tqdm

REPO_ROOT = Path(__file__).resolve().parents[1]
VAKRA_DIR = Path(os.environ.get("VAKRA_DIR", str(Path.home() / "vakra"))).expanduser().resolve()

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(VAKRA_DIR))

from agent.subtask2_agent import Subtask2Agent  # noqa: E402


def _git_short_commit(repo_dir: Path) -> str:
    try:
        out = subprocess.check_output(
            ["git", "-C", str(repo_dir), "rev-parse", "--short", "HEAD"],
            stderr=subprocess.DEVNULL,
            text=True,
        ).strip()
        return out
    except Exception:
        return "unknown"


def _pkg_version(pkg: str) -> str:
    try:
        return importlib.metadata.version(pkg)
    except Exception:
        return "unknown"


def _sha256_file(path: Path) -> str:
    # Same hash on Windows, macOS, and Linux
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()


def _load_mini_dev_entries(mini_dev_path: Path) -> List[dict]:
    """Load capability-2 sample entries from either shared_mini_dev.json or splits.json."""
    raw = json.loads(mini_dev_path.read_text(encoding="utf-8"))
    if isinstance(raw, dict) and "samples" in raw:
        return list(raw["samples"])
    if isinstance(raw, dict) and "mini_dev" in raw and isinstance(raw["mini_dev"], dict):
        cap2 = raw["mini_dev"].get("capability_2_dashboard_apis")
        if isinstance(cap2, list):
            return list(cap2)
    raise ValueError(f"Unrecognized mini-dev JSON format in {mini_dev_path}")


async def run_experiment(
    variant: str,
    domains: List[str],
    output_dir: Path,
    max_samples_per_domain: Optional[int],
    mini_dev_path: Optional[Path],
    top_k: int,
    max_obs_chars: int,
    max_obs_items: int,
    timeout_s: float,
    max_iterations: Optional[int],
) -> None:
    load_dotenv(REPO_ROOT / ".env", override=False)
    load_dotenv(VAKRA_DIR / ".env", override=False)
    if "CAPABILITY_2_DIR" not in os.environ:
        test_cap2 = VAKRA_DIR / "data" / "test" / "capability_2_dashboard_apis"
        train_cap2 = VAKRA_DIR / "data" / "train" / "capability_2_dashboard_apis"
        if not test_cap2.exists() and train_cap2.exists():
            os.environ["CAPABILITY_2_DIR"] = str(train_cap2)

    from agents.llm import create_llm
    from agent.mcp_schema_fix import SchemaSafeMCPToolWrapper as MCPToolWrapper
    from benchmark.mcp_client import create_client_and_connect, load_mcp_config, stop_mcp_server
    from benchmark.runner_helpers import (
        BenchmarkItem,
        BenchmarkResult,
        load_benchmark_data,
        save_results_ground_truth,
        save_tools_log,
    )

    model = os.environ.get("MODEL", "Qwen/Qwen2.5-7B-Instruct-AWQ")
    provider = os.environ.get("PROVIDER", "openai")
    llm = create_llm(provider=provider, model=model, temperature=0.0)

    mcp_cfg = load_mcp_config(str(VAKRA_DIR / "benchmark" / "mcp_connection_config.yaml"))[2]

    # Load items either from mini_dev JSON (or splits.json) or from VAKRA data dir
    items_by_domain: Dict[str, List[BenchmarkItem]] = {}
    selected_uuids_by_domain: Dict[str, List[str]] = {}
    if mini_dev_path is not None:
        for entry in _load_mini_dev_entries(mini_dev_path):
            selected_uuids_by_domain.setdefault(entry["domain"], []).append(entry["uuid"])
        domains = sorted(selected_uuids_by_domain.keys())

    all_items, _ = load_benchmark_data(capability_id=2, domains=domains)
    for item in all_items:
        items_by_domain.setdefault(item.domain, []).append(item)

    output_dir.mkdir(parents=True, exist_ok=True)

    use_hybrid_rrf = variant in ("hybrid_rrf", "hybrid_rrf_compact")
    use_compaction = variant == "hybrid_rrf_compact"
    effective_top_k = 0 if variant == "baseline_raw" else top_k

    telemetry_all: Dict[str, list] = {}

    for domain in sorted(items_by_domain.keys()):
        items = items_by_domain[domain]
        if domain in selected_uuids_by_domain:
            wanted = selected_uuids_by_domain[domain]
            by_uuid = {it.uuid: it for it in items}
            items = [by_uuid[u] for u in wanted if u in by_uuid]
        elif max_samples_per_domain is not None:
            items = items[:max_samples_per_domain]

        print(f"\n[{variant}] Domain '{domain}' ({len(items)} samples, top_k={effective_top_k}, compact={use_compaction})")
        domain_results: List[BenchmarkResult] = []
        domain_telemetry: list = []

        try:
            async with AsyncExitStack() as stack:
                session = await stack.enter_async_context(create_client_and_connect(mcp_cfg, domain))
                wrapper = MCPToolWrapper(session)
                tools = await wrapper.get_tools()
                print(f"  Loaded {len(tools)} tools for '{domain}'")

                agent = Subtask2Agent(
                    llm=llm,
                    tools=tools,
                    top_k_tools=effective_top_k,
                    use_hybrid_rrf=use_hybrid_rrf,
                    use_compaction=use_compaction,
                    max_obs_chars=max_obs_chars,
                    max_obs_items=max_obs_items,
                    max_iterations=max_iterations,
                )

                for item in tqdm(items, desc=f"[{variant}|{domain}]"):
                    pre_shortlisted = (
                        [t.name for t in agent._shortlister.shortlist(item.query, agent._tools)]
                        if agent._shortlister is not None
                        else [t.name for t in tools]
                    )
                    res = BenchmarkResult(
                        uuid=item.uuid,
                        domain=domain,
                        query=item.query,
                        turn_id=item.turn_id,
                        context=item.context,
                        all_tools=[t.name for t in tools],
                        shortlisted_tools=pre_shortlisted,
                    )
                    t0 = time.perf_counter()
                    tok_usage = {"llm_calls": 0, "prompt_tokens": 0, "completion_tokens": 0, "total_tokens": 0}
                    comp_stats = {"calls": 0, "compacted_calls": 0, "raw_chars": 0, "compacted_chars": 0, "est_tokens_saved": 0}
                    try:
                        out = await asyncio.wait_for(agent.run(item.query), timeout=timeout_s)
                        res.answer = out["content"]
                        res.tool_calls = out["tool_calls"]
                        res.trajectory = out["trajectory"]
                        res.status = "success"
                        tok_usage = out["token_usage"]
                        comp_stats = out["compaction"]
                    except asyncio.TimeoutError:
                        res.status = "error"
                        res.error = f"Timeout after {timeout_s}s"
                    except Exception as exc:
                        res.status = "error"
                        res.error = f"{type(exc).__name__}: {exc}"

                    res.duration_s = time.perf_counter() - t0
                    domain_results.append(res)
                    domain_telemetry.append(
                        {
                            "uuid": item.uuid,
                            "domain": domain,
                            "status": res.status,
                            "error": res.error[:300] if res.error else "",
                            "duration_s": round(res.duration_s, 3),
                            "n_all_tools": len(tools),
                            "n_shortlisted_tools": len(pre_shortlisted),
                            "n_tool_calls": len(res.tool_calls),
                            "token_usage": tok_usage,
                            "compaction": comp_stats,
                        }
                    )
        except ExceptionGroup as eg:
            print(f"  Warning: cleanup ExceptionGroup ignored: {eg}")
        except Exception as exc:
            if "TaskGroup" in type(exc).__name__ or "TaskGroup" in str(exc):
                print(f"  Warning: cleanup TaskGroup error ignored: {exc}")
            else:
                stop_mcp_server(mcp_cfg)
                raise

        save_results_ground_truth(domain_results, output_dir)
        save_tools_log(domain_results, output_dir)
        (output_dir / f"{domain}_telemetry.json").write_text(
            json.dumps(domain_telemetry, indent=2, ensure_ascii=False),
            encoding="utf-8",
        )
        telemetry_all[domain] = domain_telemetry

    executed_question_ids = [
        row["uuid"]
        for dom in sorted(telemetry_all.keys())
        for row in telemetry_all[dom]
    ]
    main_script_files = [
        "scripts/run_subtask2_experiment.py",
        "agent/subtask2_agent.py",
        "agent/hybrid_shortlister.py",
        "agent/compact_observation.py",
        "agent/mcp_schema_fix.py",
    ]
    file_hashes = {
        rel: _sha256_file(REPO_ROOT / rel)
        for rel in main_script_files
        if (REPO_ROOT / rel).exists()
    }
    if mini_dev_path is not None and mini_dev_path.exists():
        try:
            rel_mini = str(mini_dev_path.relative_to(REPO_ROOT))
        except ValueError:
            rel_mini = str(mini_dev_path)
        file_hashes[rel_mini] = _sha256_file(mini_dev_path)

    config_payload = {
        "timestamp_utc": datetime.now(timezone.utc).isoformat(),
        "variant": variant,
        "model": model,
        "provider": provider,
        "temperature": 0.0,
        "top_k": effective_top_k,
        "use_hybrid_rrf": use_hybrid_rrf,
        "use_compaction": use_compaction,
        "max_obs_chars": max_obs_chars,
        "max_obs_items": max_obs_items,
        "timeout_s": timeout_s,
        "max_iterations": max_iterations,
        "vakra_commit": _git_short_commit(VAKRA_DIR),
        "repo_commit": _git_short_commit(REPO_ROOT),
        "mcp_version": _pkg_version("mcp"),
        "langchain_core_version": _pkg_version("langchain-core"),
        "langchain_openai_version": _pkg_version("langchain-openai"),
        "mini_dev_path": str(mini_dev_path) if mini_dev_path is not None else None,
        "n_samples": len(executed_question_ids),
        "domains": sorted(telemetry_all.keys()),
        "question_ids": executed_question_ids,
        "sha256": file_hashes,
    }
    serialized_cfg = json.dumps(config_payload, indent=2) + "\n"
    (output_dir / "config.json").write_text(serialized_cfg, encoding="utf-8")
    (output_dir / "run_meta.json").write_text(serialized_cfg, encoding="utf-8")
    print(f"\nSaved outputs to {output_dir}")


def main() -> None:
    ap = argparse.ArgumentParser(description="Run Subtask 2 experiment variants.")
    ap.add_argument(
        "--variant",
        required=True,
        choices=("baseline_raw", "baseline_dense", "hybrid_rrf", "hybrid_rrf_compact"),
    )
    ap.add_argument("--domain", action="append", default=None)
    ap.add_argument("--mini-dev", type=Path, default=None)
    ap.add_argument("--max-samples-per-domain", type=int, default=5)
    ap.add_argument("--top-k", type=int, default=20)
    ap.add_argument("--max-obs-chars", type=int, default=2400)
    ap.add_argument("--max-obs-items", type=int, default=12)
    ap.add_argument("--timeout", type=float, default=300.0)
    ap.add_argument("--max-iterations", type=int, default=None)
    ap.add_argument("--output", type=Path, required=True)
    args = ap.parse_args()

    domains = args.domain or ["genes", "disney", "hockey"]
    asyncio.run(
        run_experiment(
            variant=args.variant,
            domains=domains,
            output_dir=args.output.expanduser().resolve(),
            max_samples_per_domain=args.max_samples_per_domain,
            mini_dev_path=args.mini_dev.expanduser().resolve() if args.mini_dev else None,
            top_k=args.top_k,
            max_obs_chars=args.max_obs_chars,
            max_obs_items=args.max_obs_items,
            timeout_s=args.timeout,
            max_iterations=args.max_iterations,
        )
    )


if __name__ == "__main__":
    main()
