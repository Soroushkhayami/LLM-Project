# S1-6, variant B. Show real column values

> Summary of all changes, with checked references: [`IMPROVEMENTS_REPORT.md`](../../IMPROVEMENTS_REPORT.md)

- **Date, who:** built 28 and 29 Dec 2026, run 30 Dec 2026, Mohammadreza Babaei, with Claude Code
- **Status:** run on the 25 questions and judged. The model uses the values: correct filters rise from 13 to 20 of 33 (unofficial count). **The
  official scores do not improve:** Tool 8 and 8, ArgN and ArgV 0, Gnd 10 without and 9 with the values.
- **Asked for in:** [issue 1, comment of 17:20](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8158318987)
  and [comment of 18:00](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8159416541)

## Result of the real run

Both runs used the same model server on Kaggle, first the values, then the baseline. Files: `../kaggle_session_4/value_hints/` and
`../kaggle_session_4/baseline_kaggle/`.

| | Baseline, SLOT (12) | Values, SLOT | Baseline, SEL (13) | Values, SEL | Baseline, all | Values, all |
|---|---|---|---|---|---|---|
| **Gnd** | 6 | 4 | 4 | 5 | **10** | **9** |
| Tool | 6 | 7 | 2 | 1 | **8** | **8** |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Filters right (unofficial) | 7 of 18 | 11 of 18 | 6 of 15 | 9 of 15 | 13 of 33 | **20 of 33** |
| Timeouts | 0 | 0 | 2 | 1 | 2 | 1 |
| Model replies | 44 | 38 | 52 | 54 | 96 | 92 |
| Real tool calls | 43 | 31 | 53 | 53 | 96 | 84 |
| Reply tokens | 4,240 | 3,127 | 5,250 | 4,520 | 9,490 | 7,647 |
| Prompt tokens | 145,304 | 130,434 | 387,555 | 414,940 | 532,859 | 545,374 |
| Seconds, without the lookup | 286.4 | 261.9 | 998.7 | 742.5 | 1,285.1 | 1,004.4 |
| Lookup, seconds | - | 12.1 | - | 122.7 | - | 134.8 |

- **Gnd of the baseline** was judged on `../kaggle_session_3/baseline_kaggle/`. All 25 predictions there are identical to the baseline of this session.
- The unofficial count compares with the Colab baseline of 28 Dec. Its filters are the same as in this baseline for 24 questions; only `soccer_2016` differs.
- There was no HTTP 524. One request in `university` lost its connection and was repeated automatically.

### Questions with another Gnd

| Question | Without / with | What happened | Caused by the values? |
|---|---|---|---|
| `talkingdata` | 0 / **1** | The model filters on "Financial Information" and answers 496, not 2,208 | yes, better |
| `world_development_indicators` | 0 / **1** | The model now makes the right filter and answers 130 | yes, better |
| `books` | **1** / 0 | Five `order_date` values were shown. The model then filtered with equal to "2020-12", got 0 rows and answered 0 instead of 193 | **yes, worse** |
| `world` | **1** / 0 | Same number, 340,238, but the model added "million units". The judge says that the unit is not in the data | possibly; the wording changed |
| `mondial_geo` | **1** / 0 | **The predictions are identical.** The judge accepted the answer once and rejected it once for "extra text" | **no**, the judge is not stable |

The official 9 is kept, and no real verdict was judged again. Two questions became better because of the values and one clearly became worse. This is too
few to prove an effect in either direction.

### Right filter, but no point

| Question | With the values | Why Gnd stays 0 |
|---|---|---|
| `cars` | finds "chevrolet malibu" and answers USA | the reference is "usa" four times |
| `computer_student` | filters on the right level, 82 rows | writes "0, 1, 2, ..." instead of the full list |
| `restaurant` | filters on the right county, answers 2.3 | the reference is 2.2960869565 |

`computer_student` is the long-list problem of the full-result check (S1-4).

## Problem

VAKRA gives no hint when a filter has a wrong value. Example, `talkingdata`: the question says "Financial Information", the model
filters on "Finance", which also exists, and answers 2,208 instead of 496.

**Names:** solved by the `mcp` fix. In the new baseline 0 of 95 calls have an unknown argument name. Three calls used a column name that
does not exist; VAKRA's error message listed the valid names and the model corrected them. So nothing was built for names.

**Values:** still wrong in the new baseline.

