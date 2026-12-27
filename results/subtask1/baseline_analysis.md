# Subtask 1: API Chaining (VAKRA Capability 1 — BI APIs)

**Model:** `Qwen/Qwen2.5-7B-Instruct-AWQ` (vLLM on Colab T4, `max-model-len=16384`)  
**Harness:** VAKRA default ReAct runner (`benchmark_runner.py`, `--capability_id 1`, 5 samples per domain, `train` split)

> **Status:** This is the initial 10-question test on `soccer_2016` and `genes`. These questions are not in the team's shared `mini_dev` set, so the scores cannot be compared with other subtasks. The baseline on the 25 shared questions is in `mini_dev_analysis.md`.

## 1. Execution Summary

| Domain | API Style | Total | Runner `success` | Runner `error` | Manual grounded-answer review (not official) |
| :--- | :---: | :---: | :---: | :---: | :---: |
| `soccer_2016` | SEL | 5 | 4 | 1 | 0 / 5 (raw tool calls, loops, wrong next tool) |
| `genes` | SLOT | 5 | 3 | 2 | 0 / 5 (raw JSON/tool calls, arg errors, timeouts) |

*Raw runner outputs and tool-shortlist metadata are stored alongside this file. The retained `run.log` covers `genes`; no matching final runner log for `soccer_2016` is retained.*

## 2. Failure Analysis

1. **Argument Schema & Value Errors (`ArgN` / `ArgV` — dominant in SLOT / `genes`)**
   * The model repeatedly struggled to format arguments for generic tools like `filter_data` (e.g., passing unexpected `config` / `kwargs` structures) and apologized in prose before emitting raw JSON tool calls instead of executing them.
   * On `soccer_2016` #2 (matches in 2008), the first call compared `Match_Date` with the bare year `"2008"` instead of a full date. It also passed `column_name` where the tool expects `key_name`, so the value format is not the only cause of the failure.

2. **Wrong Next Tool (`Tool`, seen in SEL / `soccer_2016`)**
   * On `soccer_2016` #5, the first call used the right date (`2008-04-18`) and matches the reference call exactly. The next reference step is `get_Player_Player_Names`. Instead, the model kept calling `select_data_equal_to` (9 calls in total), mostly on the man-of-the-match column with guessed values (`"True"`, `2`, `1`), and then wrongly answered that no such player exists.

3. **Unparsed Tool Calls & Premature Termination**
   * In multiple `success` runs (`soccer_2016` #2, #4; `genes` #1, #2, #3), the agent emitted raw `<tool_call>` tags or markdown JSON blocks as its **final answer** instead of triggering actual tool execution via the API.

4. **Runaway Loops & Context Overflow**
   * `soccer_2016` #2 executed **32 tool calls** without converging.
   * `soccer_2016` #3 exceeded the 16,384-token context window (`16385` input tokens) and crashed with HTTP 400.

5. **Latency / Infrastructure Timeouts**
   * `genes` #4 and #5 hit the 300s agent timeout (partly exacerbated by Cloudflare tunnel HTTP 524 retries).

## 3. Proposed Fixes for Layer 3 & Layer 4

### Layer 3 (Schema-Grounded Scratchpad, Entity Disambiguation, Compaction)
* **Schema-Grounded Scratchpad:** Inject a compact, exact parameter signature (required keys, types, and 1–2 example values) for the active tool directly before each step to eliminate `ArgN`/`config` formatting mistakes on SLOT tools.
* **Entity & Format Disambiguation:** Peek at sample column values (e.g., that `Match_Date` holds full dates like `2008-04-18`, not a bare year like `2008`, or the exact categorical strings) before calling `select_data_equal_to` / `filter_data`.
* **Observation Compaction:** Truncate/summarize large intermediate tool outputs and keep only handles + schema summaries in context to prevent 16k+ token overflows.

### Layer 4 (Self-Verifier)
* **Output-Format Guard:** Before accepting a final response, check for unexecuted `<tool_call>` tags or JSON blocks; if present, force one corrective turn or route back to the tool executor.
* **Loop & Grounding Check:** Cap repeated identical tool calls (e.g., >3 identical `filter_data` calls) and verify that claims like "no record exists" are backed by a valid, non-empty schema query rather than a filter on a guessed value.


## 4. Metric & Log Clarification
- **Runner `success` ≠ correct answer:** `success` only indicates the agent loop exited without an exception or timeout. The `0/5` grounded-answer figures above are manual reviews, not official judge scores.
- **Tool / ArgN / ArgV (VAKRA's `scripts/error_analysis_script.py`):** The script ignores call order and checks whether each reference call was made. A question counts as passed only when all its reference calls pass. Eghbalkurdi ran it on these 10 results and reported the scores below in the issue; our own run with `scripts/subtask1_mini_dev.py` gives the same numbers:

  | Questions | Tool | ArgN | ArgV |
  | :---: | :---: | :---: | :---: |
  | 10 | 1 / 10 | 0 / 10 | 0 / 10 |

  These replace our earlier position-based comparison, which gave different numbers. The script needs no judge model: pass a file containing `{"domains": {}}` as `--results-file`.
- **Official evaluator status:** The official scorer deterministically checks tool-response exact matches, then uses LLM judges for answer correctness and groundedness (groundedness K=3 by default). This run did not use the official evaluator because no judge credentials are configured in the VAKRA checkout. Its output does not provide separate Tool / ArgN / ArgV scores.
- **Final log mapping:** The retained `run.log` is the final `genes` run. Earlier failed retry logs and the empty `_v2.log` were removed; a final matching `soccer_2016` runner log is not present.
