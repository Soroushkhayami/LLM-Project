# Improvement log

What we changed or suggested, why, and what came out of it. Source material for
the final report. Last updated: 2026-12-28.

**Status:** `done` = in the repository or in saved results · `requested` = asked
on GitHub, no answer yet · `proposed` = idea only, not built · `rejected`

**Before using a number in the report:** all scores below are on `mini_dev`
(25 questions, so one question is 4 points) unless stated otherwise. The `final`
set has not been used for results.

## Summary

| ID | Date | Subtask | Change | Status |
|---|---|---|---|---|
| G1 | 12-24 | all | Shared question sets `mini_dev` and `final` | done |
| G2 | 12-26 | all | Save the settings of every reported run | done in 1 and 4, requested in 2 and 3 |
| G3 | 12-28 | all | Keep `mcp` below version 2 | setup script done, reruns requested |
| G4 | 12-28 | all | Write a short note for every change | requested |
| G5 | 12-26 | 1, 4 | Official evaluator with `gpt-oss-120b` | done in 1, requested in 4 |
| G6 | 12-28 | all | Checked the dataset numbers for the report | done |
| G7 | 12-28 | all | Use one VAKRA version for everyone | proposed |
| S1-1 | 12-27 | 1 | Baseline rerun on the shared questions | done, may need a rerun (G3) |
| S1-2 | 12-27 | 1 | Corrected failure analysis of `soccer_2016` #5 | done |
| S1-3 | 12-28 | 1 | `max_tokens` experiment | requested |
| S1-4 | 12-28 | 1 | Full-result check | proposed, test requested |
| S1-5 | 12-28 | 1 | Handle tool calls written as text | proposed, test requested if it remains after G3 |
| S1-6 | 12-28 | 1 | Show argument names and real column values | names on hold (G3), test of values requested |
| S1-7 | 12-27 | 1 | Limit on repeated tool calls | proposed, not analysed yet |
| S2-1 | 12-25 | 2 | Hybrid RRF tool shortlister | done |
| S2-2 | 12-25 | 2 | `compact_observation` for long outputs | done, fix requested |
| S2-3 | 12-25 | 2 | Rerun on the shared set, independent judge | requested |
| S3-1 | 12-28 | 3 | Corrected the number of calls per question | done |
| S4-1 | 12-26 | 4 | Deliver the policy text (IBM bug) | done |
| S4-2 | 12-26 | 4 | Remove forbidden tools before the agent starts | done |
| S4-3 | 12-26 | 4 | Final check, refuse if not supported | done |
| S4-4 | 12-26 | 4 | Better matching of "if ..." policies | proposed |
| S4-5 | 12-26 | 4 | Show arguments to the checker, retry once | proposed |
| S4-6 | 12-26 | 4 | Separate test of each change | requested |
| S4-7 | 12-26 | 4 | Fix document tool names in `score.py` | requested |

Subtask 3 has no agent changes yet.

## All subtasks

### G1. Shared question sets
- **Problem:** everyone picked their own questions, so scores could not be
  compared. Some picks (2 in subtask 2, 1 in subtask 1) were in the `final` set.
- **Change:** fixed sets in `vakra-advanced/eval/splits.json`: 25 questions per
  capability for daily work, 50 for the report.
- **Lesson:** the first issue texts asked people to choose their own questions.
  This was our planning mistake, not theirs.

### G2. Save the settings of every run
- **Change:** a config file with model, settings, question IDs and file hashes.
- **Based on:** Soroush's `config.json`; [arXiv:2605.23950](https://arxiv.org/abs/2605.23950).
- **Settings of the saved runs.** They differ, so don't compare scores between subtasks:

  | | Subtask 1 | Subtask 2 | Subtask 4 |
  |---|---|---|---|
  | Questions | 25 `mini_dev` | 24 own | 25 `mini_dev` |
  | Tools shown to the model | 40 | 20 | 40 |
  | Time limit per question | 300 s | 120 s (script default) | 300 s |
  | Step limit | not set (VAKRA default) | 8 (script default) | not set (VAKRA default) |
  | Graded by | official, `gpt-oss-120b` | official, Qwen as judge | hand |
  | Questions without an answer | 14/25 | 9/24, then 5/24 | 4/25 in both runs |
  | VAKRA commit | `0e42cfd` | `565784f` | not recorded |
  | `mcp` version | not recorded | not recorded | not recorded, has the alias (G3) |

  The model is the same everywhere: `Qwen/Qwen2.5-7B-Instruct-AWQ`, temperature 0.

