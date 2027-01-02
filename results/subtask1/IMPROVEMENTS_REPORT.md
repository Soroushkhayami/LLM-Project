# Subtask 1: every change we made, and what came of it

Source for the final report. Written 1 January 2027 by Mohammadreza Babaei, with Claude Code, in the What / Why / Reference / Experience / Result form [asked for in issue 1](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8158564653). IDs are those of the shared `report/improvement-log.md`.

## 1. Summary

**Only after the `mcp` version fix did the score rise clearly: Gnd 4 to 11 of 25.** The four mechanisms and the `max_tokens` limits did not raise official Gnd. A limit of 1024 removed both remaining timeouts.

| ID | Change | Official Gnd, before → after | Tool | Timeouts | Verdict |
|---|---|---|---|---|---|
| G3 | `mcp` 2.4.0 → 1.30.0 | **4 → 11** | 3 → 8 | 13 → 2 | Keep. Required for every run |
| S1-7 | Loop limit | 11 → 10 | 8 → 8 | 2 → 2 | No effect shown. Optional safety net |
| S1-4 | Full-result check | 11 → 10 | 8 → 8 | 2 → 2 | No gain in Gnd. More correct lists on 30 extra questions (section 5) |
| S1-5 | Text tool call check | 10 → 10 | 8 → 8 | 2 → 2 | Never triggered, so its benefit is unknown |
| S1-6 | Argument value hints | 10 → 9 | 8 → 8 | 2 → 1 | Model uses the values, no gain in Gnd |
| S1-3 | `max_tokens` 1024 | 10 → 10 | 8 → 8 | **2 → 0** | Best tested limit. Saves time, not points |
| S2-2 | `compact_observation` | - | - | - | **Pending**, not built (section 9) |

- All numbers are out of 25 questions. ArgN and ArgV are 0 before and after every change (reason in section 2).
- The drops of one point in S1-7 and S1-4 come from one question with the same answer and another verdict, `olympics`.
- The "before" value differs (11 or 10) because the runs used different baselines. See section 2.

## 2. How to read the numbers

**Setup of every run.** The 25 shared `mini_dev` questions (12 SLOT, 13 SEL), `Qwen/Qwen2.5-7B-Instruct-AWQ` on vLLM, temperature 0, 40 tools, 300 s per question, VAKRA commit `0e42cfd`, one run per setting. VAKRA's files and metrics are unchanged. No mechanism uses reference answers at run time. Each mechanism was tested alone. Questions from the `final` set were not run; only their IDs were read, to keep them out of the training-data tests.

**Three kinds of result, never mixed:**

| Label | Meaning |
|---|---|
| **Official** | VAKRA's own scripts on a real model run. Tool, ArgN, ArgV from `error_analysis_script.py`; Gnd from `evaluator.py` with `gpt-oss-120b` and `--k 1` |
| **Unofficial** | Our own count on a real model run |
| **Offline** | Tests without the real model: scripted model, replay of saved replies, or reference paths. They test the code, not the benefit |

**Baselines (official).** All use `mcp` 1.30.0 except the first.

| Baseline | Folder | Gnd (SLOT, SEL) | Tool | Timeouts | Compared with |
|---|---|---|---|---|---|
| Old, `mcp` 2.4.0 | `mini_dev/` | 4 (2, 2) | 3 (1, 2) | 13 | G3 |
| Colab, 28 Dec | `mcp1/baseline/` | 11 (6, 5) | 8 (6, 2) | 2 | G3, S1-7, S1-4 |
| Kaggle 3 | `mcp1/kaggle_session_3/baseline_kaggle/` | 10 (6, 4) | 8 (6, 2) | 2 | S1-5 |
| Kaggle 4 | `mcp1/kaggle_session_4/baseline_kaggle/` | 10 (6, 4) | 8 (6, 2) | 2 | S1-6, S1-3 |

**The judge is not stable.** It changed its verdict on an identical saved prediction twice: `olympics` (S1-4) and `mondial_geo` (S1-6). The Colab and Kaggle baselines differ only in `olympics`, where the answer, 404, is the same. So a difference of one point in Gnd means nothing here.

**Why ArgN and ArgV are always 0:**
- The scorer wants exactly the argument names of the reference, including optional ones such as `distinct` and `limit`. The model usually leaves them out. In all 8 questions of the new baseline that pass Tool, this is the only reason for ArgN 0.
- ArgV cannot pass when ArgN fails.
- In 8 of the 13 SEL questions the reference needs a `get_...` tool that the model is never shown. The runner reads the tool list before `get_data` adds these tools. The questions are `authors`, `beer_factory`, `bike_share_1`, `book_publishing_company`, `cars`, `shakespeare`, `soccer_2016` and `world`. They cannot pass Tool, whatever the model does. **This is not fixed** and needs a team decision. The same holds for `soccer_2016` #5 of the first 10-question test: the next reference step, `get_Player_Player_Names`, was not in the list of tools shown, so "wrong next tool" in `baseline_analysis.md` is not the full explanation.

