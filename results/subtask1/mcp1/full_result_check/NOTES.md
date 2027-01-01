# S1-4. Full-result check

> Summary of all changes, with checked references: [`IMPROVEMENTS_REPORT.md`](../../IMPROVEMENTS_REPORT.md)

- **Date, who:** 28 Dec 2026 (built, tested without a model), 29 Dec 2026 (run on the 25 questions), Mohammadreza Babaei, with Claude Code
- **Status:** run and evaluated. **No gain in official Gnd.** One answer became complete, but the judge did not accept it.
- **Asked for in:** issue 1, [comment of 17:20, point 3](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8158318987)
  and [comment of 17:53, test C](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8159229564)

## Result

The check runs only after the model's first final answer, so the same run gives the answers **before** and **after** it. This is the
main comparison. The comparison with the baseline also contains differences between two model sessions.

| | Baseline | This run, before the check | This run, after the check |
|---|---|---|---|
| **Gnd, as the evaluator gave it** | 11 (SLOT 6, SEL 5) | 10 (5, 5) | 10 (6, 4) |
| **Gnd, after repeating the two failed judge calls** | 11 (6, 5) | **11 (6, 5)** | **10 (6, 4)** |
| Tool | 8 (6, 2) | 8 (6, 2) | 8 (6, 2) |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 |
| Timeouts | 2 (0, 2) | 2 (0, 2) | 2 (0, 2) |

All of 25 questions (SLOT 12, SEL 13).

- **The difference of 1 between before and after is not an effect of the check.** It is `olympics`, a SEL question, where the check is off.
  Its saved prediction is identical before and after, but the judge gave 1 the first time and 0 the second time.
- **Questions that got better in Gnd:** none. **Worse because of the check:** none.
- Compared with the baseline, only `olympics` changed (1 to 0). The model took another path there, with the same answer (404).

### What the check did

It fired in 2 of 25 questions, both SLOT.

| | `music_tracker` | `coinmarketcap` |
|---|---|---|
| Rows in the last table | 55 | 1,635 |
| Correct values in the answer | 3 of 55 before, **55 of 55** after | 0 of 31 before and after |
| Gnd | 0 before, 0 after | 0 before, 0 after |
| Extra time | 23 s | 60 s |
| Extra model replies | 2 | 11 |
| Extra tokens (prompt / reply) | 6,980 / 595 | 67,383 / 774 |
| VAKRA calls made to read the column | 19 | 4 |
| Extra VAKRA calls by the model itself | 0 | 8 |

- **`music_tracker`:** this is the case the check was built for. The model chose the right table and column at once. Its 55 answers are
  exactly the 55 reference values, apart from capitals and HTML codes (`&amp;`, `&deg;`).
- **Why it still has Gnd 0:** the first judge call returned an empty output, which VAKRA records as 0. In the repeated call the judge
  answered that "good kid" and "m.a.a.d city" should be two separate items. In the reference they are **one** item,
  `good kid, m.a.a.d city`. So we think this verdict is wrong, but we **keep the official 0** and did not ask again. The groundedness judge was
  never reached.
- **`coinmarketcap`:** the filter was wrong (rows with `date_added` not equal to 2014), so the table was far too big. The tool refused to read 1,626
  different values and said "Check your filters". The model did not. It filtered its own three names one by one and gave the same answer.

### Not fired

| Reason | Questions |
|---|---|
| Last table has 3 rows or fewer | 11 |
| No table (last result was a single value or a list) | 7 |
| Not a list question | 3 |
| No final answer (timeout) | 2 |

`soccer_2016` and `bike_share_1` are list questions with a wrong answer, but there the last result was not a table with more than 3 rows. No SEL question met all conditions.

### Cost of the whole run

| | Baseline | This run |
|---|---|---|
| Seconds, total / per question | 1,273.8 / 51.0 | 1,295.0 / 51.8 |
| Seconds, SLOT / SEL | 278.7 / 995.1 | 313.0 / 982.0 |
| Model replies | 95 | 92 |
| Reply tokens | 9,461 | 7,899 |
| Questions with HTTP 524 | 1 | 2 |

The check cost 83 s in total. The totals hide this, because other questions were faster or slower by chance. The timeouts are the same two questions as in the
baseline, `book_publishing_company` and `shakespeare`. Both had a reply of more than two minutes, which Cloudflare cut off (524).

## Problem

VAKRA shows only the first 3 rows of a table, also from `retrieve_data`. The model takes the preview for the full result. In the baseline
it named 3 of the 55 releases in `music_tracker` and called them the list.

A message alone cannot solve this in SLOT: no VAKRA tool there returns a full column.

## Change

| File | Content |
|---|---|
| `scripts/mcp1/full_result_check.py` | the check, and the `prepare`, `verify` and `report` commands |
| `scripts/mcp1/run_full_result_check.sh` | runs the 25 questions with the check |

