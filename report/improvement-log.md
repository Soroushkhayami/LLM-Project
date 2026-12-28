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
| S1-1 | 12-27 | 1 | Baseline rerun on the shared questions | done, may need a rerun (G3) |
| S1-2 | 12-27 | 1 | Corrected failure analysis of `soccer_2016` #5 | done |
| S1-3 | 12-28 | 1 | `max_tokens` experiment | requested |
| S1-4 | 12-28 | 1 | Full-result check | proposed |
| S1-5 | 12-28 | 1 | Handle tool calls written as text | proposed |
| S1-6 | 12-28 | 1 | Show argument names and real column values | proposed, on hold |
| S2-1 | 12-25 | 2 | Hybrid RRF tool shortlister | done |
| S2-2 | 12-25 | 2 | `compact_observation` for long outputs | done, fix requested |
| S2-3 | 12-25 | 2 | Rerun on the shared set, independent judge | requested |
| S4-1 | 12-26 | 4 | Deliver the policy text (IBM bug) | done |
| S4-2 | 12-26 | 4 | Remove forbidden tools before the agent starts | done |
| S4-3 | 12-26 | 4 | Final check, refuse if not supported | done |
| S4-4 | 12-26 | 4 | Better matching of "if ..." policies | proposed |
| S4-5 | 12-26 | 4 | Show arguments to the checker, retry once | proposed |
| S4-6 | 12-26 | 4 | Separate test of each change | requested |
| S4-7 | 12-26 | 4 | Fix document tool names in `score.py` | requested |

Subtask 3 has no changes yet.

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

## Subtask 1: API chaining (Mohammadreza)

### S1-1. Baseline on the shared questions

| Run | Tool | ArgN | ArgV | Gnd |
|---|---|---|---|---|
| First test, 10 own questions | 1/10 | 0/10 | 0/10 | 0/10 (by hand) |
| `mini_dev`, 25 questions | 3/25 | 0/25 | 0/25 | **4/25** (official) |

- **Main failure:** 13 of 25 questions reached the 300 s limit. In 7 of them one
  request also got an HTTP 524 from the tunnel, so the score partly reflects the setup.
- **Caution:** if G3 applies, these are not valid baseline numbers.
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

### S1-4 to S1-6. Proposed agent changes

| ID | Problem | Proposal | Review |
|---|---|---|---|
| S1-4 | `music_tracker`: 3 of 55 releases, read from the preview | Retrieve the full result before answering | Good; skip it for count questions |
| S1-5 | `world`: tool calls returned as text, no tool ran | Send them back to the tool executor | Ask for one valid call instead of running the text, at most twice |
| S1-6 | `talkingdata`: "Finance" instead of "Financial Information" | Show exact names and real values | Wait: G3 may fix the names, and VAKRA already lists the columns |

He also proposed limiting repeated tool calls. References for these four were requested.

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

## Subtask 4: Multi-source and policy (Soroush)

### S4-1 to S4-3. Policy delivery, tool filtering, final check

| 25 `mini_dev` questions, graded by hand | Baseline | His agent |
|---|---|---|
| Correct | 7 | **11** |
| Correct refusals | 0/7 | 3/7 |
| Needless refusals | 0/18 | 5/18 |
| Questions with a forbidden attempt | 6 | 2 |

- **IBM bug:** for single-turn questions the agent never receives the policy text.
  Confirmed in `agents/agent_interface.py`.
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