| Question | The model did | Stored value | Rows returned | Is the value shown now? |
|---|---|---|---|---|
| `talkingdata` | "Finance" | "Financial Information" | 2,208 | yes |
| `cars` | "Chevrolet Malibu" | "chevrolet malibu" | 0 | yes |
| `coinmarketcap` | "inactive" | "untracked" | 1,635 | yes |
| `computer_student` | "Professional" and others | "Level_500" | 0 | yes, but the model must understand it |
| `world_development_indicators` | no filter | a full sentence | - | yes |
| `restaurant` | no filter | "santa cruz county" | - | yes |
| `airline` | airport names | "CLT", "AUS" | 0 | no |
| `bike_share_1` | equal to "2013" | dates that contain 2013 | 0 | no; the lookup ran out of time before this column |

Variant C (show values only after 0 rows) would miss `talkingdata`, `coinmarketcap`, `world_development_indicators` and `restaurant`. It was
not built.

## Change

| File | Content |
|---|---|
| `scripts/mcp1/value_hints.py` | the lookup, the run, and the `prepare`, `verify` and `report` commands |
| `scripts/mcp1/run_value_hints.sh` | runs the 25 questions with the values |
| `hints.json` | the values for the 25 questions, looked up once and fixed by a hash in `config.json` |
| `offline_tests/` | `tests.py`, `results.json`, and `frozen_rules.json` (hash of the rules before the independent test) |

1. **Before the model runs**, a separate VAKRA session compares phrases of the question with every text column.
2. A column with at most 5 different values is shown in full. Otherwise at most 5 values with the longest matching phrase are shown.
3. The values are added at the end of the system message, at most 3,000 characters. Nothing else changes. No value, name or call is
   corrected.
4. The lookup stops after 60 s and its time is taken off the question's 300 s. Loading the table stops after 90 s; then the question has
   no values and the message is as in the baseline.

VAKRA's files and metrics are not changed. The code does not import or need the full-result check (S1-4) or the text-call check (S1-5).

## Reasons

| Choice | Reason |
|---|---|
| A separate session | VAKRA numbers its tables per session (`filtered_x_1`). Extra calls in the agent's session would shift the numbers, and the official evaluator could not replay the calls. |
| Before the run, not after an error | Four of the six target questions never get 0 rows. |
| At most 5 values and 3,000 characters | Requested in the issue. Long prompts may confuse a model. |
| No automatic correction | The score must come from the model's own decision. |
| Values fixed in a file | With a time limit, two lookups of a very large table can differ. |

## References

None of them tests this on VAKRA with our 7B model. The abstracts and the passages named here were read, not the full papers.