### G3. `mcp` 2.x hides the argument names
- **Problem:** VAKRA (commit `0e42cfd`) reads `inputSchema`, which `mcp` 2.x
  renamed to `input_schema`. There is no error. The model sees `args` and
  `config` instead of the real names. VAKRA's requirements allow `mcp>=1.0.0`,
  so new installs get 2.x.
- **How it was found:** saved outputs of subtask 1 contained
  `"config": {"tags": ...}`, which is not an argument of any VAKRA tool.
- **Test (2026-12-28, one sample tool, no model):**

  | `mcp` | The model sees |
  |---|---|
  | 1.30.0 | `data_label`, `key_name`, `value`, `condition` |
  | 2.4.1 | `args`, `config`, ... |

- **Who is affected:** subtask 1 and 2 outputs show the pattern, but their
  versions are **not confirmed**. Subtask 4 is protected by an alias in `run.py`.
- **Change:** the setup script now limits `mcp` to 1.x (commit `8ceae6e`).
- **Effect on scores:** not known until the reruns.

### G5. Official evaluator
- **Problem:** subtask 4 was graded by hand, and subtask 2 used the agent's own
  model as the judge.
- **Change:** `openai/gpt-oss-120b`, the judge VAKRA uses, with `--k 1`.
- **Open:** VAKRA's policy check is off, because its file is not public.

### G6. Dataset numbers for the report
IBM's sources do not always agree. Checked on 2026-12-28, dataset revision `563d9cd`.

| Number | Sources | For the report |
|---|---|---|
| Subtask 3, tuning questions | 346 in the paper and on the dataset page, **339 in the files** | 339 for our work, and mention the published 346 |
| Subtask 1, test questions | 1,946 in the paper (Table 2), 2,077 in the README and on the dataset page | name the source |
| Subtask 4, test questions | 644 in Table 2 and the README, 664 in the paper's text | 644 |
| Subtask 3, calls per question | 1 to 3 in the README, 2 to 5 in the paper's text | see S3-1 |

- The other tuning sizes match the files: 1,324, 1,860 and 898.
- The test questions are in a gated dataset, so we have not checked the test numbers. IBM
  plans the SemEval test release for January 10, 2027 (VAKRA README).
- Our README and the issue texts use the paper's numbers (346 and 1,946).

