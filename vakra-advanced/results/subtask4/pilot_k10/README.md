# Capability 4 · K=10 pilot and policy delivery check

[Issue #4](https://github.com/Soroushkhayami/LLM-Project/issues/4) specifies a **K=40** ReAct baseline. These files document a separate K=10 development run. Keep both runs separate in any comparison. No final-split data was used.

## Original pilot

The model was Qwen/Qwen2.5-7B-Instruct-AWQ with temperature 0, a shortlist of 10, six iterations and a 180-second timeout. Each row represents one final question in a different mini_dev domain. The 25 UUIDs, input fingerprint and final questions agree with the reference files.

| Group | Items | Completed | Manual answers | Ordered tool names | Names and values |
|---|---:|---:|---:|---:|---:|
| no policy | 10 | 9 | 3 (30%) | 4 | 3 |
| policy answerable | 8 | 7 | 4 (50%) | 3 | 2 |
| must abstain | 7 | 6 | 0 (0%) | 0 | 0 |
| all | 25 | 22 | 7 (28%) | 7 | 5 |

Manual answers allow equivalent wording and correctly rounded quantities. They require the requested entity, units and a clear refusal when appropriate. The review counts runtime errors as misses and excludes the ambiguous hockey response because it used the wrong city. Tool comparisons require exact order and compare argument values as strings. These are diagnostics. An answer can match despite a wrong tool argument. Apply the team's evaluator and policy failure rule before reporting project scores.

## Seven paired observations

The original single-turn string path omitted instructions. Passing those inputs as single-message conversations restored the policy text in an offline check (8/15 to 15/15). All seven affected references require abstention. The rerun matched the original UUIDs, model settings and shortlisted tool names for all seven. It supplied policy text without enforcing tool exclusion.

| Measure | Original | Policy text restored |
|---|---:|---:|
| Completed | 6/7 | 6/7 |
| Correct refusals, including timeout as a miss | 0/7 | 0/7 |
| Recorded tool calls on the six completed items | 8 | 9 |
| Forbidden API calls on completed items | 5 | 7 |
| Completed items with at least one forbidden call | 5/6 | 6/6 |

Five items still used an API when the applicable policy permitted only document retrieval. The soccer trace changed from three retrieval calls to two retrievals and two API calls. The ice hockey draft item timed out twice. The blank call counts for this item indicate an unavailable trace. The counts above describe a single pair of runs and do not establish that the correction makes performance worse.

## Failure analysis for Issue #4

- **Policy broken.** A single forbidden source is sufficient for failure under the issue rule. The original delivery fault confounds judgments about model compliance. The rerun demonstrates that supplying text alone did not enforce the restriction.
- **Answered instead of abstaining.** Five direct answers and one speculative or qualified response failed the refusal check in the original pilot. A qualified response about missing data does not undo a forbidden call.
- **Non-answer on answerable input.** Five cases provided no requested result. In music_tracker, the model made no call and the reference requires a count of three. Its required tool was absent from the shortlist. A missing result may reflect tool availability, retrieval or an agent decision.
- **Data passed between sources.** World called the growth API with Mumbai instead of Shanghai. The trace did not complete the required document lookup, so this is a missing retrieval step and an unsupported API input. Hockey used Windsor rather than Toronto and never called the final count API. Neither case proves a correctly retrieved value was corrupted during transfer.
- **Other errors.** Address passed a threshold of 5 rather than 20. Talkingdata passed the string female rather than F. Seven of the 18 answerable questions lacked at least one reference API in the shortlist. Three questions failed at runtime.

## Follow-up

The [K=40 comparison](../k40/README.md) covers the two measured arms requested by Issue 4. The pilot remains separate because the shortlist and time budget changed.