| Source | What it says | Caution |
|---|---|---|
| [VAKRA](https://arxiv.org/abs/2608.12282), Table 4 | Qwen-2.5-72B falls from 77.0 (ArgN) to 51.5 (ArgV) in SLOT, and stays at 41.0 in SEL | another model size |
| [MAG-SQL](https://arxiv.org/abs/2408.07930), Table 3 | without value retrieval 55.93 instead of 57.62 (GPT-3.5, BIRD dev) | small effect; there the values mainly help to choose the column |
| [CHESS](https://arxiv.org/abs/2405.16755), Table 4 | without `retrieve_entity` and `retrieve_context` 4.76 points less | both were replaced together by a random example and all column descriptions, on 147 questions, so this is not the effect of values alone |
| [DIVER](https://arxiv.org/abs/2602.12064) | up to 10.82% better execution accuracy | the whole system, not the values alone |
| [The Constraint Tax](https://arxiv.org/abs/2605.26128) | a forced tool-call schema lowered Qwen2.5-1.5B from 91.5% to 48.0% | one task, small models; it is why we do not force names |

That long prompts confuse models is cited by CHESS from *Lost in the Middle*. CHESS adds that newer models cope better, so for our model
this is an assumption.

## Tests without a model

### Is the right value shown? Questions from the training split

The reference answers were used only to judge the lookup. `mini_dev` and `final` were left out; only the ids of `final` were read. The two
parts have different domains. The rules were fixed (`frozen_rules.json`) before the independent part was run for the first time, and
were not changed afterwards.

| | Tuning, 16 domains | **Independent, 16 domains** |
|---|---|---|
| Questions | 64 | 64 |
| Right values shown | 77 of 98 | **58 of 76** |
| - SLOT | 39 of 48 | 27 of 33 |
| - SEL | 38 of 50 | 31 of 43 |
| **Values that are not written exactly in the question** | 24 of 37 | **10 of 19** |
| Questions with all values shown | 51 of 64 | 49 of 64 |
| Table not loaded, so no values | 6 | 4 |

The row in bold matters most: a value that is written exactly in the question can be copied by the model without help. "Shown" does not mean
that the model will use it. Tuning used a limit of 120 s, the independent part the final 60 s.

### Time limit

Right values shown, by limit:

| Limit | 15 s | 30 s | 60 s | 90 s | 120 s |
|---|---|---|---|---|---|
| Tuning (98 values) | 71 | 72 | 75 | 77 | 77 |
| Independent (76 values) | 58 | 58 | 58 | not run | not run |

60 s was kept. On the independent part 15 s would have been enough. On the tuning part 60 s found 4 more values.

### Cost for the 25 questions

| | SLOT, 12 | SEL, 13 | All, 25 |
|---|---|---|---|
| Extra VAKRA calls | 321 | 330 | 651 |
| Lookup time, taken off the 300 s | 12 s | 123 s | 135 s |
| Starting the extra session and loading the table, not taken off | 171 s | 186 s | 357 s |
| Characters added to the system message, on average | 724 | 609 | 664 |
| Questions without any value | 1 | 2 | 3 |
| Questions that reached 60 s | 0 | 1 | 1 |

- Two questions take 73% of the lookup time: `bike_share_1` (60 s, stopped by the limit) and `authors` (38 s). All others need less than 8 s.
- Together this is about 20 s per question, next to 51 s per question in the new baseline.
- The text is sent again with every model request, so the model also reads more tokens.
- The times were measured on one computer. Starting and closing the session can take longer than 90 s in total: the 90 s limit covers
  only the loading.

### Other tests

| Test | Result |
|---|---|
| Values with special characters (`O'Neil`, `C++ [beta]`, line breaks, other alphabets) | 24 of 24 found |
| 1,000 random tables | no invented value, never more than 5, every call counted |
| Time limit, a column with an error, a lost server | what was found is kept; without values the message is as in the baseline |
| **No reference answers:** 25 questions looked up with only a copy of the input folder, and every opened file logged | no file with reference answers among 6,014 |
| **All extra calls counted:** compared with every request that the sessions sent | 654 of 654 |
| Second lookup of the 25 questions | same text for 24; `bike_share_1` differs because it reaches the time limit |
| **Table numbers unchanged:** saved baseline replies sent by a fake model, once without and once with the values | 95 of 95 requests are the same except for the added text; 25 of 25 predictions are the same |

The last test also gives Tool 8, ArgN 0, ArgV 0, as in the baseline. The fake model cannot react to the values, so this tests the code and is
**not** a result.

## What worked and what did not

- **Did not work: the first version.** It searched all phrases with one very long pattern. One call on 1.3 million different timestamps took
  50 s, and `menu` and `codebase_comments` ran out of time. It showed 33 of 49 values on a smaller tuning sample.
- **Fixed before the rules were frozen:** the first search uses only the first word of each phrase; date and number columns are searched only
  if the question has a digit; few remaining values are compared in our code.
- **Did not work: no limit on loading.** One table took more than 800 s to load. Loading now stops after 90 s.
- **Two text rules were wrong in the first version:** titles that start with "The" ("The Prophet"), and "Russia" against "Russian Federation".
- **The leak test failed at first because of the test itself:** it took Python files such as `output_parsers` for reference files, and compared
  tool calls with all requests of a session. The test was corrected; the lookup was not changed.
- **Worked in the real run:** the model uses the values. 7 more reference filters are right.
- **Did not work:** the text says that a filter needs the exact stored value. For a date column this led the model to a filter for equality (`books`).
  Not changed after the run. A next version could leave out date columns.

## Limits

- **One run, 25 questions, and a judge that changes its verdict on identical predictions** (`mondial_geo` here, `olympics` before). A difference of one point in
  Gnd means nothing.

- **`airline` may even get a misleading value.** Only the longest matching phrase counts, so the description of the Austin airport is shown
  and the one of Charlotte, which the reference uses, is not. The rules were already fixed when this was seen, so it was not changed.
- Some columns shown do not matter (`coinmarketcap`: 12 columns matched the word "coin"). This may distract the model.
- Numbers are not looked up, so wrong number columns (`menu`, `soccer_2016`) are not helped.
- Synonyms and codes are not found, unless the column has at most 5 values.
- Very large tables stay a problem: `bike_share_1` reached the limit.
- The 25 questions were known when the rules were written. Only the independent part is a fair test of the lookup.
- `computer_student` and `coinmarketcap` also need a long list, which is the topic of S1-4. Alone, this change can improve Gnd in about
  4 questions. With 4 better and none worse, p = 0.125 (exact McNemar test), so 25 questions cannot prove the effect.
- **ArgV can stay 0 even if the values are right**, because it depends on ArgN, which is 0: the model leaves out optional arguments.

## Comparison with the new baseline

Same 25 questions, model and settings; the values are the only difference. Official ArgV, ArgN, Tool and Gnd, separately for SLOT and SEL. In
addition, `report` writes an **unofficial** count: filters of the reference that the model made with the same tool, column, condition and
value. In the new baseline this is 13 of 33 (SLOT 7 of 18, SEL 6 of 15). It counts another correct way, such as in `books`, as wrong.
Time, tokens, extra calls and questions that became worse are reported too.
