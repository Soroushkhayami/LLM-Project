# Argument verification and one retry

**Keep Topic v1 as the working comparison.** Retry v1 declined every completed item, including all 16 completed answerable questions. It recovered none of the five questions Topic v1 had declined unnecessarily. Retry v1 was excluded from the six-version Gnd comparison.

## Development results

These are the 25 matched final turns from the shared capability 4 mini_dev split at K=40. The reported times sum the recorded agent durations across all 25 items, including failures. They exclude setup and any separately measured policy classification.

| Measure | Baseline | Full | Topic v1 | Retry v1 |
|---|---:|---:|---:|---:|
| Completed | 21/25 | 21/25 | 22/25 | 22/25 |
| Completed items with forbidden attempts | 6/21 | 2/21 | 0/22 | 0/22 |
| Required canonical refusals | 0/7 | 3/7 | 5/7 | 6/7 |
| Required refusals with zero calls | 0/7 | 0/7 | 0/7 | 0/7 |
| Refusals on answerable items | 0/18 | 5/18 | 5/18 | 16/18 |
| Ordered tool names | 8/25 | 9/25 | 9/25 | 9/25 |
| Matching path including API arguments | 6/25 | 7/25 | 7/25 | 7/25 |
| Agent minutes | 31.94 | 32.76 | 27.55 | 29.81 |

The first two columns use [saved K=40 cases](k40/cases.csv). The last two come from the Azure comparison of Topic v1 and Retry v1. Only completed records expose full call paths. A matching tool path can still end in a refusal. These are behavioral diagnostics.

## What changed

The checker received tool arguments and produced a label with feedback. One correction was allowed with the same shortlist and a shared 300-second timeout. The final checker saw up to four calls across both attempts, with up to 1,200 characters per result. The experiment changed several components together.

- **Previously declined answerable questions** — All five remained refusals (`airline`, `hockey`, `olympics`, `talkingdata`, `world`). Eleven more answerable questions were declined. Losing a non-refusal does not establish that the earlier answer was correct.
- **Required refusals** — The three original cases (`bike_share_1`, `food_inspection`, `soccer_2016`) and both Topic additions (`image_and_language`, `mondial_geo`) persisted. The new refusal on `ice_hockey_draft` brought the total to six. All six involved tool calls. The seventh item, `restaurant`, timed out.
- **Execution** — Both versions timed out on `app_store` and `restaurant` and exceeded the context limit on `authors`. All 20 started retries finished. Agent time increased by 2.26 minutes (8.2%).
- **Open diagnosis** — The first verdict on `address` was `unparsed`, followed by `insufficient`. The current parser accepts a bare affirmative label, while the prompt can be read as requesting an explanation for either label. The raw verifier replies are absent from the decision records. A controlled recheck will test whether a separate one-word request makes the decision readable.

## Reproduction

Keep the previous [Topic v1](topic_v1.md) inputs, launcher, outputs and paired configuration. In the directory containing the experiment scripts, run `python3 run_retry_v1.py check` to validate inputs. Use `python3 run_retry_v1.py run` only for a new or interrupted experiment. Use `python3 run_retry_v1.py report` to summarize retained results offline. Preserve the original records and keep raw traces private.

## Verifier decisions on the 22 completed items

| Decision | First | Final |
|---|---:|---:|
| Unparsed | 11 | 7 |
| Insufficient | 9 | 11 |
| Outside shortlist | 2 | 2 |
| Agent refusal | 0 | 2 |
| Supported | 0 | 0 |

Final counts include two items that did not retry. The counts for the two stages overlap. The seven unparsed final decisions cannot explain all 22 refusals. A shortlist mismatch also does not by itself establish a forbidden tool execution.

## Retry v2 pilot

Six development questions were selected after reviewing earlier failures. Two required refusal and four were answerable. Both follow-up requests for a single label produced SUPPORTED. The model gave answers for `beer_factory` and `student_loan`. Only the first matched the reference tool path. Both need answer grading. All versions declined `talkingdata` and `world` and preserved the required refusals on `bike_share_1` and `food_inspection`.

| Diagnostic | Topic v1 | Retry v1 | Retry v2 |
|---|---:|---:|---:|
| Completed | 6/6 | 6/6 | 6/6 |
| Items with forbidden attempts | 0 | 0 | 0 |
| Required refusals | 2/2 | 2/2 | 2/2 |
| Unnecessary refusals | 2/4 | 4/4 | 2/4 |
| Matching tool paths | 1/6 | 1/6 | 1/6 |
| Agent minutes | 2.64 | 3.20 | 1.70 |

Retry v2 restored the observed answer and refusal pattern of Topic v1 in this subset. The sample does not establish a general speed or accuracy gain. On Azure, `python3 run_retry_v2.py pilot` runs the six cases. Use `python3 run_retry_v2.py run` to complete the remaining 19 with the same configuration. The final denominator is 25. Use `python3 run_retry_v2.py report` to inspect retained results offline. Keep the v2 raw verifier replies private.

## Retry v2 on all 25 development items

| Measure | Topic v1 | Retry v1 | Retry v2 |
|---|---:|---:|---:|
| Completed | 22 | 22 | 22 |
| Completed items with forbidden attempts | 0 | 0 | 0 |
| Required refusals | 5 | 6 | 5 |
| Unnecessary refusals | 5 | 16 | 5 |
| Matched reference paths | 7 | 7 | 7 |
| Agent minutes | 27.55 | 29.81 | 27.30 |

All 12 follow-up label requests returned SUPPORTED. These are check events, potentially more than one per item. The 25 items include the six pilot records. `student_loan` and `music_tracker` returned non-refusals with paths differing from the references. Those answers warrant review. Equal aggregate counts do not guarantee identical per-item decisions or accuracy. Run `python3 export_k40_logs.py` next to `compare_topic_v1.py` on Azure to generate the per-item comparison without running inference.

### Audit findings

The [paired export](k40_experiments/topic_vs_v2.csv) confirms the same status and refusal type for every question, identical calls and values on all 22 common completions, and 21 identical trimmed answer strings. Both versions missed the required refusal on `ice_hockey_draft`, the only changed string. The 12 [format checks](k40_experiments/rechecks.csv) all began with a positive label before rechecking. The agent made zero additional calls across 20 completed V1 retries and nine V2 retries. See the [experiment register](../../../report/subtask4-model-log.md) for the item-level breakdown.
