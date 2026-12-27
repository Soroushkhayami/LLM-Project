# Subtask 1: baseline on the 25 shared `mini_dev` questions

VAKRA's default ReAct agent with `Qwen/Qwen2.5-7B-Instruct-AWQ`, temperature 0, `--top-k-tools 40`, 300 s limit per question. All settings are in `mini_dev_config.json`. The model ran on Colab and the VAKRA tools on a laptop, not on the Azure VM.

## Grounded answer (Gnd), the main metric

From VAKRA's official evaluator with the judge `openai/gpt-oss-120b` on Groq and `--k 1`:

| Style | Questions | Passed | Gnd |
| :--- | :---: | :---: | :---: |
| SLOT | 12 | 2 | 16.7% |
| SEL | 13 | 2 | 15.4% |
| **All** | **25** | **4** | **16.0%** |

- **Passed:** `beer_factory`, `codebase_comments`, `menu`, `mondial_geo`.
- **No final answer:** 14 questions timed out or crashed, so they score zero.
- **`cars` is debatable:** the model answered "USA" and the reference is `USA, USA, USA, USA`. The judge marked it wrong because the list is not repeated. We keep the official score.
- **Judge errors:** none.
- **Replay errors:** the evaluator reports 65 failed reference calls across all 25 questions. In 63 of them the reference uses the argument `data` where the tools expect `data_label`; the other 2 pass an unresolved `$SELECT_COL_0$`. This does not change the scores: for capability 1 the evaluator compares against the tool responses stored in the dataset, not the replayed ones.

Settings, per-question judgments and errors are in `mini_dev_eval/`.

## Tool / ArgN / ArgV

From VAKRA's `scripts/error_analysis_script.py`. A question passes only when all its reference calls pass; call order is ignored.

| Style | Questions | Tool | ArgN | ArgV | Ended without error |
| :--- | :---: | :---: | :---: | :---: | :---: |
| SLOT | 12 | 1 | 0 | 0 | 4 |
| SEL | 13 | 2 | 0 | 0 | 7 |
| **All** | **25** | **3** | **0** | **0** | **11** |

Counted per reference call instead (68 calls, setup calls excluded): Tool 14, ArgN 8, ArgV 6.

## What went wrong

**1. Timeouts: 13 questions.** VAKRA saves no tool calls for a question that times out, so all 13 score zero even if some calls were right.

- 6 had no server error: `book_publishing_company`, `coinmarketcap`, `computer_student`, `disney`, `european_football_1`, `university`. The model answered 20 to 45 times in 300 s without finishing. `disney` needs only a filter and a count. The log does not record the arguments, so we cannot say which calls were repeated.
- 7 also had one HTTP 524: `address`, `airline`, `authors`, `bike_share_1`, `law_episode`, `olympics`, `shakespeare`. One request took about 125 s, Cloudflare cut it off, and the client then waited 120 s before retrying. That used most of the 300 s, so these scores partly reflect the setup and not only the model. The likely cause is a very long model reply, but the reply text was not saved.

**2. The last step is skipped.** The model reads the answer from the preview in a tool result and never calls the retrieval tool.

- `beer_factory` and `mondial_geo`: the answer is right, but the reference retrieval calls are missing.
- `music_tracker`: the filter call is fully correct, but previews show only 3 values, so the answer lists 3 releases out of 55.

**3. Wrong argument names or values.**

- `talkingdata`: filtered on `"Finance"` instead of `"Financial Information"` and answered 2208 instead of 496.
- `world_development_indicators`: used `column` instead of `key_name`, and `"1993"` instead of the full text stored in the column.
- `restaurant`: 23 tool calls, starting with empty `filter_data` calls, then a made-up average of 3.5 (reference: 2.30).
- `soccer_2016`: the filter was right, but `select_unique_values` kept failing and the model guessed the result.

**4. Badly formed calls.** `books` crashed because the arguments were not a valid object. `world` returned `<tool_call>` text as its final answer and ran no tool.

**ArgN is strict.** `menu` made both required calls and gave the right answer, but fails ArgN because the reference also lists `distinct` and `limit`, which the tool did not need.

## What this suggests for Layers 3 and 4

1. **Loop and length limits (Layer 4):** stop repeated calls and cap reply length. Timeouts are the largest group.
2. **Final retrieval check (Layer 4):** do not accept an answer taken from a 3-value preview when more records exist.
3. **Schema and value grounding (Layer 3):** show exact argument names and real column values before each call.
4. **Output-format guard (Layer 4):** send unexecuted `<tool_call>` text back to the tool executor.

Build them one at a time and measure each on these 25 questions.

## How the run was done

- The Colab tunnel dropped during the first run. The 9 questions finished before that were kept, and the other 16 were run again with the same settings. The second part had no connection loss.
- Reproduce with `bash scripts/run_subtask1_mini_dev.sh`; scores per question are in `mini_dev_scores.json`.
- Run the official evaluator with `bash scripts/evaluate_subtask1_mini_dev.sh`.
- The `final` set was not run.
