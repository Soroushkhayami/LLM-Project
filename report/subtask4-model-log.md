# Subtask 4 | Model behavior and experiment log

**Soroush Khayami · 25 December 2026 – 1 January 2027 · Development results**

[Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4) · [Shared improvement log](https://github.com/Soroushkhayami/LLM-Project/blob/setup/project-structure/report/improvement-log.md) · [Original paired results](https://github.com/Soroushkhayami/LLM-Project/tree/c954388d5a96efadcaac8ca093388a2b809a6143/vakra-advanced/results/subtask4)

**Working decision.** Keep Topic v1 as the comparison point. It recorded no forbidden attempts in 22 completed items, although it still declined five answerable questions. Retry v1 declined every completed question. Retry v2 matched Topic v1 on all five reported counts across 25 questions. The difference in summed agent time was 15 seconds. The paired export shows identical recorded calls and argument values on all 22 common completions. Only one answer string changed. Topic scored 12/25 Gnd. The retry arms have diagnostic results only.

## Setup and scope

| Setting | Recorded value |
|---|---|
| Model | Qwen/Qwen2.5-7B-Instruct-AWQ, temperature 0 |
| Serving and execution | vLLM on a Colab Tesla T4. Azure ran the benchmark, Docker, MCP and retrieval. |
| Context | The endpoint rejected an initial request of at least 32,769 input tokens against its 32,768-token limit. |
| Pilot | K=10, six agent iterations, 180 seconds per item |
| Main comparison | K=40, upstream iteration default, 300 seconds per item including the corrective pass where enabled |
| Shared split | 25 mini_dev final turns in 25 domains. Ten without a policy, eight answerable with a policy, seven requiring refusal. No final-split scores. |
| Provenance | MCP 2.4.1 with the schema alias. IBM/vakra checkout 565784f was verified on 29 December. The runner and agent source hashes match the saved configuration. The original container revision was not captured. |

Metrics describe this deployment. A timeout alone cannot identify whether the model, tool, server or connection caused the delay. A completed run can still contain a wrong answer or a refusal. A matching path can likewise end in refusal.

## What the outputs show

| Example | What happened | What to check |
|---|---|---|
| `address` | The question asks for a threshold below 20. The K=10 call used 5. Both original K=40 agents used 10. The answer still matched 0%. | Check argument values before trusting a numerical match. |
| `student_loan` | Both original K=40 agents called the expected tool with `UCSD` and `peace corps`. The reference used `ucsd` and `peace_corps`. Both returned zero instead of five. | Investigate normalization. This comparison alone cannot establish which field caused the error. |
| `world` | The original K=40 agents passed an unresolved description as a city name. No retrieval supplied Shanghai. | Verify that intermediate entities have actually been resolved. |
| `mondial_geo` | Full accepted a river list after an API attempt despite a document-only restriction. Topic v1 limited the agent to documents and the agent declined. | Separate source selection from answer verification. |
| `beer_factory` | Both original K=40 answers matched 20.65% and the expected call. Retry v1 declined. Retry v2 gave an answer with a matching path. | Recheck answer content before claiming recovery. |
| `authors` and `app_store` | The former repeatedly exceeded the context limit. The latter timed out in the original paired runs, Topic v1 and Retry v1. | Keep these failures in the denominator. The incomplete traces do not establish which calls ran. |

## Experiment register

Each row identifies the question or problem, change, observed result and evidence. K=10 and K=40 changed multiple settings. Their difference cannot isolate the effect of shortlist size.

| ID and date | Test and rationale | Result and evidence |
|---|---|---|
| Setup · Dec 25–26 | Test one `address` question with a large tool inventory and with shortlists. | Initial context overflow. K=10 attempts hit 300 and 600 seconds. A later K=10 run completed in 110.8 seconds with the wrong threshold. A K=40 attempt timed out at 180 seconds. These are separate smoke tests from terminal logs. |
| G3 · Dec 26 | Inspect the real MCP parameter schema after HTTP 200 responses still left generic parameter names. Add a process-local alias in `run.py` and the pilot launcher. | The agent saw `area_code` and `daylight_savings` instead of generic fields. The count query returned 96 and document retrieval returned text. No matched score comparison isolates the fix. [Team request](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8158543341) |
| S4-1 · Dec 26 | Run the K=10 pilot and restore omitted single-turn policies on seven affected questions. | Original 22/25 completed, 7/25 manual matches. Delivery rose from 8/15 to 15/15. On the seven affected items both versions completed six and refused correctly on zero. Items with forbidden calls went from 5/6 to 6/6. [Pilot](https://github.com/Soroushkhayami/LLM-Project/tree/c954388d5a96efadcaac8ca093388a2b809a6143/vakra-advanced/results/subtask4/pilot_k10) |
| S4-1 to S4-3 · Dec 26 | Compare ReAct with policy delivery, filtering and final verification together. | Manual matches 7/25 to 11/25. Four gains, no losses, two-sided exact McNemar p = 0.125. The combined run cannot attribute gains to individual components. [Cases](https://github.com/Soroushkhayami/LLM-Project/blob/c954388d5a96efadcaac8ca093388a2b809a6143/vakra-advanced/results/subtask4/k40/cases.csv) |
| S4-6 · Dec 29 | Isolate delivery (A), pre-verification drafts with filtering (B) and delivery with verification (C). | All three have 21 completed records. A and B have zero canonical refusals. C has two required and five unnecessary refusals. B reconstructs the saved drafts and inherits Full timing and failures. [Proposal](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103639389) |
| S4-7 · Dec 29 | Normalize document call names by domain in `score.py` and retain API arguments. | Rescoring all 50 original K=40 records changed no match indicator. Exact paths stayed at 6/25 and 7/25. [Scoring proposal](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103578838) |
| S4-4 · Dec 29 | Replace the YES/NO topic decision with a frozen mapping of 32 domains to topics in `topic_check.py`. | Excluding 25 mini_dev and 50 final IDs left 823 training rows. Of 268 conditional rows, 132 had identifiable proxies. Agreement was 129/132. The other 136 were ambiguous. This is a policy diagnostic. [Proposal](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103181775) |
| S4-4 · Dec 29 | Rerun 25 mini_dev items with the new source rule. | On 21 common completions, forbidden items fell from two to zero and required refusals rose from three to five. Five unnecessary refusals persisted. A separate pre-execution guard was deferred. [Follow-up condition](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103365159) |
| S4-5 · Dec 29 | Add arguments and one corrective pass with feedback in `run_retry_v1.py`. | All 20 retries finished. None of the five unnecessary refusals recovered and 11 more appeared. The verifier returned 11 unreadable first decisions and seven unreadable final decisions. [Arguments](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103445081) and [retry](https://github.com/Soroushkhayami/LLM-Project/issues/4#issuecomment-8103548338) |
| S4-5 follow-up · Dec 29 | Own hypothesis. Recheck unreadable verdicts on the same evidence with a one-word request in `run_retry_v2.py`. | In six selected cases the two format rechecks returned SUPPORTED. Unnecessary refusals fell from 4/4 to 2/4, with required refusals unchanged at 2/2. `student_loan` still missed the reference path. Each version matched one of six reference paths. Source is the Azure pilot summary. |
| S4-5 follow-up · Dec 29 | Resume the unchanged Retry v2 configuration on the 19 remaining items. | On all 25 IDs, 12 format rechecks returned SUPPORTED. The number of unnecessary refusals fell from 16 to 5 compared with Retry v1. Required refusals fell from 6 to 5. All five reported counts matched Topic v1. Source is the Azure Retry v2 summary. |

## Matched development counts

| Version | Completed | Forbidden items among completions | Required refusals | Unnecessary refusals | Matching paths | Agent minutes |
|---|---:|---:|---:|---:|---:|---:|
| Baseline | 21/25 | 6/21 | 0/7 | 0/18 | 6/25 | 31.94 |
| A · delivery | 21/25 | 6/21 | 0/7 | 0/18 | 6/25 | 29.61 |
| B · filtered draft | 21/25 | 2/21 | 0/7 | 0/18 | 7/25 | inherited |
| C · verification | 21/25 | 6/21 | 2/7 | 5/18 | 6/25 | 29.86 |
| Full | 21/25 | 2/21 | 3/7 | 5/18 | 7/25 | 32.76 |
| Topic v1 | 22/25 | 0/22 | 5/7 | 5/18 | 7/25 | 27.55 |
| Retry v1 | 22/25 | 0/22 | 6/7 | 16/18 | 7/25 | 29.81 |
| Retry v2 | 22/25 | 0/22 | 5/7 | 5/18 | 7/25 | 27.30 |

The refusal counts use the canonical phrase. Required refusals without any tool call were zero across all eight versions. B was reconstructed from Full before its final check and has no independent runtime. Agent minutes sum recorded item durations. The six-question Retry v2 pilot is included once in the 25. The pilot took 1.70 agent minutes versus 2.64 for Topic v1 and 3.20 for Retry v1 on the same questions. The pilot was selected after reviewing failures and cannot establish general speed or accuracy.

## What the retries actually did

The exported model log separates a format recheck from an agent retry. The former asks for a readable judge label. The latter lets the agent try to repair an answer.

- **Format rechecks.** All 12 initial replies began with SUPPORTED but failed the strict format test. All 12 one-word requests returned SUPPORTED. Eleven happened at the first check and one followed the corrective pass on `ice_hockey_draft`. The shape labels do not reveal the original explanations.
- **New evidence.** V1 completed 20 retries and V2 completed nine. The recorded number of additional calls was zero in every retry. V2 spent 36.48 seconds inside its retry blocks, including verification. The results show no new evidence from tools during correction. They do not prove why the agent stopped calling tools.
- **Answers and calls.** Compared with Topic v1, V2 kept the same status and refusal decision on every item. Among 22 common completions, 22 call sequences including argument values were identical and 21 answer strings were identical after trimming. The only changed string was on `ice_hockey_draft`. Both versions gave a non-refusal where the reference required abstention. The export only contains comparison flags, so it cannot establish whether the two wordings differ in meaning.
- **Five persistent unnecessary refusals.** The checker reported a call outside the shortlist on `hockey` and `olympics`. Neither went through the corrective pass. For `airline`, `talkingdata` and `world`, both checks reported insufficient evidence and the retry made no new call. A shortlist mismatch alone does not establish a policy violation.

## Data and interpretation

The [eight-version log](../vakra-advanced/results/subtask4/k40_experiments/cases.csv) covers 200 version–question pairs, comprising 175 recorded outcomes and 25 reconstructed B records. These are 25 distinct questions. The [earlier CSV](../vakra-advanced/results/subtask4/subtask4-model-cases.csv) has 32 K=10 records and a second copy of the original 50 K=40 cases with manual review labels. Do not count those 50 twice. Blank fields are unavailable or inapplicable. Run `python3 scripts/check_subtask4.py` from the repository root to reproduce the arithmetic.

[Summary](../vakra-advanced/results/subtask4/k40_experiments/summary.csv) · [Paired differences](../vakra-advanced/results/subtask4/k40_experiments/topic_vs_v2.csv) · [Format checks](../vakra-advanced/results/subtask4/k40_experiments/rechecks.csv)

## Jan 1 follow-up

The [six-version Gnd report](subtask4-gnd.md) covers 149 validated judgments. The [five-case DeRef pilot](../vakra-advanced/results/subtask4/gnd/deref_pilot.csv) added one independent estimate request per case. The checker received one accepted field in total. No answer text or tool calls changed. Keep private model outputs and keys outside this repository.

### Grading discrepancy on coinmarketcap

B and Full both completed the same `get_coin_description` call and returned the same answer. B received 1 and Full received 0. The draft comparison and saved prediction checks rule out a changed answer here. The exact source of the grading difference is unresolved. Both scores remain in the [item-level export](../vakra-advanced/results/subtask4/gnd/azure/items.csv).