### G7. One VAKRA version for everyone
- **Problem:** our setup script installs the newest VAKRA, so versions differ (table in G2).
- **Why it matters:** before `565784f` (2026-12-22), choosing the domain `world` also showed
  147 tools of `world_development_indicators`
  ([IBM issue 78](https://github.com/IBM/vakra/issues/78)). `mini_dev` has one `world`
  question in each of subtasks 2, 3 and 4. Subtask 1 uses a different tool server.
- **Proposal:** fix one commit in the setup script. Old installs also need a new Docker
  image, because the tools run inside it.
- **Result:** not done. The effect on our scores is unknown.

## Subtask 1: API chaining (Mohammadreza)

### S1-1. Baseline on the shared questions

| Run | Tool | ArgN | ArgV | Gnd |
|---|---|---|---|---|
| First test, 10 own questions | 1/10 | 0/10 | 0/10 | 0/10 (by hand) |
| `mini_dev`, 25 questions | 3/25 | 0/25 | 0/25 | **4/25** (official) |

- **Main failure:** 13 of 25 questions reached the 300 s limit. In 7 of them one
  request also got an HTTP 524 from the tunnel, so the score partly reflects the setup.
- **Caution:** if G3 applies, these are not valid baseline numbers.
- **Changed decision:** we first asked him to keep this baseline and to try `max_tokens` on
  7 questions only. After G3 we asked for a new baseline and a test on all 25 (S1-3).
- **Source:** `origin/issue-1`, commit `a0a20ac`.

### S1-2. Corrected failure analysis
- **Before:** `soccer_2016` #5 was described as a date-format error.
- **After:** the first call used the right date and matched the reference. The
  model then chose the wrong next tool.

### S1-3. `max_tokens` experiment
- **Problem:** very long model replies are a likely, unproven cause of the 524 errors.
- **Plan:** no limit, 512 and 1024 first; 256 and 2048 if there is a difference.
- **Decision:** no common limit for the team until this is tested.
- **References:** [Brief Is Better](https://arxiv.org/abs/2604.02155),
  [LLM repetition in production](https://arxiv.org/abs/2512.04419),
  [Why do reasoning models loop?](https://arxiv.org/abs/2512.12895),
  [Correct Chains, Wrong Answers](https://arxiv.org/abs/2604.13065). None tests
  VAKRA or a limit of 1024.

### S1-4. Full-result check
- **Problem:** after each table step the model gets only a label, the row count and
  the first 3 values, and it treats this preview as the full answer. Example:
  `music_tracker`, 3 of 55 releases.
- **Hypothesis:** if the final answer is blocked until the full list is retrieved,
  more list questions will be correct.
- **Evidence in the 25-question run (S1-1):** five list questions finished, and none
  of them retrieved the list.

  | Question | Values in the reference | Result |
  |---|---|---|
  | `beer_factory`, `mondial_geo` | 2 each | both correct |
  | `cars` | 4 | wrong |
  | `soccer_2016` | 11 | wrong |
  | `music_tracker` | 55 | wrong |

- **Caution:** five cases are few (Fisher's exact test, p = 0.10). `cars` is
  debatable ("USA" against "USA" four times), and in `soccer_2016` the
  `select_unique_values` calls kept failing. G3 may also be part of the cause.
- **Possible gain:** 8 of the 25 reference answers have more than 3 values, but 5 of
  those questions timed out. So at most 3 questions could improve now.
- **Rule:** "more than 3 rows" alone is too simple. Skip count questions and
  questions where the first row of a sorted table is enough.
- **Planned test, same questions:** **A** new baseline after G3 (shared with S1-3);
  **B** only add "Showing 3 of 55 rows" to the preview; **C** a check in code that
  asks the model once to retrieve the list. If B is enough, C is not needed.
- **Report for each run:** Gnd, share of correct values in the answer, extra calls
  and time, answers that became wrong. Gnd alone is not enough: if the retrieved
  list matches the reference, the evaluator skips the correctness judge.
- **Sample size:** at least 6 of the 25 must improve and none get worse for p < 0.05
  (exact McNemar test), but only 8 can benefit. More list questions from the training
  data are needed, outside `mini_dev` and `final`.
- **References:** [Agents Don't Paginate](https://arxiv.org/abs/2608.26130),
  [When Tools Fail, Agents Fabricate](https://arxiv.org/abs/2611.28341),
  [Evidence-Carrying Termination](https://arxiv.org/abs/2608.23623). None tests VAKRA.
- **Result:** not tested. Call it a promising hypothesis, not an improvement.
- **Source:** [comment on issue 1](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8159229564).

### S1-5. Tool calls written as text
- **Problem:** the model writes a tool call as text, no tool runs, and the agent takes
  the text as the final answer. If one call in a reply has broken JSON, vLLM's `hermes`
  parser turns all calls in that reply into text. There is no error message.
- **Evidence:** 7 of the 18 answers in his two runs (25 + 10 questions) are a tool call
  written as text.

  | Form | Count |
  |---|---|
  | Broken JSON inside the `<tool_call>` tag | 4 |
  | A `json` code block instead of the tag | 2 |
  | Call cut off in the middle | 1 |

- **Likely cause:** G3, not the model. 6 of the 7 contain `config`, which comes from the
  `mcp` problem. In [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648)
  (Table VIII), Qwen2.5-7B wrote 0.0% of its calls as text.
- **Related error:** arguments sent as a list crash the run (`ValidationError`): `books`
  in subtask 1, and 7 of 24 (baseline) and 4 of 24 questions in subtask 2. The error is
  raised inside the model call, so a check on the final answer alone would miss it.
- **His proposal:** send the text back to the tool executor. **Review:** ask for one
  valid call instead of running the text.
- **Hypothesis:** a precise error and at most two retries recover some of these questions.
- **Planned test, same questions:** **A** new baseline after G3 (shared with S1-3, S1-4
  and S1-6), and stop if the error is almost gone; **B** precise error, at most two
  retries; **C** automatic repair, only as a comparison. If C is ever used, the report
  must say so.
- **Report for each run:** text calls and list crashes, how many were recovered, Gnd, time.
- **Limits:** only 2 of the 25 questions ended this way, plus `books`, so Gnd can hardly
  change. The count may rise once the 13 timeouts are fixed. A low `max_tokens` (S1-3)
  can also cut a call in half, so keep the same limit in all runs.
- **VAKRA's own fallback does not help:** it is off in capability 1, works only if no
  tool was called before, and returns the raw tool output as the answer. It would have
  helped in none of the 7 cases.
- **References:** [The Parser Is Part of the Agent](https://neurips.cc/virtual/2026/171301)
  (silent repair can inflate the score, a schema fix worked better),
  [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648) (precise errors beat generic
  ones), [Feedback That Backfires](https://arxiv.org/abs/2608.23651) (very small models
  repeat failed calls). None tests VAKRA.
- **Result:** not tested. The silent failure and the list crash were reproduced with a
  fake model server.
- **Source:** [comment on issue 1](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8159647437).

### S1-6. Argument names and real column values
Two separate ideas.

**Names: on hold until G3 is checked**
- **Problem:** 17 questions in his two runs have recorded calls. In 7 of them the
  model sent empty arguments or invented names (`column`, `column_name`, `where`).
- **Why wait:** in the [VAKRA paper](https://arxiv.org/abs/2608.12282) (Table 4),
  Qwen-2.5-72B loses only 1.7 to 2.0 points between Tool and ArgN in capability 1.
  VAKRA also lists the valid columns when a column name is wrong.

**Values: test requested**
- **Problem:** VAKRA gives no hint when a value is wrong. Examples: "Finance" instead
  of "Financial Information" (`talkingdata`), "1993" instead of a full sentence
  (`world_development_indicators`), "Right" instead of "Right-hand bat"
  (`soccer_2016` #4, first test). In `talkingdata` the right value was in the
  question, and "Finance" also exists, so the filter returned 2,208 rows.
- **Hypothesis:** showing the real values closest to the question, before the call,
  improves ArgV, mainly in SLOT.

  | Qwen-2.5-72B (paper) | Tool | ArgN | ArgV |
  |---|---|---|---|
  | SEL | 43.0 | 41.0 | 41.0 |
  | SLOT | 78.7 | 77.0 | 51.5 |

- **Planned test, same questions:** **A** new baseline after G3 (shared with S1-3 and
  S1-4); **B** compare question phrases with the text columns and show at most 3 to 5
  close values per column; **C** show close values only when a filter returns 0 rows.
  C is cheaper but would miss "Finance".
- **Fairness:** get the values with VAKRA's own tools, never from the reference
  answers, and count the extra calls.
- **Report for each run:** ArgV first, then Gnd, time and tokens, separately for SLOT
  and SEL.
- **Limits:** only 2 clear value errors in the 25 questions, but the calls of the 13
  timed-out questions were not saved. There are only 12 SLOT questions, so more are
  needed from the training data, outside `mini_dev` and `final`.
- **References:** text-to-SQL work is close, because VAKRA is built from the BIRD
  databases. [MAG-SQL](https://arxiv.org/abs/2408.07930) (value retrieval helps, but
  little), [DIVER](https://arxiv.org/abs/2602.12064) (value linking),
  [CHESS](https://arxiv.org/abs/2405.16755) (too much context hurts),
  [The Constraint Tax](https://arxiv.org/abs/2605.26128) (forced schemas can hurt small
  models). None tests this idea on VAKRA with our model.
- **Result:** not tested.
- **Source:** [comment on issue 1](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8159416541).

### S1-7. Limit on repeated tool calls
- **Problem:** in 6 of the 13 timeouts there was no server error. The model replied 20 to
  45 times in 300 s without finishing. Example: `disney` needs only a filter and a count.
- **His proposal:** stop repeated calls. VAKRA sets no step limit by default.
- **Hint, not proof:** subtask 2 used an 8-step limit and had no timeouts in 48 runs; 3 runs
  reached the limit. The questions and tools were different.
- **Unknown:** the arguments of timed-out questions are not saved, so we cannot say which
  calls were repeated. G3 may also be part of the cause.
- **Reference:** [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648): a loop guard did
  not change success significantly.
- **Result:** not analysed and not tested yet.
- **Source:** `results/subtask1/mini_dev_analysis.md` on `origin/issue-1`.

He was asked to add references to all four of his proposals.

## Subtask 2: Tool selection (Majid)

### S2-1 and S2-2. Shortlister and compaction

| 24 own questions | Tool | ArgN | ArgV | Gnd |
|---|---|---|---|---|
| Baseline (dense, top 20) | 8/24 | 5/24 | 5/24 | 4/24 |
| Hybrid RRF + compaction | **16/24** | 9/24 | 6/24 | 5/24 |

- **Result:** tool choice doubled, but the final answer improved by one question.
- **Caution:** not the shared questions, and Qwen judged its own answers.
- **Possible cause of the gap:** 30 of 52 baseline calls had no arguments (G3).
- **Problem in `compact_observation`:** with 10 matching items it keeps only 6.
  Fix requested: keep all matches that fit, and ignore very common words.
- **Source:** branch `feat/MajidTask-subtask2-tool-selection-version1`, commit `1c20d29`.

## Subtask 3: Multi-hop APIs (Satine-Ayan)

No results yet. The `mcp` warning (G3) was posted before the baseline.

### S3-1. Number of calls per question
- **Raised by:** Satine-Ayan. Issue 3 said 2 to 5 calls, VAKRA's README says 1 to 3.
- **Cause:** our text matched the paper, which says 2 to 5 for the test set. The paper's own
  Figure 4 also shows 79 test questions with only one call.
- **Real numbers:**

  | Questions | 1 call | 2 calls | 3 or more | Source |
  |---|---|---|---|---|
  | `mini_dev` (25) | 1 | 22 | 2 | counted |
  | Tuning without `final` (289) | 7 (2%) | 266 (92%) | 16 (6%), all exactly 3 | counted |
  | Test (869) | 79 (9%) | 681 (78%) | 109 (13%), at most 5 calls | paper, Figure 4 and Table 2 |

- **4 or 5 calls are very rare:** at most about 8 of the 869 test questions. This is our
  calculation from the average of 2.04 calls, not a published number.
- **For the agent:** don't fix the number of calls, and judge "stopped too early" against
  each question's reference.
- **For the report:** the test set has about twice the share of long chains, and they are
  harder. Qwen2.5-72B drops from about 40% (1 call) to 19% (2) and 12% (3 or more), read
  from the chart in Figure 3. With 2 long chains, `mini_dev` cannot show progress on them.
- **Change:** issue 3 corrected.
- **Source:** [comment on issue 3](https://github.com/Soroushkhayami/LLM-Project/issues/3#issuecomment-8162000262);
  [VAKRA paper](https://arxiv.org/abs/2608.12282).

## Subtask 4: Multi-source and policy (Soroush)

### S4-1 to S4-3. Policy delivery, tool filtering, final check

| 25 `mini_dev` questions, graded by hand | Baseline | His agent |
|---|---|---|
| Correct | 7 | **11** |
| Correct refusals | 0/7 | 3/7 |
| Needless refusals | 0/18 | 5/18 |
| Questions with a forbidden attempt | 6 | 2 |

- **IBM bug:** for single-turn questions the agent never receives the policy text.
  Confirmed in `agents/agent_interface.py`. It affects 143 of the 403 tuning questions with
  a policy, and 7 of 15 in `mini_dev`. All 7 are questions that must be refused.
- **Delivery alone did not help:** in a separate pilot (10 tools, 6 steps, 180 s), restoring
  the policy text gave 0/7 correct refusals before and after. Don't mix the pilot with the
  table above.
- **Where the gain comes from:** `bike_share_1`, `food_inspection` and `soccer_2016` are new
  correct refusals, `books` is a new correct answer. The baseline had crashed or timed out
  on `books` and `soccer_2016`, and in `soccer_2016` the check gave no valid label. So
  answerable questions only went from 7/18 to 8/18.
- **Needless refusals:** `airline`, `hockey`, `olympics`, `talkingdata` and `world`. The
  baseline had all five wrong too, so no correct answer was lost.
- **Caution:** 4 questions improved and none got worse (exact McNemar p = 0.125),
  so chance cannot be ruled out. The three changes were tested together. There is
  no official score yet.
- **Source:** `origin/Sorosuh-subtask4`, commit `c954388`.

### S4-4 to S4-7. Open improvements

| ID | Problem | Proposal | Reference |
|---|---|---|---|
| S4-4 | 3 of 4 "if ..." policies that applied were missed | Label each database with a topic, compare in code | [arXiv:2603.20449](https://arxiv.org/abs/2603.20449), [arXiv:2604.11943](https://arxiv.org/abs/2604.11943) |
| S4-5 | The checker cannot see arguments, and the agent refuses at once | Add the arguments and one retry | [arXiv:2610.18497](https://arxiv.org/abs/2610.18497), [arXiv:2602.19218](https://arxiv.org/abs/2602.19218) |
| S4-6 | Unknown which change helped | Test each change alone | [arXiv:2609.20804](https://arxiv.org/abs/2609.20804) |
| S4-7 | Reference uses `retriever_clapnq_<db>`, live tool is `query_<db>` | Map the names in `score.py` | none, a bug fix |

## Template for a new entry

```markdown
### ID. Short title
- **Date / who:**
- **Problem:** what we saw, with one example question
- **Change:** what, and in which file
- **Reference:** paper, documentation or code, or "none found"
- **Experience:** what was tried, what worked and what did not
- **Result:** before -> after on the same questions, or "not tested"
- **Source:** branch, commit or comment link
```

Most papers here were read as abstracts or summaries. Check every number in the
original before citing it.
