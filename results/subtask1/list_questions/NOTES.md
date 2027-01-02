# Extra list questions: does the model need to be told that it sees only 3 rows?

**Result: the sentence alone (B) did not help. The check in code (C) gave more correct answers (0 to 7 of 29), but too few
of them passed the groundedness judge to show a gain in Gnd (0 to 2, p = 0.5).** Runs: 1 January 2027. Judging: 2 January 2027.

`mini_dev` has too few list questions to show an effect, so this test uses 30 more from VAKRA's training split.

## Variants

| | What the model gets | Run |
| :--- | :--- | :--- |
| A | the new baseline (`mcp` 1.30.0, no `max_tokens`) | `full_result_check`, answers before the check |
| B | A, plus one sentence below each preview with more rows, such as "Showing 3 of 55 rows." | `preview_sentence` |
| C | A, plus the check in code before the final answer (S1-4, code unchanged) | `full_result_check`, final answers |

A and C come from the same run, because the check acts only after the baseline has given its answer. B is a second run in
the same session of the model. Everything else is the same as in the new baseline.

## Questions

[questions.json](questions.json) holds 30 SLOT questions whose reference answer is a list of 4 to 45 different values.
The full rule is at the top of [list_questions.py](../../../scripts/mcp1/list_questions.py), and the counts are in
[selection.json](selection.json).

- No question of `mini_dev` or `final` is used. Only the IDs of `final` were read, to leave them out.
- 23 questions come from the half that was not used to write the rule for list questions, 7 from the other half.
- Whether the check would fire played no role in the selection.
- **Why at most 45 values:** the official evaluator replays only the last 20 calls, and a call shows 3 rows. The offline
  test showed that with 52 or 54 values the first filters are cut off. The judge then sees only errors, even if the answer
  is complete. So this test says nothing about longer lists.
- The limit was first 55. It was lowered after that offline test, before any model run.

## Results

From [final_summary.json](final_summary.json). Gnd and correctness are official and cover the 29 questions that could be
judged. The other rows are our own measures over all 30.

| | A | B | C |
| :--- | ---: | ---: | ---: |
| **Gnd** | 0 | 0 | **2** |
| Judged correct | 0 | 0 | 7 |
| Mean share of reference values in the answer | 0.185 | 0.183 | 0.512 |
| Answers with all reference values | 0 | 0 | 12 |
| VAKRA calls | 124 | 94 | 361 |
| Seconds | 1,284.8 | 1,375.5 | 1,730.8 |
| Timeouts | 1 | 2 | 1 |

| | A to B | A to C |
| :--- | :--- | :--- |
| Gnd: became right / wrong, exact McNemar | 0 / 0, p = 1 | 2 / 0, p = 0.5 |
| Correct: became right / wrong, exact McNemar | 0 / 0, p = 1 | 7 / 0, p = 0.016 |
| Share: higher / lower | 1 / 2 | 14 / 1 |

- **Main measure not reached.** The rule asked for 6 improvements in Gnd. Correctness passes p < 0.05, but it is a secondary measure.
- **No answer became wrong,** but A has no correct answer that could be lost. So this test cannot show harm to correct answers.
- **Lower share in B:** `6e317bcd6839-8afbd0e7e5c1` and `adba6c0ec8a8-41cf82e9a021` (a timeout, the model repeated calls).
- **Lower share in C:** `e71440999ce8-bf355a6f5a23`, 0.75 to 0. The model read episode IDs, the reference wants episode numbers.

**Seven correct answers in C, only two grounded.** The judge gets the last 20 tool results, without the calls behind them.
- In 4 of the other 5, every reference value is in that text ([judge_evidence.json](full_result_check/judge_evidence.json)).
  In three, the judge did not connect the later pages with the filtered table. In the fourth, it overlooked the page with the last value.
- In the fifth (`adba6c0ec8a8-41cf82e9a021`, 22 calls) the limit of 20 cut off most of the evidence.

**Five answers in C have every reference value but were judged incorrect.** Three list each value once, while the reference
repeats values. Two also contain values that are not in the reference.

**Judge errors:**
- `398991009da1-80e7c0d27e01` could not be judged. Its reference has 9,433 rows, and the request is larger than the Groq limit
  (47,110 of 8,000 tokens per minute). The prediction is the same in A, B and C, so leaving it out does not change the comparison.
- `adba6c0ec8a8-4d01d110d392` (C) got an empty reply from the judge. It was repeated once, in `full_result_check/eval_judge_retry/`,
  and is one of the two Gnd successes. Without the repeat, C has Gnd 1 and 6 correct answers
  (of 28 judged; p = 1 and p = 0.03).
- `comparison.json` shows Gnd as "not judged completely" because of the first question. Use `final_summary.json`.

## Comparison, fixed before the runs

- **Main measure:** Gnd per question, A to B and A to C, with the exact McNemar test. At least 6 must improve and none
  get worse for p < 0.05.
- **Also reported:** the judge's correctness, the share of reference values in the answer (our own measure), VAKRA calls,
  seconds, and every answer that became wrong.
- **Judging:** all 30 answers of A. For B and C only those whose answer or calls differ from A; an identical prediction
  keeps A's verdict. The judge has given different verdicts to the same answer before, and that must not look like an effect.
- **Repeatability:** the first request is the same in both runs, so `comparison.json` counts how often the first replies match.
- **Decision:** if B is enough, C is not needed.

## Limits

- Each variant ran once, on one model, and every answer was judged once.
- The questions are all list questions from SLOT. The results say nothing about side effects on other questions.
- The seconds include loading the table, which takes about a minute for each `menu` question in every variant.

## Commands

```bash
bash scripts/mcp1/run_list_questions.sh            # both runs, needs the model; rerunning continues
bash scripts/mcp1/evaluate_list_questions.sh A     # then B and C; needs the Groq quota, not the model
# list_questions.py compare, then list_questions_summary.py evidence and summary: the final numbers, no model and no Groq
```

The offline tests are in [offline_tests/](offline_tests/). `pipeline.sh` runs the real scripts and the real VAKRA server
with a scripted model that follows the reference path. It shows that the pipeline works, not how the real model behaves.
