# S1-7. Loop limit

> Summary of all changes, with checked references: [`IMPROVEMENTS_REPORT.md`](../../IMPROVEMENTS_REPORT.md)

- **Date, who:** 29 Dec 2026 (built, tested without a model, and run on the 25 questions), Mohammadreza Babaei, with Claude Code
- **Status:** run. It works as designed and stopped no correct path, but it had **almost no effect**: 5 calls were not run, and no question
  needed a forced stop. Official Gnd is 10 of 25, against 11 in the
  baseline; the one difference is a question with the same correct answer.
- **Asked for in:** [issue 1, comment of 17:01](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8157792175):
  "I'd do the loop limit and the full-result check first"

## Result of the real run

| Gnd | Baseline | Same day, without the limit | With the limit |
|---|---|---|---|
| As the evaluator gave it | 11 (SLOT 6, SEL 5) | 10 (5, 5) | 8 (5, 3), **not valid**: 8 questions were not judged |
| **After repeating the failed judge calls** | **11 (6, 5)** | **11 (6, 5)** | **10 (6, 4)** |

SLOT has 12 questions, SEL 13. "Failed" means a technical error of the judge, not a negative verdict (see *What worked and what did not*).

- **Better:** none.
- **Worse:** `olympics` (1 to 0). The answer is still 404 and correct, but the judge said that the tool results do not show which `medal_id` means gold.
  The limit did act in this question, so an effect cannot be excluded. It is unlikely: the judge gave the same verdict to a run without the limit, and it gave both 1 and 0 to one identical
  prediction (see `../full_result_check/NOTES.md`). The official 0 is kept and was not judged again.

| | Baseline | Same day, without the limit | With the limit |
|---|---|---|---|
| Tool | 8 (SLOT 6, SEL 2) | 8 (6, 2) | 8 (6, 2) |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 |
| Timeouts | 2 (0, 2) | 2 (0, 2) | 2 (0, 2) |
| Useless calls made by the model | 33 | 7 | 5 |
| Useless calls not run | - | - | 5 |
| Replies with a note | - | - | 5 |
| Forced stops (tools closed) | - | - | 0 |
| Model replies | 95 | 79 | 80 |
| Reply tokens | 9,461 | 6,530 | 6,547 |
| Prompt tokens | 526,499 | 361,072 | 368,904 |
| Seconds, total | 1,273.8 | about 1,212 | 1,207.1 |

By type, baseline and with the limit: 278.7 s and 228.0 s for SLOT, 995.1 s and 979.1 s for SEL; 145,304 and 121,668 prompt tokens for SLOT, 381,195 and 247,236 for
SEL.

**Compare with the middle column, not with the baseline.** It is the full-result check run (S1-4) up to the point where that check starts, so it is the
model without any mechanism, on the same model server as this run. In 20 questions its replies are word for word the same as here.
In the other 5 they are the same up to the first note of the limit. So the fall from 95 to 80 replies and in tokens comes from the new model session, **not from the limit**.
(The 1,212 s are the 1,295 s of that run minus the 83 s of its check.)

### The 5 notes

All are "same call". Each call was also run on VAKRA's real server afterwards, and **5 of 5 brought the same result again**
(`checks_after_run.json`).

| Question | Type | Reply | What the model did after the note | Replies without / with | Prompt tokens without / with |
|---|---|---|---|---|---|
| `olympics` | SEL | 4 | Gave the answer 404 at once, instead of one more identical call | 6 / 5 | 39,590 / 32,472 |
| `computer_student` | SLOT | 5 | Did not repeat "Professional" a third time; tried a wrong condition instead | 9 / 9 | 26,971 / 27,058 |
| `bike_share_1` | SEL | 2 | Corrected the column name, as it also did without the limit | 4 / 4 | 25,379 / 25,418 |
| `menu` | SLOT | 2 | Gave the same answer (nothing found) | 3 / 3 | 10,125 / 10,159 |
| `cars` | SEL | 4 | Tried two other calls that did not help, then a wrong answer | 5 / 7 | 32,155 / 46,945 |

After a note, the model never sent the same call again.

### Were correct paths stopped?

No. The tools were never closed, all 5 calls that were not run were real repeats, and the other 20 questions are unchanged. Tool, ArgN and ArgV are the same for
every single question.

## Problem

The model sometimes repeats a tool call that cannot give anything new. In the new baseline this is 33 of 95 calls, in 5 of 25
questions. All 5 have Gnd 0.

| Question | Calls | Useless | What happened |
|---|---|---|---|
| `book_publishing_company` | 22 | 21 | The filter `employee_job_lvl > 200` again and again, mostly on its own result. Timeout after 300 s. |
| `computer_student` | 11 | 5 | "Professional" and other wrong values tried again, always 0 rows or the same error |
| `airline` | 12 | 5 | The same filters with 0 rows, twice |
| `menu` | 3 | 1 | The same filter with 0 rows |
| `bike_share_1` | 7 | 1 | The same wrong column name, then corrected |

Two simple rules do not work:

