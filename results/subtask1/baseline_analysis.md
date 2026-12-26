# Subtask 1: API Chaining (VAKRA Capability 1 — BI APIs)

**Model:** `Qwen/Qwen2.5-7B-Instruct-AWQ` (vLLM on Colab T4, `max-model-len=16384`)  
**Harness:** VAKRA default ReAct runner (`benchmark_runner.py`, `--capability_id 1`, 5 samples per domain, `train` split)

## 1. Execution Summary

| Domain | API Style | Total | Runner `success` | Runner `error` | Manual grounded-answer review (not official) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `soccer_2016` | SEL | 5 | 4 | 1 | 0 / 5 (raw tool calls, loops, format mismatch) |
| `genes` | SLOT | 5 | 3 | 2 | 0 / 5 (raw JSON/tool calls, arg errors, timeouts) |

*Raw runner outputs and tool-shortlist metadata are stored alongside this file. The retained `run.log` covers `genes`; no matching final runner log for `soccer_2016` is retained.*

## 2. Failure Analysis

1. **Argument Schema & Value Errors (`ArgN` / `ArgV` — dominant in SLOT / `genes`)**
   * The model repeatedly struggled to format arguments for generic tools like `filter_data` (e.g., passing unexpected `config` / `kwargs` structures) and apologized in prose before emitting raw JSON tool calls instead of executing them.
   * On `soccer_2016` #5 (`2008/4/18`), 9 consecutive `select_data_equal_to` calls failed to match the database date format, causing a false-negative answer ("does not exist in the dataset").

2. **Unparsed Tool Calls & Premature Termination**
   * In multiple `success` runs (`soccer_2016` #2, #4; `genes` #1, #2, #3), the agent emitted raw `<tool_call>` tags or markdown JSON blocks as its **final answer** instead of triggering actual tool execution via the API.

3. **Runaway Loops & Context Overflow**
   * `soccer_2016` #2 executed **32 tool calls** without converging.
   * `soccer_2016` #3 exceeded the 16,384-token context window (`16385` input tokens) and crashed with HTTP 400.

4. **Latency / Infrastructure Timeouts**
   * `genes` #4 and #5 hit the 300s agent timeout (partly exacerbated by Cloudflare tunnel HTTP 524 retries).

## 3. Proposed Fixes for Layer 3 & Layer 4

### Layer 3 (Schema-Grounded Scratchpad, Entity Disambiguation, Compaction)
* **Schema-Grounded Scratchpad:** Inject a compact, exact parameter signature (required keys, types, and 1–2 example values) for the active tool directly before each step to eliminate `ArgN`/`config` formatting mistakes on SLOT tools.
* **Entity & Format Disambiguation:** Peek at sample column values (e.g., date formats like `2008-04-18` vs `2008/4/18` or categorical strings) before calling `select_data_equal_to` / `filter_data`.
* **Observation Compaction:** Truncate/summarize large intermediate tool outputs and keep only handles + schema summaries in context to prevent 16k+ token overflows.

### Layer 4 (Self-Verifier)
* **Output-Format Guard:** Before accepting a final response, check for unexecuted `<tool_call>` tags or JSON blocks; if present, force one corrective turn or route back to the tool executor.
* **Loop & Grounding Check:** Cap repeated identical tool calls (e.g., >3 identical `filter_data` calls) and verify that claims like "no record exists" are backed by a valid, non-empty schema query rather than a failed format match.


## 4. Metric & Log Clarification
- **Runner `success` ≠ correct answer:** `success` only indicates the agent loop exited without an exception or timeout. The `0/5` grounded-answer figures above are manual reviews, not official judge scores.
- **Custom deterministic Tool / ArgN / ArgV comparison (not official VAKRA metrics):** Prediction UUIDs were matched to the VAKRA train-split reference traces. Ground-truth `initialize_active_data` setup calls were excluded; remaining calls were aligned by sequence position, and missing/extra calls count as incorrect. Tool is an exact tool-name match. ArgN is the count of shared argument keys divided by the union of keys. ArgV is exact JSON-value equality among shared keys, so it is conditional on an argument-name match. Counts are micro-aggregated across aligned call positions.

  | Domain | Tool | ArgN | ArgV |
  | :--- | :---: | :---: | :---: |
  | `soccer_2016` (SEL) | 4 / 77 (5.2%) | 6 / 232 (2.6%) | 2 / 6 (33.3%) |
  | `genes` (SLOT) | 3 / 19 (15.8%) | 1 / 57 (1.8%) | 0 / 1 (0.0%) |

  These are custom raw-trace comparisons, not scores emitted by the official evaluator. In particular, the ArgV denominators are small because only values under matching argument names are compared. The `*_tools.json` sidecars contain tool-shortlist metadata; the comparisons use `sequence.tool_call` from the main result JSON files.
- **Official evaluator status:** The official scorer deterministically checks tool-response exact matches, then uses LLM judges for answer correctness and groundedness (groundedness K=3 by default). This run did not use the official evaluator because no judge credentials are configured in the VAKRA checkout. Its output does not provide separate Tool / ArgN / ArgV scores.
- **Final log mapping:** The retained `run.log` is the final `genes` run. Earlier failed retry logs and the empty `_v2.log` were removed; a final matching `soccer_2016` runner log is not present.