## 3. G3. MCP version fix

**What:** `mcp` 2.4.0 replaced by 1.30.0 in the VAKRA environment, and the 25 questions run again as a new baseline. No VAKRA file was changed.
- Package lists: `mcp1/pip_freeze_before.txt`, `mcp1/pip_freeze.txt`
- Tool check: `scripts/mcp1/check_tools.py`, with its output in `mcp1/tools_before.json` and `mcp1/tools_after.json`
- Run and scoring: `scripts/mcp1/run.sh`, `runner.py`, `manage.py`, `evaluate.sh`
- Results: `mcp1/baseline/`. The old results in `mini_dev/` and `mini_dev_eval/` are unchanged.

**Why:** with `mcp` 2.x the model never saw the real argument names.
- Example from `tools_before.json`: the server defines `data_label`, `key_name`, `start_index`, `end_index` for `transform_data_to_substring`. The model was shown `args`, `config`, `kwargs`.
- Example question, `world`: "What is the GNP of the country where district "Entre Rios" belongs?" The old answer is four tool calls written as text, each with an invented `"config": {}` and with `column_name`, which VAKRA does not use. No tool ran.

**Reference:**
- VAKRA's [`agents/mcp_tool_wrapper.py`](https://github.com/IBM/vakra/blob/0e42cfd095692ea95248c8bd7afab963a0ba865b/agents/mcp_tool_wrapper.py) (line 125) reads `inputSchema`.
- The [migration guide of the MCP Python SDK](https://github.com/modelcontextprotocol/python-sdk/blob/main/docs/migration.md) says that version 2 renamed `inputSchema` to `input_schema`. Both sources were checked.
- This is a bug fix, so no paper is needed. Eghbalkurdi found the cause. The comparison of all tools in `check_tools.py` is our **Own Idea**.

**Experience:**
- *First explanation, wrong:* we thought the model invents argument names. `mini_dev_analysis.md` and `max_tokens_1024_test/comparison.md` still say this. They describe the old runs and are kept unchanged; this section replaces that explanation.
- *Worked:* changing one package. The change also installed two dependencies (`httpx-sse`, `pydantic-settings`).
- *Found on the way:* the hidden `get_...` tools (section 2).
- *Limits:* the old and the new run come from different Colab sessions, and each was done once on 25 questions. So part of the difference can come from the session or from chance. The check of the argument names does not depend on the session or the model.
- *Old results:* kept as a record of the `mcp` problem. Because of the version mismatch, they are no longer the main basis for comparison.

**Result (official):**

| | `mcp` 2.4.0 | `mcp` 1.30.0 |
|---|---|---|
| **Gnd** (SLOT, SEL) | 4 (2, 2) | **11 (6, 5)** |
| Tool (SLOT, SEL) | 3 (1, 2) | 8 (6, 2) |
| ArgN / ArgV | 0 / 0 | 0 / 0 |
| Timeouts | 13 | 2 |
| Questions with HTTP 524 | 7 | 1 |
| Crashes | 1 (`books`) | 0 |
| Seconds per question, mean | 193 | 51 |

- Better: `address`, `books`, `disney`, `european_football_1`, `law_episode`, `olympics`, `university`, `world`. Worse: `menu`. Exact McNemar test: p = 0.04 for Gnd, p = 0.001 for timeouts. Against the Kaggle baselines it is 7 better and 1 worse, p = 0.07.
- *Offline:* tools shown with wrong argument names fell from 446 of 446 to 0 of 446.
- *Unofficial:* 0 of the 95 tool calls in the new run have an unknown argument name.

## 4. S1-7. Loop limit

**What:** a tool call that cannot give anything new is not run. The model gets the earlier result again with a short note. After two such replies, the third one closes the tools. The 15th reply has no tools either.
- Code: `scripts/mcp1/loop_limit.py`, `scripts/mcp1/run_loop_limit.sh`
- Results: `mcp1/loop_limit/` (actions in `loop_limit.jsonl`), details in [its notes](mcp1/loop_limit/NOTES.md)

**Why:** 33 of the 95 calls in the new baseline were useless, in 5 questions, and all 5 had Gnd 0.
- Example, `book_publishing_company`: "Among all employees, who have job level greater than 200. State the employee name and job description."
- `mcp1/baseline/replies.jsonl` shows the filter `employee_job_lvl > 200` applied to `retrieved_employee_1`, then to `filtered_employee_1`, `filtered_employee_2` and so on up to `filtered_employee_21`. 21 of its 22 calls were useless, and it ended in a timeout.

**Reference:** none tests VAKRA.

| Source | What it shows | Difference from our case |
|---|---|---|
| [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648) | A loop guard did not change success. In 308 of the 360 episodes where it acted, the model sent the blocked call again | Simulated tools with injected errors, other quantization (Q4_K_M). Qwen2.5-7B repeated 0 of 30 failed calls there; in our runs it does repeat |
| [Focused ReAct](https://arxiv.org/abs/2410.10779) | Stopping at a repeated action, together with repeating the question: Llama 3.1 8B rose from 14.0% to 23.3% | 150 HotPotQA questions. The two changes were not tested apart |
| [OpenDev](https://arxiv.org/abs/2603.05344) | Same tool and arguments 3 times in the last 20 calls: a warning, then a pause | Coding agent, and a person decides after the pause. This part was not measured |
| [Runaway is Ashamed, But Helpful](https://arxiv.org/abs/2505.17616) | Early exit cuts redundant steps by about 50 to 70%, with a small loss of success | Simulated household and science worlds |
| [ReAct](https://arxiv.org/abs/2210.03629) | Names repeated thoughts and actions as a frequent error | Larger model, question answering |

**Own Idea:** the "same filter" and "same sort" rules, which follow a table through its earlier tables, and the values 2 and 15. These two values are not tuned.

**Experience:**
- *Rejected:* "same tool and same arguments" finds only 13 of the 33 calls, because the table name changes. Ignoring the table name would also stop useful calls.
- *Failed first:* a log field had the same name as a function parameter and crashed 5 questions in the replay. It was fixed before the real run.
- *Technical problem:* the judge reached the limit of 100 Groq requests a day. Eight questions got a technical error, which VAKRA counts as 0. Only these eight were judged again. The first output (Gnd 8) is kept in `eval/` and is not a valid score.
- *Not tested with the real model:* closing the tools. The long loop in `book_publishing_company` did not come back in this session.
- *Decision:* keep it as an optional safety net, and do not report it as an improvement.

**Result (official):**

| | Colab baseline | Same server, no mechanism* | With the limit |
|---|---|---|---|
| **Gnd** (SLOT, SEL) | 11 (6, 5) | 11 (6, 5) | **10 (6, 4)** |
| Tool | 8 | 8 | 8 |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 |
| Timeouts | 2 | 2 | 2 |
| Questions with HTTP 524 | 1 | 2 | 2 |
| Model replies | 95 | 79 | 80 |
| Seconds | 1,274 | about 1,212 | 1,207 |

\* The S1-4 run up to the point where its check starts. **Use this column for the comparison.** The fall from 95 to 80 replies comes from the new model session, not from the limit.

- The limit acted 5 times in 5 questions and never closed the tools. The only changed verdict is `olympics`; its answer is still 404.
- *Offline:* 33 of 33 detected calls in the baseline really brought the same result again. None of 1,249 correct training paths was stopped (1,212 of them were run on the real server). 31 of 31 scenarios passed.

## 5. S1-4. Full-result check

**What:** if the last table has more than 3 rows, the question asks for a list and the style is SLOT, the model is told once how many rows it has not seen. It gets an extra tool, `get_full_column`, which reads a column completely with VAKRA's own tools.
- Code: `scripts/mcp1/full_result_check.py`, `scripts/mcp1/run_full_result_check.sh`
- Results: `mcp1/full_result_check/` (before the check in `before/`), details in [its notes](mcp1/full_result_check/NOTES.md)

**Why:** VAKRA shows only the first 3 rows of a table, and the model takes them for the whole result.
- Example, `music_tracker`: "Please list the releases that have been downloaded for more than 20000 times."
- The filter in `mcp1/baseline/predictions/music_tracker.json` is right and finds 55 rows. The answer names 3 releases and calls them "the top three releases".

**Reference:** none tests VAKRA.

| Source | What it shows | Difference from our case |
|---|---|---|
| [Agents Don't Paginate](https://arxiv.org/abs/2608.26130) | In the session logs of one tool server, no agent asked for the second part of a cut-off result. Two outside data sets support this | Coding agents with larger models. The paper then studies how to choose the first part, not how to fetch the rest |
| [When Tools Fail, Agents Fabricate](https://arxiv.org/abs/2611.28341) | Partial data led to the most made-up answers (38.3%). A monitor cut them from 17.3% to 10.8% overall, but for partial data only from 38.3% to 32.1% | Injected faults; the monitor was a stronger model than the agents. Our check looks at the row count instead |
| [Evidence-Carrying Termination](https://arxiv.org/abs/2608.23623) | Stopping only with evidence: 0 of 66 unsupported early stops, against 40 of 66 | Synthetic tasks, one model. It cost about 4,650 more tokens per run |

**Own Idea:** the `get_full_column` tool, which sorts a column and reads it 3 rows at a time.

**Experience:**
- *Rejected:* a message alone (variant B in the issue, "Showing 3 of 55 rows"). In SLOT no VAKRA tool returns a full column, so we expected that the model could not act on it. Variant B was therefore not run on `mini_dev`, but later on 30 extra questions (end of this section).
- *SLOT only:* SEL has its own `get_...` tools, which are hidden from the model. A second route would mix two effects.
- *Technical problems:* the first evaluation was stopped by a time limit that was too short, and was repeated from the start. Two judge calls failed (`music_tracker`, `address`) and were repeated once.
- *Did not work:* in `coinmarketcap` the filter was wrong, so the check only cost 60 s.
- *Decision:* keep it as a candidate. Two cases are too few to judge it.

**Result (official).** The check runs after the first final answer, so one run gives both values.

| | Before the check | After the check |
|---|---|---|
| **Gnd** (SLOT, SEL) | 11 (6, 5) | **10 (6, 4)** |
| Gnd before repeating the failed judge calls | 10 (5, 5) | 10 (6, 4) |
| Tool | 8 | 8 |
| ArgN / ArgV | 0 / 0 | 0 / 0 |
| Timeouts | 2 | 2 |
| Extra time of the check | - | 83 s |

- The one point is `olympics`, where the check is off and the saved prediction is identical. It is not an effect of the check.
- *Unofficial:* the check acted in 2 questions. In `music_tracker` the correct values rose from 3 to **55 of 55**. The judge still gave 0, because it split the title "good kid, m.a.a.d city" into two items. We think this verdict is wrong, but the official 0 stays. In `coinmarketcap` the correct values stayed at 0 of 31.
- *Offline:* 105 of 138 real columns were read exactly and 33 were refused as too large, with no wrong result. On held-out training questions the rule found 63 of 81 long lists and left 396 of 426 single values alone.

**Extra test on 30 list questions (official, 1 and 2 January).** SLOT questions from the training data, outside `mini_dev` and `final`. A is the new baseline, B adds only the sentence "Showing 3 of 55 rows.", C is the check in code. Details in [its notes](list_questions/NOTES.md).

| | A | B | C |
|---|---|---|---|
| **Gnd** (29 judged) | 0 | 0 | **2** |
| Judged correct (29 judged) | 0 | 0 | 7 |
| Mean share of reference values (offline) | 0.185 | 0.183 | 0.512 |
| VAKRA calls | 124 | 94 | 361 |
| Seconds | 1,285 | 1,376 | 1,731 |

- B is not enough. It changed neither Gnd nor correctness.
- C gave more correct answers (7 better, 0 worse, p = 0.016), but the gain in Gnd is not shown (2 better, 0 worse, p = 0.5).
- In 4 of the 5 answers that were correct but not grounded, all values were in the text the judge received.
- No answer became wrong, but A had no correct answer to lose. So this test cannot show whether C harms correct answers.

**Limits of the judging:**
- *One question is not judged* (`398991009da1-80e7c0d27e01`). Its reference has 9,433 rows, too long for the Groq limit. Its prediction is the same in A, B and C.
- *One judgment was repeated* (`adba6c0ec8a8-4d01d110d392` in C), because the judge returned an empty reply. The repeat accepted the answer. **Without it, C has Gnd 1 and 6 correct answers** (of 28 judged; p = 1 and p = 0.03).
- *The judge sees only the last 20 tool results,* without the calls behind them. In one correct answer this cut off most of the evidence.
- Each variant ran once, and each answer was judged once.

## 6. S1-5. Text tool call check

**What:** if the model writes a tool call as text, or sends arguments that are not an object, nothing in that reply is run. The model gets the exact error and is asked for one valid call, at most twice.
- Code: `scripts/mcp1/text_tool_call_check.py`, `scripts/mcp1/run_text_tool_call_check.sh`
- Results: `mcp1/kaggle_session_3/text_tool_call_check/`, details in [its notes](mcp1/text_tool_call_check/NOTES.md)

**Why:** such a call never runs, and the agent takes the text as the final answer, without any error.
- Example, `soccer_2016`: "Identify by their ID all the overs in which the player with ID 7 was on strike."
- The last reply in `mcp1/baseline/replies.jsonl` is a `<tool_call>` block whose argument is Python code: `[{"Over_Id": row["Over_Id"]} for row in get_data(handle="filtered_Match_1")]`. This is not valid JSON, so the whole reply became the answer.
- Before the `mcp` fix this happened in 2 of the 25 questions, plus one crash (`books`). After it, in 1 of 25 on Colab and in 0 of 25 in three Kaggle baselines.

**Reference:** none tests VAKRA.

| Source | What it shows | Difference from our case |
|---|---|---|
| [vLLM `hermes` parser](https://github.com/vllm-project/vllm/blob/v0.36.0/vllm/tool_parsers/hermes_tool_parser.py) | One error while reading the calls returns the whole reply as text | Same parser and version as ours |
| [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648) | A generic error message lowered success by 9.6 points. Qwen2.5-7B wrote 0.0% of its turns as text calls (Table VIII) | Other tasks, pooled over 15 models, Q4_K_M instead of AWQ |
| [Feedback That Backfires](https://arxiv.org/abs/2608.23651) | Keeping the failed call in the history makes repeating it more likely | Models up to 1.7B. The paper above found the opposite effect on probability from 3B |
| [The Parser Is Part of the Agent](https://neurips.cc/virtual/2026/171301) | Silent repair raised Qwen2.5-1.5B from 7 to 26 of 40, with no effect on Qwen3-1.7B. A schema change reached 29 of 40 without repair | Smaller models. Only the abstract was available |

**Own Idea:** catching the crash inside the reply converter, before there is a final answer.

**Experience:**
- *Rejected:* running the text (our first proposal) and automatic repair (variant C). Part of the score would then come from the repair and not from the model.
- *Technical problems:* the model server was lost in two Kaggle sessions, after 5 of 25 questions each. Cloudflare tunnels then failed, so ngrok was used. Only the third, complete session counts.
- *Decision:* stop here, as the issue suggested if the error is almost gone. Keep it as a tested option.

**Result (official), both runs on the same server:**

| | Kaggle 3 baseline | With the check |
|---|---|---|
| **Gnd** (SLOT, SEL) | 10 (6, 4) | **10 (6, 4)** |
| Tool | 8 | 8 |
| ArgN / ArgV | 0 / 0 | 0 / 0 |
| Timeouts | 2 | 2 |
| Text calls as final answer | 0 | 0 |
| Seconds | 1,306 | 1,314 |

- The check never acted, and all 25 answers are the same. The run shows that it does no harm here. It does **not** show that it helps.
- *Offline:* 8 of 8 saved text calls caught, 0 false alarms in 33 normal answers, the `books` crash prevented, 10 of 10 scenarios passed. The 8 replies were known when the rules were written.

## 7. S1-6. Argument value hints

**What:** before the model starts, a separate VAKRA session compares phrases of the question with the text columns. At most 5 real values per column are added to the system message. Nothing is corrected automatically.
- Code: `scripts/mcp1/value_hints.py`, `scripts/mcp1/run_value_hints.sh`
- Values shown: `mcp1/value_hints/hints.json`
- Results: `mcp1/kaggle_session_4/value_hints/`, details in [its notes](mcp1/value_hints/NOTES.md)

**Why:** VAKRA gives no hint when a filter value is wrong.
- Example, `talkingdata`: "How many users belong to "Financial Information" category?"
- In `mcp1/kaggle_session_4/baseline_kaggle/replies.jsonl` the model filters on `"Finance"`. This value also exists, so nothing looks wrong, and the answer is 2,208 instead of 496.
- Argument **names** needed no mechanism: the `mcp` fix solved them.

**Reference:** VAKRA is built from the BIRD databases, so text-to-SQL work is the closest. None of these sources tests this idea on VAKRA with our model.

| Source | What it shows | Difference from our case |
|---|---|---|
| [VAKRA](https://arxiv.org/abs/2608.12282), Table 4 | Qwen-2.5-72B falls from 77.0 (ArgN) to 51.5 (ArgV) in SLOT, and stays at 41.0 in SEL | 72B model, full test set |
| [MAG-SQL](https://arxiv.org/abs/2408.07930), Table 3 | Without value retrieval 55.93 instead of 57.62 on BIRD dev | GPT-3.5 writes SQL. The effect is small |
| [CHESS](https://arxiv.org/abs/2405.16755), Table 4 | Without value and context retrieval 4.76 points less | Both were replaced together by a random example and all column descriptions, on 147 questions. This is not the effect of values alone |
| [DIVER](https://arxiv.org/abs/2602.12064) | Up to 10.82 points better execution accuracy | The whole system, which looks up values in several steps |
| [The Constraint Tax](https://arxiv.org/abs/2605.26128) | A forced tool-call schema lowered Qwen2.5-1.5B from 91.5% to 48.0% | One calendar task. It is the reason why we force nothing |

**Own Idea:** the lookup in a separate session, so that VAKRA's table numbers do not shift, and the matching by the longest phrase.

**Experience:**
- *Failed first:* one very long search pattern took 50 s on a large column. One table took more than 800 s to load. Loading now stops after 90 s and the lookup after 60 s.
- *Not built:* variant C, which shows values only after 0 rows. It would miss `talkingdata` and three other questions.
- *Did not work:* in `books`, five `order_date` values were shown. The model then filtered for equality with "2020-12", got 0 rows, and lost a correct answer.
- *Decision:* do not use it as it is. A next version should leave out date columns. That version is not built.

**Result, both runs on the same server:**

| | Kaggle 4 baseline | With values |
|---|---|---|
| **Gnd** (SLOT, SEL), official | 10 (6, 4) | **9 (4, 5)** |
| Tool (SLOT, SEL), official | 8 (6, 2) | 8 (7, 1) |
| ArgN / ArgV, official | 0 / 0 | 0 / 0 |
| Timeouts | 2 | 1 |
| Seconds, without the lookup | 1,285 | 1,004 |
| Lookup, seconds | - | 135 |
| **Right filters, unofficial** | 13 of 33 | **20 of 33** |

- *Gnd by question:* better in `talkingdata` and `world_development_indicators`, both because of the values. Worse in `books` because of the values, and in `world`, where the wording changed. `mondial_geo` also became worse, but its predictions are identical. Exact McNemar test: p = 1.
- *Offline:* on 64 independent training questions the right value was shown in 58 of 76 cases. For values not written exactly in the question it was 10 of 19.

## 8. S1-3. Max tokens experiment

**What:** the same 25 questions with no reply limit (A) and with `max_tokens` 256 (B), 512 (C), 1024 (D) and 2048 (E).
- Code: `scripts/mcp1/runner.py`, which sets the limit in memory, and `scripts/mcp1/run.sh`
- Results: A, C, D in `mcp1/kaggle_session_4/` (`baseline_kaggle`, `max_tokens_512`, `max_tokens_1024_uninterrupted`); B, E in `mcp1/colab_session_2/`. Details in [the notes](mcp1/kaggle_session_4/MAX_TOKENS_NOTES.md).

**Why:** both remaining timeouts contain one very long reply.
- Example, `shakespeare`: "List the scene numbers involving the character named Sir Toby Belch in the Twelfth Night."
- Without a limit the first reply fills the whole 300 s, and its text is lost. With a limit of 2048, `replies.jsonl` shows what it contains: the same kinds of `<tool_call>` block, 43 times, until the cut.
- `book_publishing_company` repeats one sentence, "we have the filtered data with employees having job levels greater than 200".

**Reference:** the four papers suggested in the issue. All quoted numbers were found in the full texts. None tests VAKRA or a limit of 1024.

| Source | What it shows | Difference from our case |
|---|---|---|
| [Brief Is Better](https://arxiv.org/abs/2604.02155) | 200 function-calling tasks. Qwen2.5-7B-Instruct: 40.5% without reasoning, 82.5% with 32 tokens, 18.0% with 256. Qwen2.5-1.5B: 44%, 64%, 25% | It limits only the reasoning and then gives 256 extra tokens for the call. We limit the whole reply and ask for no reasoning. Single calls, 2 to 4 functions |
| [Solving LLM Repetition Problem in Production](https://arxiv.org/abs/2512.04419) | Greedy decoding cannot leave a repetition loop; it runs until a limit such as `max_tokens` stops it | Code interpretation tasks. Its remedies are beam search, a presence penalty and training, not a lower limit |
| [Why Do Reasoning Models Loop?](https://arxiv.org/abs/2512.12895) | All tested reasoning models loop at low temperature, smaller ones more often | Reasoning models on competition mathematics. Ours is not a reasoning model |
| [Correct Chains, Wrong Answers](https://arxiv.org/abs/2604.13065), Appendix D | A limit of 256 caused false drops of 30 to 54 points. With 2048 they disappeared | Logic puzzles with larger models, where long answers are useful. This fits our runs B and C, which cut complete replies |

**Own Idea:** the value 1024. No paper supports it; the support is this experiment.

**Experience:**
- *Earlier test, `mcp` 2.x:* on the 7 questions with an HTTP 524, a limit of 1024 removed the errors, but Gnd stayed 0 of 7. Files: `max_tokens_1024_test/`, `no_limit_control/`, and in `scripts/`: `max_tokens_test.py`, `run_max_tokens_test.sh`, `no_limit_control.py`, `run_no_limit_control.sh`. The `mcp` fix made these numbers outdated.
- *Interrupted run:* the first run of D was cut after 19 questions and finished on a new server. There `shakespeare` got another first reply. D was repeated without a break, and only the repeat is used.
- *Change of host:* Kaggle had no free GPU left, so B and E ran on Colab. The KV cache size is the same, and 21 questions give the same output in all five runs. Run A was not repeated on Colab.
- *Judging:* with 100 Groq requests a day, the five judgings took from 31 December to 1 January.
- *Side effect:* a limit can itself create a text tool call. The cut `shakespeare` reply of D holds 22 calls, but the last one is incomplete, so the parser turns all of them into text. This happens at all four limits, and at 256 also in `bike_share_1`. **The limit was not tested together with the text tool call check (S1-5).**
- *Decision:* 1024. Limits of 256 and 512 cut complete replies, and 2048 leaves one timeout.

**Result (official):**

| | A: none | B: 256 | C: 512 | **D: 1024** | E: 2048 |
|---|---|---|---|---|---|
| **Gnd** (SLOT, SEL) | 10 (6, 4) | 10 (6, 4) | 10 (6, 4) | **10 (6, 4)** | 10 (6, 4) |
| Tool (SLOT, SEL) | 8 (6, 2) | 7 (5, 2) | 7 (5, 2) | 8 (6, 2) | 8 (6, 2) |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Timeouts | 2 | 0 | 0 | **0** | 1 |
| HTTP 524 | 0 | 0 | 0 | 0 | 0 |
| Cut-off replies (complete in A) | 0 | 4 (2) | 3 (1) | 2 (0) | 1 (0) |
| Final answers that are a text call | 0 | 2 | 1 | 1 | 1 |
| Seconds, total | 1,285 | 883 | 971 | 1,106 | 1,075 |
| Seconds per question, mean / median | 51 / 25 | 35 / 25 | 39 / 25 | 44 / 25 | 43 / 24 |

- All 25 verdicts are the same in all five runs, without judge errors.
- The median does not change, so the saved time comes from a few questions. D includes about 127 s from one connection error.
- Two timeouts fewer are also within chance (p = 0.5). The evidence is that the long replies were seen and cut, not the count.
- *Unofficial:* before the official judging, a combined Gnd of 10 for D was made from two new verdicts and 23 older ones. It is kept apart in `eval_partial_unofficial/` and is not used here.

<details>
<summary>Seconds per question</summary>

| Question | Style | A | B | C | D | E |
|---|---|---|---|---|---|---|
| `address` | SLOT | 22 | 25 | 24 | 22 | 22 |
| `airline` | SLOT | 84 | 61 | 74 | 91 | 89 |
| `authors` | SEL | 53 | 60 | 62 | 180 | 55 |
| `beer_factory` | SEL | 25 | 25 | 25 | 25 | 24 |
| `bike_share_1` | SEL | 66 | 36 | 70 | 63 | 67 |
| `book_publishing_company` | SEL | 300 | 231 | 248 | 267 | 300 |
| `books` | SLOT | 24 | 24 | 25 | 23 | 24 |
| `cars` | SEL | 54 | 54 | 55 | 52 | 55 |
| `codebase_comments` | SEL | 29 | 28 | 29 | 27 | 29 |
| `coinmarketcap` | SLOT | 16 | 16 | 17 | 15 | 16 |
| `computer_student` | SLOT | 50 | 48 | 50 | 47 | 49 |
| `disney` | SEL | 26 | 25 | 26 | 25 | 25 |
| `european_football_1` | SLOT | 9 | 8 | 9 | 8 | 8 |
| `law_episode` | SLOT | 11 | 11 | 11 | 10 | 11 |
| `menu` | SLOT | 23 | 24 | 23 | 22 | 23 |
| `mondial_geo` | SLOT | 10 | 9 | 10 | 9 | 9 |
| `music_tracker` | SLOT | 14 | 14 | 14 | 13 | 14 |
| `olympics` | SEL | 42 | 40 | 41 | 38 | 41 |
| `restaurant` | SLOT | 8 | 7 | 8 | 8 | 7 |
| `shakespeare` | SEL | 301 | 26 | 36 | 52 | 95 |
| `soccer_2016` | SEL | 29 | 27 | 28 | 26 | 27 |
| `talkingdata` | SEL | 22 | 22 | 23 | 21 | 22 |
| `university` | SLOT | 14 | 14 | 14 | 13 | 14 |
| `world` | SEL | 30 | 30 | 30 | 29 | 31 |
| `world_development_indicators` | SEL | 21 | 20 | 21 | 20 | 20 |

</details>

## 9. Pending: `compact_observation` (S2-2, Majid)

**Status: waiting for the code fix to be accepted. Nothing was built, copied or run in subtask 1.**

- Eghbalkurdi [suggested](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8157792175) reusing Majid's `agent/compact_observation.py` once the dropped matches are fixed, and checking that it keeps the `handle` in tool results.
- On 29 December Majid [reported a fix](https://github.com/Soroushkhayami/LLM-Project/issues/2#issuecomment-8202453390) in commit `e5c74eb` of `feat/MajidTask-subtask2-tool-selection-version1`. We have not tested it, and we found no review of it in issue 2.
- Before a test here: the fix is confirmed, and the `handle` is shown to survive.
- The need is small at the moment: no question ran out of context in our 25-question runs.

## 10. Status of the official judging

Recomputed from the raw `eval/` files on 1 January 2027. Every run used for a conclusion in this report is judged on all 25 questions.

| Run | Official Gnd | Judge errors, each repeated once |
|---|---|---|
| Old baseline, `mcp` 2.4.0 | 4 | none |
| Colab baseline | 11 | none |
| S1-7 Loop limit | 10 | 8 (daily limit) |
| S1-4 before / after the check | 11 / 10 | 1 / 1 |
| Kaggle 3 baseline / S1-5 | 10 / 10 | 1 (`authors`, still 0) / none |
| Kaggle 4 baseline / S1-6 | 10 / 9 | none |
| S1-3, runs A to E | 10 each | none |

**Not judged, on purpose, and not used as a Gnd result:**
- `mcp1/baseline_kaggle/` and `mcp1/kaggle_session_2/baseline_kaggle/`: baselines of sessions that lost the server during the next run
- `mcp1/kaggle_session_4/max_tokens_1024/`: the interrupted first run of D
- `no_limit_control/`: control run with `mcp` 2.x

## 11. Check of the references

All 19 papers and the vLLM and MCP sources exist, and every number quoted above was found in the original text. For *The Parser Is Part of the Agent* only the abstract is public. Many are recent preprints or workshop papers.

**Corrected or completed, compared with our earlier notes and the issue:**

| Source | Earlier statement | In the paper |
|---|---|---|
| Agents Don't Paginate | "One deployment, not confirmed elsewhere" | Two outside data sets support the observation, without a precise effect size |
| CHESS | Two retrieval steps were removed | They were replaced by a random example and all column descriptions. So the 4.76 points compare selected with unselected context |
| Brief Is Better | Peak of 82.5% for Qwen2.5-7B | Correct. Also important: 40.5% without reasoning and 18.0% with 256 tokens |
| Solving LLM Repetition Problem | Greedy decoding can get stuck in repeated text | Correct. It supports the cause, not our remedy: it names `max_tokens` only as what ends the loop, not as a solution |
| Feedback That Backfires | Keeping the failed call makes repeating it more likely | Correct, but deleting the whole failed attempt was the worst option there. Replacing the call with a description worked best |

## 12. What is still open

**Decisions for the team**
1. Should the runner show the hidden `get_...` tools? It affects 8 of 13 SEL questions, but changes VAKRA's default runner.
2. Should `max_tokens` 1024 become the common setting? It saves time and does not change Gnd.

**Experiments that were not done**
- More questions. With 25, at least 6 must improve and none get worse for p < 0.05. Runs on extra training questions were suggested in the issue for S1-4 and S1-6. They are done for S1-4 (section 5), not for S1-6.
- Variant C of S1-5 and S1-6 (reasons in the sections above), and value hints without date columns.
- Combinations, mainly `max_tokens` 1024 with the text tool call check.
- Repeated runs. Each setting was run once.

**Changed after the runs:** the Groq organization ID in the judge error messages is replaced by `org_REDACTED` in four files, in `mcp1/full_result_check/before/eval/` and `mcp1/loop_limit/eval/`. In `max_tokens_1024_test/eval/`, four personal folder paths are replaced by `<repo>` and `<vakra>`. Nothing else in these files changed, and the scores are the same.

## 13. Conclusions that the data support

- The `mcp` version was the main problem we found in the first baseline. Scores from `mcp` 2.x are kept as a record, but are not the basis for comparing the later changes.
- No agent mechanism improved official Gnd on these 25 questions. This is not proof that they have no effect: two of them acted in only 5 and 2 questions, and one never acted.
- Value hints change the model's behaviour the most (right filters 13 to 20 of 33), but better filters alone did not give more accepted answers.
- A reply limit of 1024 tokens is a safe guard against runaway replies in our setup.
