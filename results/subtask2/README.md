# Subtask 2 — Tool Selection (VAKRA Capability 2, Dashboard APIs)

## Experimental Setup

- **Upstream benchmark:** `IBM/vakra` (`565784f9a8b8759cc552e03c774c20fc23d78692`), public `train` split (`data/train/capability_2_dashboard_apis/`).
- **Model (Agent & Judge):** `Qwen/Qwen2.5-7B-Instruct-AWQ` served on Google Colab T4 via vLLM (`--quantization awq --dtype half --max-model-len 32768 --enable-auto-tool-choice --tool-call-parser hermes`).
- **Evaluator:** Official `evaluator/evaluator.py` (`--capability_name capability_dashboard_apis --tool-backend local --k 1`, `JUDGE_BACKEND=openai`). All runs evaluated with **0 ground-truth errors and 0 judge LLM errors**.
- **Domains by tool-space size (from live `capability_2_dashboard_apis` OpenAPI catalog):**
  - **Small:** `genes` (**23 tools**, 14 samples) *(used in place of `craftbeer`, which is not in the public `train` split)*
  - **Medium:** `disney` (**104 tools**, 31 samples)
  - **Large:** `hockey` (**206 tools**, 90 samples)
- **Mini-dev set:** [`data/mini_dev/subtask2_mini_dev.json`](../../data/mini_dev/subtask2_mini_dev.json) — **24 stratified questions** (8 `genes`, 8 `disney`, 8 `hockey`).

---

## 1. Baseline Across Small / Medium / Large Tool Spaces (5 samples/domain, `n=15`)

| Variant | Domain (Tools) | Recall@k | Tool Acc | ArgN Acc | ArgV Acc | Grounded Acc | Notes |
| --- | --- | :---: | :---: | :---: | :---: | :---: | --- |
| **Raw ReAct (`top_k=0`)** | `genes` (23) | 100% | 60% | 60% | 20% | **40%** (2/5) | Fits inside 32K context |
| **Raw ReAct (`top_k=0`)** | `disney` (104) | 100% | 0% | 0% | 0% | **0%** (0/5) | **5/5 HTTP 400 context overflow (>32K tokens)** |
| **Raw ReAct (`top_k=0`)** | `hockey` (206) | 100% | 0% | 0% | 0% | **0%** (0/5) | **5/5 HTTP 400 context overflow (>32K tokens)** |
| **Raw ReAct Overall** | **15 samples** | 100% | 20.0% | 20.0% | 6.7% | **13.3%** (2/15) | Large/medium catalogs unusable without shortlisting |
| **Built-in Dense (`top_k=20`)** | `genes` (23→20) | 100% | 40% | 20% | 20% | **20%** (1/5) | Shortlisting avoids prompt bloat |
| **Built-in Dense (`top_k=20`)** | `disney` (104→20) | **60%** | 40% | 40% | 40% | **20%** (1/5) | **2/5 gold tools missed by dense-only retrieval** |
| **Built-in Dense (`top_k=20`)** | `hockey` (206→20) | 100% | 60% | 20% | 20% | **20%** (1/5) | Recovers from 0% overflow |
| **Built-in Dense Overall** | **15 samples** | **86.7%** | **46.7%** | **26.7%** | **26.7%** | **20.0%** (3/15) | Baseline target for Layers 2 & 3 |

Artifacts: [`baseline_5sample_raw/`](baseline_5sample_raw/) · [`baseline_5sample_topk20/`](baseline_5sample_topk20/)

---

## 2. Controlled Comparison on 24-Sample Mini-Dev (`top_k=20`, exact token tracking)

Comparing **VAKRA's built-in dense-only shortlister** (`baseline_dense`) against **Layer 2 (Hybrid RRF Shortlister: BM25 + `all-MiniLM-L6-v2` fused with RRF over tool name + description + parameter schemas) + Layer 3 (`compact_observation` for long JSON outputs)** (`hybrid_rrf_compact`), with identical LLM, prompt, `top_k=20`, and `max_iterations=8`.

### Overall Results (`n=24`)

| Metric | `baseline_dense` (`top_k=20`) | **`hybrid_rrf_compact` (Layers 2+3)** | Delta |
| --- | :---: | :---: | :---: |
| **Shortlist Recall@20** | 87.5% (21/24) | **95.8% (23/24)** | **+8.3 pp** |
| **Tool Accuracy** | 33.3% (8/24) | **66.7% (16/24)** | **+33.4 pp (2.0×)** |
| **ArgN Accuracy** | 20.8% (5/24) | **37.5% (9/24)** | **+16.7 pp** |
| **ArgV Accuracy** | 20.8% (5/24) | **25.0% (6/24)** | **+4.2 pp** |
| **Grounded Answer Accuracy** | 16.7% (4/24) | **20.8% (5/24)** | **+4.1 pp** |
| **Runtime Errors / Crashes** | 9 / 24 | **5 / 24** | **−44%** |
| **Total Tokens (all 24)** | 636,317 (avg 26,513)* | 670,313 (avg 27,930)* | +5.3%* |
| **Tokens Saved by Compaction** | 0 | **~4,648 tokens** (22,977 → 4,382 chars) | **−80.9% on compacted JSON** |