- **Same tool and same arguments** finds 13 of the 33. In `book_publishing_company` the table name is new each time.
- **Same tool and same arguments without the table** also stops useful calls, for example in `university`, where the model corrected
  the table name and then got the right answer.

`shakespeare` also timed out, but it is not a loop: one reply took the whole 300 s and no tool was called.

## Change

| File | Content |
|---|---|
| `scripts/mcp1/loop_limit.py` | the limit, and the `prepare`, `verify` and `report` commands |
| `scripts/mcp1/run_loop_limit.sh` | runs the 25 questions with the limit |
| `offline_tests/` | tests without a model, their results, and the hash of the frozen rules |
| `config.json` | versions, settings and file hashes for the real run |

**A call is useless in three cases only:**

1. **Same call:** same tool and arguments as before, and the same tables of its arguments existed then.
2. **Same filter:** the table was already made with this filter, directly or through earlier tables, and the column has not been
   transformed since.
3. **Same sort:** the table is still in the order of this sort.

**Then:**

1. The call is not run. The model gets the earlier result or error, word for word, and a short note.
2. This happens in at most 2 replies per question. In the third reply with a useless call the tools are closed, and the model
   gives its final answer without tools.
3. Backstop: the 15th reply has no tools.

**Exception:** a useless call is run if a later call in the same reply uses a table that does not exist yet. The model sometimes
guesses the next table name (`airline` does this), and leaving the call out would turn a good later call into an error.

**2 notes and 15 replies are experimental settings, not proven best values.** They were not tuned. The longest correct path in the
training data has 11 calls, and no baseline question reached 15 replies.

The limit does not correct arguments, does not use reference answers, and does not change VAKRA's files, metrics or the 300 s limit.
It does not import or need S1-4, S1-5 or S1-6, and they are not active together with it.

## Reasons

| Choice | Reason |
|---|---|
| State = which tables exist, and their filters and sort | VAKRA's tools never change an existing table; they always return a new one. This was checked for every tool type, also `transform`. |
| A hard end, not only a note | In *Retry, Repeat or Quit*, models sent the blocked call again in 308 of 360 cases. |
| Give the earlier result, not only a warning | Some correct paths repeat a call once. They must be able to go on. |
| Keep the error text | A generic message lowered success in the same paper. |
| 15 replies, not 8 | Subtask 2 stops after 8 steps, but 4 correct training paths here are longer than 8 calls. |
| Calls that were not run are logged in `loop_limit.jsonl`, not in the prediction | The official evaluator runs every saved call. An extra call would shift VAKRA's table numbers (`filtered_x_1`, `filtered_x_2`). |

## References

None of them tests VAKRA, so they support the design but do not predict the result.

