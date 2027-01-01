# VAKRA · Subtask 4 — Multi-source reasoning

[**Soroush**](https://github.com/Soroushkhayami) · Large Language Models · Politecnico di Torino · 2026–2027

[Issue #4](https://github.com/Soroushkhayami/LLM-Project/issues/4) · [Agent design](agent/subtask4.md) · [Experiment notes](report/subtask4-improvements.md) · [Short report](report/subtask4.md) · [Results](results/subtask4.md) · [Run instructions](vakra-advanced/scripts/subtask4/README.md)

**When should an agent stop searching and decline to answer?** In VAKRA, a question may require both a document search and an API call. A policy can forbid one of those sources. The agent has to work out which tools it may use and whether the evidence they return is enough to answer.

**Jan 1 · Grounded-answer evaluation.** Topic scored **11/24** and the baseline **8/24** on the same graded questions (+12.5 percentage points). The observed change was three gains and zero losses. On jointly completed questions the scores were 8/19 and 6/19. Topic recorded zero prohibited attempts on 22 completed traces and five unnecessary refusals.

[Six-version report](report/subtask4-gnd.md) · [Per-item scores](vakra-advanced/results/subtask4/gnd/azure/items.csv) · [Group scores](vakra-advanced/results/subtask4/gnd/azure/groups.csv) · [Paired scores](vakra-advanced/results/subtask4/gnd/paired_gnd.csv) · [Model log](report/subtask4-model-log.md)

## Original manual review of Baseline and Full

On 25 paired development questions, the policy-aware agent matched **11 reference answers (44%)**, up from **7 (28%)** for the ReAct baseline. Three of the four gains came from correctly declining to answer after a permitted search. The trade-off was five refusals on answerable questions.

> These figures come from a manual review of the shared `mini_dev` set. The separate VAKRA Gnd comparison covers 149 of 150 judgments. The held-out `final` set was excluded from development.

## Where the four gains came from

```mermaid
flowchart LR
    Q["25 paired questions"] --> B["7 matched by both"]
    Q --> G["4 matched only by the variant"]
    Q --> M["14 missed by both"]
    G --> R["3 correct refusals"]
    G --> A["1 correct book count"]
    classDef gain fill:#dcfce7,stroke:#15803d,color:#14532d
    class G,R,A gain
```

| Question group | Questions | ReAct matches | Policy-aware matches |
|---|---:|---:|---:|
| No policy | 10 | 5 | 5 |
| Policy allows an answer | 8 | 2 | 3 |
| Must abstain | 7 | 0 | 3 |
| **Total** | **25** | **7 (28%)** | **11 (44%)** |

The variant retained all seven baseline matches. On the 18 answerable questions, matches rose from 7 to 8. Each agent completed 21 runs, but only 19 questions finished in both runs. On those 19, the agents matched 7 and 9 answers respectively. The full comparison counts execution failures as misses.

[Review all 25 pairs](vakra-advanced/results/subtask4/k40/answer_review.csv) · [Inspect all 50 runs](vakra-advanced/results/subtask4/k40/cases.csv)

## How the agent works

The baseline uses VAKRA's ReAct agent. The variant keeps the same model and changes how the agent receives instructions, selects tools and checks its answer.

1. **Deliver the policy.** An [earlier pilot](vakra-advanced/results/subtask4/pilot_k10/README.md) found that seven single-turn questions lost their instructions. Passing those inputs through the conversation path raised policy delivery from 8/15 to 15/15 in an offline check.
2. **Filter tools before selection · Stage 1.** Code handles global restrictions. For a conditional rule, the model decides once whether the condition applies. The filter removes prohibited sources before ReAct ranks or receives tools. An unrecognized rule leaves no tools available.
3. **Collect evidence.** ReAct selects from up to 40 tools, calls APIs or searches documents, and drafts a response.
4. **Verify or abstain · Stage 4.** The model checks the draft against up to four permitted tool results. If the evidence is missing or the model cannot confirm support, the agent returns `I can not answer.`

[Policy implementation](vakra-advanced/scripts/subtask4/policy.py) · [Experiment runner](vakra-advanced/scripts/subtask4/run.py) · [Policy tests](vakra-advanced/scripts/subtask4/test_policy.py)

## What the answer score misses

| Diagnostic | ReAct | Policy-aware |
|---|---:|---:|
| Runs completed | 21/25 | 21/25 |
| Tool names in the reference order | 8/25 | 9/25 |
| Ordered tools and API arguments matched | 6/25 | 7/25 |
| Questions with an observed forbidden tool attempt | 6 | 2 |
| Required refusals with zero tool calls | 0/7 | 0/7 |
| Explicit refusals on answerable questions | 0/18 | 5/18 |

- **A permitted search can precede a correct refusal.** On `bike_share_1`, the baseline attempted a prohibited API 12 times. The variant searched one permitted document source and declined. All three new correct refusals followed a permitted search, so the zero-call metric stayed at zero.
- **A correct number can hide a wrong argument.** On `address`, both agents reported zero while passing a threshold of 10 instead of 20. The answers matched the reference, but the calls did not establish the requested result.
- **A timeout leaves uncertainty.** Some traces are incomplete. Among the four must-abstain questions completed by both agents, observed violations fell from 4/4 to 2/4. The variant misclassified the scope of three of four conditional refusal cases.

[Failure analysis](vakra-advanced/results/subtask4/k40/README.md) · [Tool metrics](vakra-advanced/results/subtask4/k40/scores.csv) · [Review totals](vakra-advanced/results/subtask4/k40/review_summary.csv)

## Run the offline checks

Use Python 3.11 or newer from the repository root. Both commands use the standard library and run without a GPU, Docker or credentials.

```bash
python agent/subtask4_demo.py
python scripts/check_subtask4.py
```

The demo shows which tools survive four policy rules. The checker verifies the [question index](data/mini_dev/subtask4.csv), source fingerprints, the original paired analysis and 200 version–question records, runs 28 offline tests, then prints the paired comparison. It uses the published review labels. Independent answer judging requires access to the private predictions and references.

<details>
<summary><strong>Reproduce the live experiment on Ubuntu</strong></summary>

The experiment used an Azure VM for VAKRA and Docker, with vLLM serving `Qwen/Qwen2.5-7B-Instruct-AWQ` on a Colab T4. Both agents used temperature 0, up to 40 tools, the default iteration limit and a 300-second agent budget. The variant allowed up to 60 additional seconds for policy classification.

Prepare a separate [team environment](https://github.com/Soroushkhayami/LLM-Project/tree/db846c4e432cf246fb61d3ba9a908dc9b35323c2) using the [setup instructions](https://github.com/Soroushkhayami/LLM-Project/issues/4) and [Colab guide](colab/subtask4.md). The runner needs the existing capability 4 container, vendor environment and generated split. Set the path below to that prepared checkout. Run these commands from the root of this branch.

```bash
export VAKRA_ADVANCED="$HOME/LLM-Project/vakra-advanced"
python3 vakra-advanced/scripts/subtask4/run.py check
python3 vakra-advanced/scripts/subtask4/run.py both
```

The runner saves progress in `~/vakra4-k40-paired-v1/` and skips recorded questions when resumed. For an independent replication, use a fresh environment where that directory does not yet exist. Keep credentials, raw logs and private predictions outside the repository.

[Recorded configuration](vakra-advanced/results/subtask4/k40/config.json) · [Restart and reporting instructions](vakra-advanced/scripts/subtask4/README.md)

</details>

## Follow-up experiments

The [eight-version comparison](vakra-advanced/results/subtask4/k40_experiments/summary.csv) separates policy delivery, filtering and verification. On 21 paired completions, changing the Full topic classifier to a fixed database map reduced items with recorded prohibited attempts from two to zero. Five unnecessary refusals persisted.

Retry v1 refused every completed item. A narrower format check in Retry v2 restored the Topic v1 decisions. Across nine V2 retries the agent made no additional tool calls. The [model log](report/subtask4-model-log.md) explains the limitations. The follow-up covered 149 Gnd judgments and a five-item argument estimation pilot.

---

[IBM VAKRA benchmark](https://github.com/IBM/vakra) · [Dataset](https://huggingface.co/datasets/ibm-research/VAKRA) · [Team project overview](https://github.com/Soroushkhayami/LLM-Project/blob/main/README.md)