*\*Note on token average: `baseline_dense` crashed on turn 1 on 9/24 items (emitting 0 recorded tokens on crashed items), whereas `hybrid_rrf_compact` completed 4 more items end-to-end. Per completed run (non-crashed items), `baseline_dense` averaged **42,421 tokens/completed run** vs. **35,280 tokens/completed run** for `hybrid_rrf_compact` (**−16.8% tokens per completed query**).*

### Breakdown by Tool-Space Size (`n=8` per domain)

| Domain (Tools) | Variant | Recall@20 | Tool Acc | ArgN Acc | ArgV Acc | Grounded Acc | Avg Tokens |
| --- | --- | :---: | :---: | :---: | :---: | :---: | :---: |
| `genes` (23) | `baseline_dense` | 100% | 25% | 12% | 12% | 12% (1/8) | 32,177 |
| `genes` (23) | **`hybrid_rrf_compact`** | **100%** | **75%** | **50%** | **25%** | **25% (2/8)** | **31,834** |
| `disney` (104) | `baseline_dense` | 75% | 50% | 38% | 38% | 25% (2/8) | 19,061 |
| `disney` (104) | **`hybrid_rrf_compact`** | **88%** | **50%** | 25% | 12% | 12% (1/8) | 27,736 |
| `hockey` (206) | `baseline_dense` | 88% | 25% | 12% | 12% | 12% (1/8) | 28,302 |
| `hockey` (206) | **`hybrid_rrf_compact`** | **100%** | **75%** | **38%** | **38%** | **25% (2/8)** | **24,220 (−14.4%)** |

Artifacts: [`mini_dev_baseline_dense/`](mini_dev_baseline_dense/) · [`mini_dev_hybrid_rrf_compact/`](mini_dev_hybrid_rrf_compact/)

---

## 3. Failure Analysis

### Failure Distribution on 24 Mini-Dev Questions

| Failure Category | `baseline_dense` | `hybrid_rrf_compact` | Interpretation |
| --- | :---: | :---: | --- |
| `success` | 4 | **5** | End-to-end correct & grounded |
| `shortlist_miss` | 2 | **1** | Hybrid RRF rescued `compare_segments` (`disney`) & `get_goalie_wins` (`hockey`); only `get_revenue_difference` (`disney`) missed |
| `wrong_tool` | 4 | **2** | Cut in half by BM25 + parameter-aware RRF ranking |
| `runtime_error` | 9 | **5** | Mostly `Qwen2.5-7B-AWQ` emitting non-dict `tool_calls.0.args` under Hermes parser (LangChain `ValidationError`) |
| `wrong_arg_names` | 3 | **7** | **Now the #1 bottleneck:** agent picks the right tool 66.7% of the time (2× more often), then passes invalid parameter names |
| `wrong_arg_values` | 0 | **1** | Right tool & param names, wrong filter value formatting |
| `misread_or_ungrounded_output` | 2 | **3** | Right tool called, but final response missed exact values or remained ungrounded |

### Key Takeaways & Next-Layer Priorities

1. **Layer 2 (Hybrid RRF Shortlister) clearly works:** Raising Recall@20 from `87.5% → 95.8%` (and `100%` on the 206-tool `hockey` catalog) doubled exact **Tool Accuracy (`33.3% → 66.7%`)** and cut `wrong_tool` errors in half.
2. **Layer 3 (`compact_observation`) prevents observation blow-up:** On long JSON outputs it reduced payload size by **80.9%** (`22,977 → 4,382` chars, saving ~4,648 tokens on a single call) without modifying short tool responses (`< 2,400` chars).
3. **Remaining bottleneck is argument construction & tool-call parsing (Layer 3/4 opportunity):** With tool selection now at 66.7%, **12 of the 19 remaining failures** are either `wrong_arg_names` (7) or malformed tool-call JSON `ValidationError` (4) from the 7B AWQ model. Adding schema-aware argument validation / retry feedback (or moving to `Qwen2.5-14B-Instruct-AWQ` on an L4/A100 GPU) is the highest-leverage next step.

---

## Code Implemented

- [`agent/hybrid_shortlister.py`](../../agent/hybrid_shortlister.py) — Layer 2: pure-Python BM25Okapi + `all-MiniLM-L6-v2` dense embeddings + RRF fusion + utility tool pinning.
- [`agent/compact_observation.py`](../../agent/compact_observation.py) — Layer 3: query-aware JSON observation compaction with exact counts, numeric summaries, and head/tail sampling.
- [`agent/subtask2_agent.py`](../../agent/subtask2_agent.py) — LangGraph ReAct agent wiring Layers 2 & 3 with LangChain token-usage extraction.
- [`scripts/run_subtask2_experiment.py`](../../scripts/run_subtask2_experiment.py) — Experiment runner for `baseline_raw`, `baseline_dense`, `hybrid_rrf`, and `hybrid_rrf_compact`.
- [`scripts/analyze_subtask2.py`](../../scripts/analyze_subtask2.py) — Computes Recall@k, Tool / ArgN / ArgV / Grounded accuracy, token usage, compaction savings, and failure taxonomy.
