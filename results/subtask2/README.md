# Subtask 2 — Tool Selection (VAKRA Capability 2, Dashboard APIs)

## 1. v2 Controlled Evaluation on Shared 25-Question `mini_dev` (Post-Schema-Fix, Official Judge)

### Experimental Setup

- **Upstream benchmark:** `IBM/vakra` (`565784f`), public `train` split (`data/train/capability_2_dashboard_apis/`).
- **Schema fix (`G3` + `S2-4`):** Patched `mcp_tool_wrapper.py` + repo-local [`agent/mcp_schema_fix.py`](../../agent/mcp_schema_fix.py) (`SchemaSafeMCPToolWrapper`) to read `input_schema` (`mcp 2.4.1`) or `inputSchema` (`mcp 1.x`), emit an empty Pydantic `BaseModel` for 0-arg tools (preventing LangChain's `RunnableConfig` leak), and default optional parameters without a JSON `default` to `None`. Verified on **333/333 live MCP tools** (`scripts/verify_mcp_schemas.py`).
- **Compaction fix (`S2-2` / `S2-6`):** Updated [`agent/compact_observation.py`](../../agent/compact_observation.py) to keep all query-matching items that fit within `max_chars=2400` before adding head/tail samples, report `matched_count` / `matched_shown_count` / `matched_omitted_count`, and ignore common terms appearing in `> 50%` of items. Verified with **7/7 unit tests** (`scripts/test_compact_observation.py`).
- **Agent model:** `Qwen/Qwen2.5-7B-Instruct-AWQ` served on Google Colab T4 via vLLM (`--quantization awq --dtype half --max-model-len 32768 --enable-auto-tool-choice --tool-call-parser hermes`, `temperature=0.0`).
- **Runner settings (`G2`):** Identical across all 3 variants — `top_k=20`, `timeout_s=300`, `max_iterations=None` (VAKRA/LangGraph default), full provenance & normalized SHA-256 hashes saved in each run's `config.json`.
- **Dataset (`G1`):** [`data/mini_dev/shared_mini_dev.json`](../../data/mini_dev/shared_mini_dev.json) — **25 stratified questions across 25 domains** (`8 small`, `9 medium`, `8 large`), generated from `vakra-advanced/eval/splits.json` (**0 overlap** with the held-out `final` split).
- **Official Evaluator (`G5`):** `evaluator/evaluator.py` (`--capability_name capability_dashboard_apis --tool-backend local --k 1`) with **`JUDGE_BACKEND=groq` (`openai/gpt-oss-120b`)** against a filtered 25-question GT directory (`0 missing_prediction_uuids`).

### Overall Ablation (`n=25` Shared `mini_dev`)

| Variant | Recall@20 | Tool Acc | ArgN Acc | ArgV Acc | **Grounded Acc (`gpt-oss-120b`)** | EmptyCalls (0-arg) | Crashes / `empty_args` / `wrong_arg_names` | Total Tokens (Avg) | Judge Errors |
| --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **`baseline_dense`** *(VAKRA built-in)* | **100% (25/25)** | 60.0% (15/25) | **60.0% (15/25)** | **56.0% (14/25)** | **48.0% (12/25)** | 10/32 | **0 / 0 / 0** | **147,160** (5,886) | 0 |
| **`hybrid_rrf`** *(Layer 2 only, no compaction)* | 96.0% (24/25) | 60.0% (15/25) | **60.0% (15/25)** | 52.0% (13/25) | **52.0% (13/25)** | 9/36 | **0 / 0 / 0** | 194,267 (7,771) | 0 |
| **`hybrid_rrf_compact`** *(Layers 2 + 3)* | 96.0% (24/25) | 60.0% (15/25) | **60.0% (15/25)** | 52.0% (13/25) | **52.0% (13/25)**\* | 9/37 | **0 / 0 / 0** | **168,915 (6,757)** | 1\* |

*\*Note on judge error:* `baseline_dense` and `hybrid_rrf` had **0 GT errors and 0 judge LLM errors**. In `hybrid_rrf_compact`, 1 sample (`genes`, `912d5f84749d-4f61875e1ca9`) hit Groq free tier's HTTP 413 8,000 TPM limit on the replayed raw MCP tool output (`13,759` tokens). In `hybrid_rrf` (0 judge errors), that same `genes` sample also scored `0.0` (`misread_or_ungrounded_output`), so it did not alter the `13/25` comparison.

### Breakdown by Tool-Space Stratum

| Stratum (`n`) | Variant | Recall@20 | Tool Acc | ArgN Acc | ArgV Acc | Grounded Acc | Avg Tokens | Est. Tokens Compacted |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: | :---: |
| **Small (`n=8`)** | `baseline_dense` | 8/8 (100%) | 3/8 (37.5%) | 3/8 (37.5%) | 3/8 (37.5%) | 3/8 (37.5%) | 5,953 | 0 |
| **Small (`n=8`)** | `hybrid_rrf` | 7/8 (87.5%) | **5/8 (62.5%)** | **5/8 (62.5%)** | **5/8 (62.5%)** | **4/8 (50.0%)** | 9,922 | 0 |
| **Small (`n=8`)** | `hybrid_rrf_compact` | 7/8 (87.5%) | **5/8 (62.5%)** | **5/8 (62.5%)** | **5/8 (62.5%)** | **4/8 (50.0%)** | **7,706** | 9,297 |
| **Medium (`n=9`)** | `baseline_dense` | 9/9 (100%) | **7/9 (77.8%)** | **7/9 (77.8%)** | **6/9 (66.7%)** | 4/9 (44.4%) | **5,260** | 0 |
| **Medium (`n=9`)** | `hybrid_rrf` | 9/9 (100%) | 6/9 (66.7%) | 6/9 (66.7%) | 5/9 (55.6%) | **5/9 (55.6%)** | 6,051 | 0 |
| **Medium (`n=9`)** | `hybrid_rrf_compact` | 9/9 (100%) | 6/9 (66.7%) | 6/9 (66.7%) | 5/9 (55.6%) | **5/9 (55.6%)** | 6,051 | 0 |
| **Large (`n=8`)** | `baseline_dense` | 8/8 (100%) | **5/8 (62.5%)** | **5/8 (62.5%)** | **5/8 (62.5%)** | **5/8 (62.5%)** | **6,524** | 0 |
| **Large (`n=8`)** | `hybrid_rrf` | 8/8 (100%) | 4/8 (50.0%) | 4/8 (50.0%) | 3/8 (37.5%) | 4/8 (50.0%) | 7,554 | 0 |
| **Large (`n=8`)** | `hybrid_rrf_compact` | 8/8 (100%) | 4/8 (50.0%) | 4/8 (50.0%) | 3/8 (37.5%) | 4/8 (50.0%) | 6,601 | 2,385 |

### Failure Distribution (`n=25`)

| Category | `baseline_dense` | `hybrid_rrf` | `hybrid_rrf_compact` |
| --- | :---: | :---: | :---: |
| `success` | 12 | **13** | **13** |
| `wrong_tool` | 8 | 8 | 8 |
| `wrong_arg_values` | 1 | 2 | 2 |
| `misread_or_ungrounded_output` | 3 | 2 | 2 |
| `no_tool_called` | 1 | 0 | 0 |
| `empty_args` | **0** | **0** | **0** |
| `wrong_arg_names` | **0** | **0** | **0** |
| `runtime_error` / `context_overflow` | **0** | **0** | **0** |

Artifacts: [`shared_mini_dev_baseline_dense/`](shared_mini_dev_baseline_dense/) · [`shared_mini_dev_hybrid_rrf/`](shared_mini_dev_hybrid_rrf/) · [`shared_mini_dev_hybrid_rrf_compact/`](shared_mini_dev_hybrid_rrf_compact/)

### Key Takeaways (v2)

1. **Schema fix (`G3`/`S2-4`) completely eliminated argument-schema failures:** `Tool → ArgN` drop fell from **29.2 pp** in v1 to **0.0 pp** across all 3 runs (`60.0% → 60.0%`), matching the VAKRA paper's ≤0.5 pp drop. Crashes, `empty_args`, and `wrong_arg_names` all dropped to **0/25**, average token usage dropped **~4×** (`26.5K–27.9K → 5.9K–6.8K`), and grounded accuracy rose from `16.7%–20.8%` to **`48.0%–52.0%`**.
2. **Honest assessment of Layer 2 (`Hybrid RRF`):** On the shared 25-question set, `baseline_dense` already achieves 25/25 Recall@20, so `hybrid_rrf`'s `+1` grounded gain (`12/25 → 13/25`; won `address`, `coinmarketcap`, `world`; lost `mondial_geo`, `professional_basketball`) is not statistically significant on its own. Note that on `app_store`, Hybrid ranked `get_app_rating` instead of `get_distinct_ratings_by_app` (`Recall@20=0` by exact gold name) yet still achieved `100%` grounded success.
3. **Layer 3 (`compact_observation`) saves tokens with zero accuracy loss:** `hybrid_rrf_compact` matched `hybrid_rrf` at **13/25 (52.0%)** while reducing total LLM tokens by **−13.1%** (`194,267 → 168,915`, −25,352 tokens), cutting `genes` from `40,062 → 22,333` (−44%) and `professional_basketball` from `15,221 → 8,786` (−42%).
4. **Remaining #1 bottleneck:** With schema errors eliminated, **8 of 12 remaining failures** are `wrong_tool` even when the gold tool is inside the top-20 shortlist — pointing directly to tighter shortlisting (`top_k=5–10`) or reranking / empty-result retry as the highest-leverage next step.

---

## 2. v1 Historical Results (Archived — Pre-Schema-Fix under `mcp 2.4.1`, 24 Self-Selected Questions)

> **Archived for provenance only (do not use for final report scores):** These earlier runs (`1c20d29`) were executed under `mcp 2.4.1` before the `mcp_tool_wrapper.py` schema fix (`G3`), used 24 self-selected questions across 3 domains (`genes`, `disney`, `hockey`, of which 2 `genes` questions overlapped with the team's `final` split), used `max_iterations=8`, and were graded with Qwen2.5-7B as self-judge (`JUDGE_BACKEND=openai`).

### v1 Baseline Across Small / Medium / Large Tool Spaces (5 samples/domain, `n=15`)

| Variant | Domain (Tools) | Recall@k | Tool Acc | ArgN Acc | ArgV Acc | Grounded Acc (v1 self-judge) | Notes |
| --- | --- | :---: | :---: | :---: | :---: | :---: | --- |
| Raw ReAct (`top_k=0`) | `genes` (23) | 100% | 60% | 60% | 20% | 40% (2/5) | Fits inside 32K context |
| Raw ReAct (`top_k=0`) | `disney` (104) | 100% | 0% | 0% | 0% | 0% (0/5) | 5/5 HTTP 400 overflow (aggravated by G3 `RunnableConfig` leak) |
| Raw ReAct (`top_k=0`) | `hockey` (206) | 100% | 0% | 0% | 0% | 0% (0/5) | 5/5 HTTP 400 overflow (aggravated by G3 `RunnableConfig` leak) |
| Built-in Dense (`top_k=20`) | 15 samples | 86.7% | 46.7% | 26.7% | 26.7% | 20.0% (3/15) | Affected by G3 (`mcp 2.4.1`) |

### v1 24-Sample Comparison (`top_k=20`, pre-schema-fix)

| Metric | `baseline_dense` (v1) | `hybrid_rrf_compact` (v1) | Notes |
| --- | :---: | :---: | --- |
| Shortlist Recall@20 | 87.5% (21/24) | 95.8% (23/24) | |
| Tool / ArgN / ArgV Acc | 33.3% / 20.8% / 20.8% | 66.7% / 37.5% / 25.0% | 29.2 pp `Tool → ArgN` drop caused by G3 |
| Grounded Acc (Qwen self-judge) | 16.7% (4/24) | 20.8% (5/24) | |
| EmptyCalls (`{}`) | 30 / 52 (`empty_args`: 3) | 28 / 50 (`empty_args`: 4, `wrong_arg_names`: 3) | Reclassified by updated `analyze_subtask2.py` |
| Runtime Errors / Crashes | 9 / 24 | 5 / 24 | Mostly list-arg `ValidationError` caused by G3 |

Archived v1 artifacts: [`baseline_5sample_raw/`](baseline_5sample_raw/) · [`baseline_5sample_topk20/`](baseline_5sample_topk20/) · [`mini_dev_baseline_dense/`](mini_dev_baseline_dense/) · [`mini_dev_hybrid_rrf_compact/`](mini_dev_hybrid_rrf_compact/)

---

## 3. Code & Verification Scripts

- [`agent/mcp_schema_fix.py`](../../agent/mcp_schema_fix.py) — `SchemaSafeMCPToolWrapper`: fixes `input_schema` (`mcp 2.x`) / `inputSchema` (`mcp 1.x`), 0-arg `BaseModel`, and optional defaults.
- [`agent/hybrid_shortlister.py`](../../agent/hybrid_shortlister.py) — Layer 2: pure-Python BM25Okapi + `all-MiniLM-L6-v2` dense embeddings + RRF fusion + utility tool pinning.
- [`agent/compact_observation.py`](../../agent/compact_observation.py) — Layer 3: query-aware JSON observation compaction with match-first priority, `matched_count` tracking, >50% DF common-word filtering, exact numeric summaries, and head/tail sampling.
- [`agent/subtask2_agent.py`](../../agent/subtask2_agent.py) — LangGraph ReAct agent wiring Layers 2 & 3 with LangChain token-usage extraction.
- [`scripts/run_subtask2_experiment.py`](../../scripts/run_subtask2_experiment.py) — Experiment runner (`baseline_raw`, `baseline_dense`, `hybrid_rrf`, `hybrid_rrf_compact`) with `config.json` provenance & normalized SHA-256 hashes.
- [`scripts/analyze_subtask2.py`](../../scripts/analyze_subtask2.py) — Computes Recall@k, Tool / ArgN / ArgV / Grounded accuracy, `EmptyCalls`, `empty_args` vs `wrong_arg_names` taxonomy, and compaction savings (supports `--eval-file`).
- [`scripts/verify_mcp_schemas.py`](../../scripts/verify_mcp_schemas.py) — 12 unit assertions + live Docker MCP schema verification across 333 tools.
- [`scripts/test_compact_observation.py`](../../scripts/test_compact_observation.py) — 7 unit tests for `compact_observation` (including 10/20/100-match and common-word cases).
- [`data/mini_dev/shared_mini_dev.json`](../../data/mini_dev/shared_mini_dev.json) — Team's shared 25-question Capability 2 `mini_dev` set (0 overlap with `final`).
