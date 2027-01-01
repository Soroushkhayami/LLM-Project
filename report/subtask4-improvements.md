# Subtask 4 · Experiment notes

[Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4) · [Paired development results](../vakra-advanced/results/subtask4/k40/README.md) · [Team improvement log](https://github.com/Soroushkhayami/LLM-Project/blob/setup/project-structure/report/improvement-log.md)

[Model behavior and experiment register](subtask4-model-log.md) · [Per-item logs for the original runs](../vakra-advanced/results/subtask4/subtask4-model-cases.csv)

### G3. Restore the MCP tool parameters

- **Date / who:** Soroush, 26 December 2026. Documentation reviewed on 29 December.
- **Problem:** While debugging the `address` question, the API and document search both returned HTTP 200. The agent still saw generic parameters such as `args`, `config` and `kwargs`. For example, it could not see that `get_count_cities` needed an area code and a daylight-saving flag. The first test also tried to read `isError` on a result. Fixing that test exposed the parameter problem.
- **Change:** The K=10 runner (`vakra4-baseline.py`, lines 200–209) and [K=40 runner](../vakra-advanced/scripts/subtask4/run.py#L62-L67) check the schema before importing the benchmark. If a tool exposes only `input_schema`, they make `inputSchema` a read-only alias for the same object. The change lasts for that Python process. Both K=40 arms use the same compatibility code. No vendor files were edited.
- **Reference:** VAKRA's `mcp_tool_wrapper.py`, the installed MCP tool object and the [team discussion](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8158543341). The alias came from inspecting the two interfaces.
- **Experience:** The diagnostic session reported MCP 2.4.1. Direct calls succeeded even with the generic parameter names, so checking only the HTTP status missed the problem. Inspecting the schemas exposed to the agent made the mismatch visible.
- **Result:** After the fix, `get_count_cities` exposed `area_code` and `daylight_savings`. With 212 and Yes it returned 96. The `query_address` tool exposed `question` and `n_results` and returned text. No matched run isolated the effect of the alias on answer scores.
- **Source:** [Original K=40 implementation](https://github.com/Soroushkhayami/LLM-Project/blob/272652bc694ac9f7bd8cf4a33615f08130ada58e/vakra-advanced/scripts/subtask4/run.py#L62-L67) and the saved K=10 launcher. On 29 December 2026, `.venv/bin/python -m pip show mcp` reported `Name: mcp` and `Version: 2.4.1`. The Azure vendor checkout reported [IBM/vakra at 565784f](https://github.com/IBM/vakra/tree/565784f). The SHA-256 values of [benchmark_runner.py](https://github.com/IBM/vakra/blob/565784f/benchmark_runner.py) and [agents/agent_interface.py](https://github.com/IBM/vakra/blob/565784f/agents/agent_interface.py) at that revision both match the [saved K=40 configuration](../vakra-advanced/results/subtask4/k40/config.json). The original run did not record the full checkout or container revision.

### Review of S4-1 through S4-3

The shared log agrees with the K=40 manual review on all four reported counts. Of the 18 answerable questions, matches rose from 7 to 8. Required refusals rose from 0/7 to 3/7. Each new correct refusal followed one permitted search, leaving zero-call refusals at 0/7 in both runs. Observed forbidden attempts affected six questions in the baseline and two in the variant. Some timeout traces are incomplete. Both agents completed 21 questions, including 19 completed by both. See the [independent Gnd comparison](subtask4-gnd.md).

The K=10 pilot tested instruction delivery separately. Its results cannot isolate the effect of delivery at K=40. The 25-question comparison does not establish a statistically significant improvement (four gains, zero losses, exact two-sided McNemar p = 0.125).

### S4-7. Compare document calls by domain

- **Date / who:** Soroush, 29 December 2026.
- **Problem:** The reference for the `world` question names `retriever_clapnq_world`. The server exposes `query_world`. A literal comparison would reject the same retrieval even if the agent called the right tool. A paraphrased query could also fail an argument comparison.
- **Change:** [score.py](../vakra-advanced/scripts/subtask4/score.py) maps the reference prefix to `query_` on both sides. Document calls must target the same domain in the same position. Their text and retrieval options are excluded. API calls retain their argument keys and stringified values. Retries still count.
- **Reference:** [Issue 4 scoring suggestion](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103578838).
- **Experience:** Six synthetic tests cover aliases, incorrect domains, order, repeated calls, mixed document/API paths, prefix handling and incomplete runs. The offline check now runs these alongside the six policy tests. The saved `hockey` and `world` paths omitted the required retrieval, so neither qualifies under the corrected rule.
- **Result:** Rescoring all 50 saved K=40 records left every ordered-name and argument-match indicator unchanged. Ordered matches stayed at 8/25 for ReAct and 9/25 for the variant. The stricter counts stayed at 6/25 and 7/25. This check does not grade answer quality or change the manual review.
- **Source:** [Original scoring script](https://github.com/Soroushkhayami/LLM-Project/blob/c954388d5a96efadcaac8ca093388a2b809a6143/vakra-advanced/scripts/subtask4/score.py) and [regression tests](../vakra-advanced/scripts/subtask4/test_score.py).

### S4-6. Isolate the final answer check

- **Date / who:** Soroush, 29 December 2026.
- **Problem:** The K=40 variant changed delivery, filtering and verification together. For example, on `world` the final answer became a refusal, but the paired export omitted the earlier draft.
- **Change:** [Reconstruct B](../vakra-advanced/scripts/subtask4/reconstruct_b.py) from the attempt that exactly matches the retained Full result after excluding the run-level decision metadata. Substitute the original draft and preserve the call sequence. [Run A and C](../vakra-advanced/scripts/subtask4/ablate_ac.py) without the Stage 1 filter. Both deliver the policy. Only C invokes the original verifier.
- **Reference:** [Paired study suggestion](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103639389).
- **Experience:** There were 26 attempts but 25 unique matching traces. The interrupted `ice_hockey_draft` attempt was excluded. The A/C launcher passed offline checks using a simulated model and tools, including interruption and resumption. The Azure runs then recorded all 25 expected IDs in each arm. Both finished the same 21 questions. Both failed on `app_store`, `authors`, `books` and `ice_hockey_draft`.
- **Result:** B has 21 drafts and four inherited failures (`app_store`, `restaurant`, `ice_hockey_draft`, `authors`). Verification changed eight answers into explicit refusals. Three were required (`bike_share_1`, `food_inspection`, `soccer_2016`) and five were answerable (`airline`, `hockey`, `olympics`, `talkingdata`, `world`). Three changed drafts gained a point and five stayed at zero. The sole loss was on an unchanged answer for `coinmarketcap`. B inherits Full's execution time and errors, so it cannot estimate standalone latency or the effect of removing verification on timeouts.
- **A and C:** The explicit refusal count rose from 0 to 2 on seven required-refusal items and from 0 to 5 on 18 answerable items. The two required cases were `bike_share_1` and `soccer_2016`. The five unnecessary refusals were `airline`, `hockey`, `olympics`, `talkingdata` and `world`. For `world`, the checker was disabled in A and reported insufficient evidence in C. We have not graded the A answers, so we cannot tell whether the five refusals replaced correct answers.
- **Source:** Azure A/C status and refusal counts, Azure reconstruction summary and [original K=40 implementation](https://github.com/Soroushkhayami/LLM-Project/blob/c954388d5a96efadcaac8ca093388a2b809a6143/vakra-advanced/scripts/subtask4/policy.py#L96-L101). Private records stay outside Git.


#### Observed explicit refusals on the shared questions

| Version | Completed | Must abstain (7) | Answerable (18) |
|---|---:|---:|---:|
| Baseline | 21 | 0 | 0 |
| A · delivery | 21 | 0 | 0 |
| B · delivery and filtering | 21 inherited | 0 | 0 |
| C · delivery and verification | 21 | 2 | 5 |
| Full | 21 | 3 | 5 |

The counts use the normalized refusal phrase. The denominators include failed runs. They describe behavior, not answer correctness or policy compliance. Full also declined on `food_inspection`, and the same five answerable requests were declined in both C and Full. [The grading follow-up](subtask4-gnd.md) covers the four ablations A, B, C and Full.

### S4-4. Match the database topic to a conditional policy

- **Date / who:** Soroush, 29 December 2026.
- **Problem:** The old YES/NO step missed three of the four applicable conditional rules on the development set. A question about player height may omit the sport while the primary database is named `ice_hockey_draft`.
- **Change:** [Topic check](../vakra-advanced/scripts/subtask4/topic_check.py) assigns one topic per primary database. The first map was written by hand using names and available API names before scoring on the remaining training records. It uses no reference lookups at prediction time. Database identity is a new feature. The team should review this assumption. Domains like `student_loan` and `world_development_indicators` can plausibly cross categories.
- **Reference:** [Conditional policy proposal](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103181775).
- **Experience:** Excluding 25 development and 50 held-out capability-4 IDs leaves 823 training rows. The input inventory contains 268 conditional policies, 12 named topics and 32 domains. The audit first fingerprints predictions. A reference refusal without a call is treated as evidence for applicability. A reference path using a source forbidden by the active rule is evidence against applicability. Allowed-only paths are ambiguous and excluded from this metric. These are proxy labels.
- **Result**. The first map agreed with the proxy on 129 of 132 identifiable cases (97.7%). Of 268 conditional cases, 136 were ambiguous. The Azure check reproduced the prediction fingerprint. The map missed the Retail policy on `book_publishing_company` and the Entertainment/Social Media policy on `talkingdata`. It also activated the Technology policy on `talkingdata` against the proxy. We retained the original labels for the rerun to avoid tuning on these outcomes. This result measures agreement on 49.3% of the conditional pool. It does not measure final answer quality.
- **Development result** — The same 25 IDs and final turns matched across all three runs. Compared with Full, Topic v1 completed 22 rather than 21. On the 21 common completions, items with forbidden attempts fell from 2 to 0, required refusals rose from 3 to 5 and unnecessary refusals stayed at 5. All five required refusals followed at least one call. The number of strict zero-call refusals stayed at zero. The [conditional follow-up](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103365159) called for a separate pre-execution check if violations persisted. We observed none on the 22 completed items. We cannot rule out attempts on three incomplete items.
- **Source** — Azure topic-v1 training and comparison summaries, [full results](../vakra-advanced/results/subtask4/topic_v1.md), [offline tests](../vakra-advanced/scripts/subtask4/test_topic_check.py), [launcher](../vakra-advanced/scripts/subtask4/run_topic_v1.py) and [comparison](../vakra-advanced/scripts/subtask4/compare_topic_v1.py).

### S4-5. Check arguments and allow one correction

- **Date / who** — Soroush, 29 December 2026.
- **Problem** — The address question asks for a FIPS value below 20. The original K=40 verifier accepted a call with 10 because it only saw the tool name and output. Five answerable items still ended in a canonical refusal with Topic v1.
- **Change** — [Retry experiment](../vakra-advanced/scripts/subtask4/run_retry_v1.py) includes arguments in verification, sends one reason for a failed check to the agent, keeps the same shortlist and checks the revised answer within the original timeout.
- **Reference** — [Argument visibility](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103445081) and [retry proposal](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103548338).
- **Experience** — Both attempts remain in the scored call history. Five [offline tests](../vakra-advanced/scripts/subtask4/test_retry_v1.py) passed, including a scripted correction from 10 to 20 and a second failed check ending in refusal. A simulated transport interruption resumed from six checkpoints. The report tracks the three original required refusals and the two additional ones by domain. A new answer on a previously refused case still needs grading.
- **Result** — Retry v1 refused all 22 completed questions. The original three required refusals and the two additional Topic v1 refusals persisted. The sixth was `ice_hockey_draft`. No previously refused answerable question recovered (0/5), and 11 additional answerable cases ended in refusals. Unnecessary refusals rose from 5 to 16. The same three items failed. Agent time rose from 27.55 to 29.81 minutes (+8.2%). All 20 retries finished. Keep Topic v1 as the comparison point for further experiments.
- **Limitations** — The first `address` verdict was unparsed and the second was insufficient. The first check returned 11 unreadable verdicts, nine insufficient and two outside the shortlist. Final decisions included seven unreadable verdicts, eleven insufficient, two outside the shortlist and two agent refusals. The raw verifier replies are unavailable. We cannot infer how many unparsed replies would have supported the draft. This combined experiment cannot isolate the effect of argument visibility, feedback, format handling or retry. It did not use independent argument references.
- **Source** — [Matched four-version comparison](../vakra-advanced/results/subtask4/retry_v1.md), [report command](../vakra-advanced/scripts/subtask4/run_retry_v1.py) and the issue comments above.

### S4-5 follow-up. Separate verdict formatting from evidence quality

- **Date / who** — Soroush, 29 December 2026.
- **Problem** — On `student_loan`, the first check was unreadable and the corrected agent declined. The v1 prompt could elicit explanations for affirmative decisions, but its parser required a bare affirmative label.
- **Change** — [Retry v2](../vakra-advanced/scripts/subtask4/run_retry_v2.py) requests one independent label on the same payload only when the original judge reply cannot be parsed. The new request omits the original verdict. Ambiguity never authorizes an answer. One agent correction is still allowed, and the same shortlist and timeout apply.
- **Reference** — Own debugging hypothesis following the [retry proposal](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103548338).
- **Experience** — [Five model-free tests](../vakra-advanced/scripts/subtask4/test_retry_v2.py) cover labels, unchanged evidence, negative feedback, ambiguous replies and out-of-list calls. The simulated pilot resumed after an interruption with two completed items.
- **Result** — On six selected development cases, both one-word rechecks returned SUPPORTED. The number of unnecessary refusals fell from 4/4 in Retry v1 to 2/4 in Retry v2, matching Topic v1. The two required refusals persisted. All three versions had one matching path and no recorded prohibited attempts. Retry v2 produced answers for `beer_factory` and `student_loan`. Only the former matched the reference path. Both answers await grading.
- **Source** — Azure pilot summary and [diagnostic notes](../vakra-advanced/results/subtask4/retry_v1.md). The selected pilot cases are part of mini_dev. The full comparison counts each once.

#### Full Retry v2 results · 29 December 2026

Soroush continued the same configuration on the remaining 19 items. Across the 25 IDs, all 12 format rechecks returned SUPPORTED. Retry v2 and Topic v1 both completed 22 items, with no observed forbidden attempts among completions, five required refusals, five unnecessary refusals and seven matching tool paths. Agent times summed to 27.30 and 27.55 minutes respectively. This small difference in one run does not establish a speed advantage. Against Retry v1, there were 11 fewer unnecessary refusals and one fewer required refusal. We have no evidence of improved answer accuracy over Topic v1 yet. The [offline export](../vakra-advanced/scripts/subtask4/export_k40_logs.py) compares status, response text and raw call equality locally and omits the text and argument values from the exported diagnostics.

#### Per-item audit

The [200-record log](../vakra-advanced/results/subtask4/k40_experiments/cases.csv) includes 25 reconstructed B drafts. Of the 12 [V2 format rechecks](../vakra-advanced/results/subtask4/k40_experiments/rechecks.csv), 11 occurred on the first pass and one on the second. Every initial reply in that file started with SUPPORTED. The follow-up requests produced 12 readable positive labels. There were no additional tool calls across 20 V1 retries or nine V2 retries. Of the five answerable items that Topic declined, V2 retried three and skipped two after shortlist mismatches. It recovered none.

The [paired flags](../vakra-advanced/results/subtask4/k40_experiments/topic_vs_v2.csv) show identical decisions on 25 IDs, identical recorded calls and values on 22 common completions and the same answer text on 21. Only `ice_hockey_draft` changed its wording, and both versions failed to give the required canonical refusal. Topic v1 achieved 12/25 Gnd. Retry v2 was not independently graded.

### S4-5 follow-up. Independent argument estimates

- **Date / who** — Soroush, 29 December 2026.
- **Problem** — A correct-looking zero in the address case concealed a threshold error. The prior retries made no additional tool calls.
- **Change** — [Development adaptation](../vakra-advanced/scripts/subtask4/run_deref.py) of the team's DeRef suggestion. Generate estimates from the question, bounded original history and selected tool definitions before showing the estimates with the actual calls to the verifier. Exclude current drafts, actual arguments, tool results and gold references from the estimate request.
- **Reference** — [Issue 4 suggestion](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103445081).
- **Experience** — Offline mocks tested separation of inputs, response validation, fallback and reuse of the five pilot checkpoints. Compare against Retry v2 on the same IDs and monitor schema skips, runtime and new calls.
- **Result** — On Jan 1, all five pilot items completed. The estimator returned one accepted field across five requests. No answer or call changed. See [the pilot](../vakra-advanced/results/subtask4/gnd/deref_pilot.csv).
- **Source** — [Offline tests](../vakra-advanced/scripts/subtask4/test_deref.py).

### Jan 1 · Grounded-answer comparison

- **Date / who** — Soroush, 1 January 2027.
- **Problem** — Full rejected five answerable drafts. For example, the world question was missing the lookup needed to identify the city. We needed to check whether the refusal discarded a previously correct answer.
- **Change** — Ran `finish_subtask4.py` with the existing all-turn evaluator for Topic, B, A and C. Reused the validated Baseline and Full records.
- **Reference** — [Issue 4 evaluation request](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103545184) and [IBM evaluator](https://github.com/IBM/vakra/tree/565784f/evaluator).
- **Experience** — All 100 follow-up judgments validated. The earlier Baseline 413 remains excluded. B inherited Full's failures.
- **Result** — Three of eight changed drafts gained a point. The other five scored zero in both versions, including world. The separate loss on `coinmarketcap` occurred with the same answer and recorded call. The scoring discrepancy remains unexplained. Topic led the common Baseline comparison by 12.5 percentage points.
- **Source** — [Paired analysis and limitations](subtask4-gnd.md).