At most once per question, before the final answer is accepted:

1. It fires if the last table has more than 3 rows, the question asks for a list, and it is a SLOT question.
2. The model is told how many rows it has not seen, and gets one extra tool, `get_full_column`. The model chooses the table and column.
3. The tool sorts the column and reads it 3 rows at a time with VAKRA's own tools. Repeated and empty values are counted, and the total must
   match the number of rows. More than 300 different values are refused.
4. The real VAKRA calls are saved in the prediction, so the official evaluator can replay them. Tool, ArgN and ArgV use the model's own calls only.
5. If the second round fails or runs out of time, the first answer is kept.

Everything else is as in the new baseline. `config.json` differs from the baseline's only in the parts about this check. The loop limit, the
text-call check, the value hints and `max_tokens` were off. Reference answers are not used at run time.

**Why SLOT only:** SEL has its own `get_...` tools for full columns, which the runner does not show to the model. A second route would mix two effects.

## References

Suggested in the issue. The numbers were checked in the papers. None tests VAKRA.

| Source | What it says | Difference from our case |
|---|---|---|
| [Agents Don't Paginate](https://arxiv.org/abs/2608.26130) | In its session logs, no agent asked for the second part of a cut-off tool result. | Coding agents behind one tool server. Two outside data sets support the observation, without a precise effect size. |
| [When Tools Fail, Agents Fabricate](https://arxiv.org/abs/2611.28341) | Partial data led to the most made-up answers (38.3%). A monitor with corrective hints cut them from 17.3% to 10.8% overall. | For partial data alone the gain was small (38.3% to 32.1%), because a shortened result shows no error. Our check looks at the row count instead. |
| [Evidence-Carrying Termination](https://arxiv.org/abs/2608.23623) | An agent that may stop only with evidence made 0 of 66 unsupported early stops, against 40 of 66. | Synthetic tasks. It cost about 4,650 more tokens per run. |

## Tests without a model

See `offline_tests/results.json`.

| Test | Result |
|---|---|
| 3,000 synthetic columns | 2,611 exact, 389 clear refusals, 0 wrong |
| 138 real columns | 105 exact, 33 too large, 0 wrong |
| List questions, on held-out training questions | 63 of 81 long lists found, 396 of 426 single values left alone |
| Error or time limit in the second round | first answer kept |

## What did not work

- **The first evaluation was stopped by mistake.** A time limit of 280 s was too short, and both evaluations ended after about 5 questions. The partial output
  was removed from the results, and both were run again from the start.
- **Two judge calls failed for technical reasons**, and VAKRA counts that as 0: `music_tracker` after the check (empty output) and `address` before the check
  (413, over Groq's limit of 8,000 tokens per minute). Only these two were judged once more, with the same evaluator and settings. `address` got 1,
  `music_tracker` got 0. The original scores are unchanged in `eval/` and `before/eval/`; the repeats are in the `eval_judge_retry/` folders.
- **`extra_seconds` in `check_report.json` and `checks.jsonl` has the wrong name.** It is the time of the whole question, not of the check. The extra times above come from
  the time stamps of the events. The code was not changed, because its hash belongs to this run.
- **`share_after` in `check_report.json` is 0.964** for `music_tracker`, because our own measure does not decode `&amp;` and `&deg;`. The real share is 55 of 55.
- `summary.json` counts the 3 `get_full_column` calls as unknown arguments, because it knows only VAKRA's tools.

## Limits

- **Two cases are too few.** They show that the check works with the real model, not that it improves the score.
- **The model did not repeat the baseline exactly.** In 9 questions where the check did nothing, its replies differ, in 5 of them from the first reply, with the same
  number of prompt tokens and temperature 0. We do not know why. The vLLM version of this run was 0.36.0; the baseline did not record its version.
- **The judge is not stable either**, as `olympics` shows. With `--k 1`, a difference of one question means little.
- **The evaluator sees only the last 20 calls**, so lists of more than about 55 values cannot be fully proven. `music_tracker` used exactly 20.
- A correct list needs a correct filter first. The check does not repair filters.

## Suggested next step

Keep the check as a candidate, and call it neither an improvement nor a failure. To decide, test it on more SLOT list questions from the training data, outside `mini_dev` and
`final`. Refusing at 300 values should perhaps end the second round, because in `coinmarketcap` it only cost time. This is not tested.

## Files

| File or folder | Content |
|---|---|
| `config.json` | settings and hashes from before the run; `after_run` was added afterwards |
| `predictions/`, `scores.json`, `eval/` | after the check |
| `before/` | the same run before the check |
| `model_calls/` | predictions without the calls of `get_full_column`, used for Tool, ArgN and ArgV |
| `checks.jsonl`, `check_report.json` | every decision of the check |
| `summary.json`, `replies.jsonl`, `http.jsonl`, `server_tokens.jsonl` | times, replies, HTTP status, server tokens |