| Source | What it says | Difference from our case |
|---|---|---|
| [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648) | A guard that blocks repeats changed success by only +0.3 points, not significant. | Simulated tools. Qwen2.5-7B repeated the same wrong call 0 of 30 times there; in our runs it does repeat. |
| [Focused ReAct](https://arxiv.org/abs/2410.10779) | On a repeated action, ask for the final answer. Llama 3.1 8B rose from 14.0% to 23.3%, with 4% less time. | 150 HotPotQA questions. The question was also repeated in each step, so the effect of stopping alone is unknown. |
| [OpenDev](https://arxiv.org/abs/2603.05344) | Compares tool name and arguments in the last 20 calls; first a warning, then a pause. | Coding agent. A person decides after the warning. No separate measurement of this part. |
| [Runaway is Ashamed, But Helpful](https://arxiv.org/abs/2505.17616) | An early exit saves many steps, with small drops in success. | Embodied tasks. It is why we also count questions that get worse. |
| [ReAct](https://arxiv.org/abs/2210.03629) | Names repeated thoughts and actions as a frequent error. | Larger model, question answering |

The full text of the first paper was searched for its loop guard; of the others the abstract and the parts on repeats were read. The
"same filter" rule is our own, from our data. It is not in these papers.

## Tests without a model

The rules were written with the 25 baseline questions and the scenarios, and then frozen (`frozen_rules.json`) before the training
paths and the older runs were tested. These tests ran **every** call on VAKRA's real server, also the useless ones, to see whether they
really bring nothing new. (Compared: number of rows, columns, types and the first 3 values.)

| Test | Result |
|---|---|
| Baseline, 95 calls | 33 useless calls found, 33 of 33 bring the same result again |
| Two older runs of 7 questions (`mcp` 2.x), 116 calls | 76 found, 76 of 76 bring the same result again |
| 1,249 correct training paths, without `mini_dev` and `final` | 6 paths have one useless call, **0 paths are stopped** |
| Of these, run on the real server | 1,212 of 1,249; the other 37 were checked without the server only |
| The 6 paths with the limit switched on | same last result, and same official Tool, ArgN and ArgV score, 6 of 6 |
| 31 scenarios with a scripted model and the real LangChain, LangGraph and VAKRA agent code | 31 of 31 |

The scenarios include 11 cases that must be allowed, such as a filter after its column was transformed, a sort after another sort, or a
table that exists only now. They also cover ignored notes, a time limit and a lost tool server.

The 37 paths need too much memory or time on the laptop: one table took up to 14 GB, and each path had a limit of 240 s on the last try. The
test itself made this worse, because work that had passed its time limit sometimes went on inside the container and kept its memory. None
of the 37 paths contains a repeat.

### Replay of all 25 questions

A fake model sent the saved replies of the baseline again, through the real run script, VAKRA's runner and its tool server. In the
first version it uses the old table names; in the second it uses the names that it was given now, which is closer to a real model.

| | Old table names | Names it was given |
|---|---|---|
| Requests identical to the baseline before the first note | 25 of 25 questions | 25 of 25 |
| The 20 questions without a useless call: same prediction | 20 of 20 | 20 of 20 |
| Tools closed | `computer_student` | `computer_student`, `book_publishing_company` |
| Requests in `book_publishing_company` | 13, as before | 13 before, 4 now |
| Requests in total | 95 before, 93 now | 95 before, 84 now |
| Tool / ArgN / ArgV | 8 / 0 / 0, as before | 8 / 0 / 0, as before |
| Saved calls that give the evaluator what the agent saw | 82 of 83 | 63 of 64 |

- **Table numbers:** the last row used the replay code of the official evaluator. The one difference is in `books`, where the limit did
  nothing: the evaluator turns an empty argument into the text "None", and both replies are errors.
- **Counter-test:** with the calls that were not run saved as well, 2 calls in `computer_student` and 2 in `airline` would give the
  evaluator another result than the agent saw. So leaving them out is necessary.

These scores test the code. They are **not** a result of the real model. Gnd was not computed.

## What worked and what did not

- **A crash found by the replay:** a log field had the same name as a parameter of `runner.write`, so all 5 questions with a useless call
  failed. The scenarios had missed it because they used their own log function. The field was renamed after the freeze; no rule changed. Both hashes
  are in `frozen_rules.json`. The scenarios now use the same parameters.
- **Fixed before the freeze:** the first version also left out calls whose table a later call in the same reply needed. When closing the tools, it
  also told the model to change its arguments.
- **Four scenarios failed at first** because of the tests, not the limit: two scripted models did not stop, one expected result was
  wrong, and one tool was set up wrongly. A check for unplanned tool errors was added.
- **The training test failed completely the first time** (0 paths run, a missing import path) and was repeated. Column names without their table and empty
  column names in the references had to be adapted for the server. In 47 paths at least one call still
  fails on the server, in the cases looked at because of the reference data.
- **Running two tests at once** used up the memory. The failed paths were run once more, and 37 failed again.

- **The daily limit of the judge was reached in the evaluation.** Groq allows 100 requests per day, and three evaluations were done that day. The last 8 questions
  (`olympics`, `restaurant`, `shakespeare`, `soccer_2016`, `talkingdata`, `university`, `world`, `world_development_indicators`) got error 429, which VAKRA counts as 0. Only these 8 were
  judged again, with the same evaluator, model and settings, slowly enough for the limit. The first output is unchanged in `eval/`.

## Limits

- The expected gain is time, not correct answers. The cause of these loops is a wrong value or column, which the limit does not fix.
  We expect 0 or 1 more correct question, and one timeout less at best.
- 25 questions are too few to show an effect on Gnd.
- **The long loop did not come back.** In the baseline, `book_publishing_company` made 21 of the 33 useless calls. On the new model server it writes one reply of
  more than two minutes instead, which Cloudflare cuts off (524), and then times out. The loop limit cannot help there. So the case it was mainly built for was not tested.
- The forced stop and the 15 replies were never used with the real model. They are only tested with scripted models, and 2 and 15 remain experimental settings.
- One run per setting. The same server gave the same replies twice, but another session (the baseline) did not. The vLLM version was 0.36.0; the baseline did not record its version.
- A model that makes a different useless call each time, for example with new wrong values, is only stopped by the 15 replies.
- "Same sort" never occurred in our data. It is tested in scenarios only.
- The 6 correct training paths with a repeat and the older runs had been counted before the rules were written, so these tests are not fully blind.
- If the last reply without tools is empty or is a tool call as text, the question has no useful answer. The text-call check (S1-5) is not
  active here.

## Suggested next step

Keep the limit as a cheap safety net, but do not report it as an improvement. To test the forced stop, use questions where the model really loops, from the training data
outside `mini_dev` and `final`. For the two timeouts, a limit on the reply length fits better than this one, because there a single reply is too long.

## Files of the run

| File or folder | Content |
|---|---|
| `config.json` | settings and hashes from before the run; `after_run` was added afterwards |
| `predictions/`, `scores.json`, `eval/` | predictions and official scores |
| `eval_judge_retry/` | the questions that the judge had not judged, judged again |
| `loop_limit.jsonl`, `loop_report.json` | every action of the limit, and the costs next to the baseline |
| `checks_after_run.json` | all calls of both runs of the day, run again on the real server |
| `summary.json`, `replies.jsonl`, `http.jsonl`, `server_tokens.jsonl` | times, replies, HTTP status, server tokens |
