# Subtask 4 · Results by question

**Jan 1 update** · [Six-version Gnd evaluation](../report/subtask4-gnd.md) · Topic 11/24 vs Baseline 8/24 on shared questions. The original manual comparison below covers Full and Baseline.

[Short report](../report/subtask4.md) · [Full analysis](../vakra-advanced/results/subtask4/k40/README.md) · [Earlier K=10 pilot](../vakra-advanced/results/subtask4/pilot_k10/README.md)

## Paired final-answer review at K=40

Each row compares the same questions in both runs. A gain means that only the variant matched the reference. Failed executions count as misses.

| Group | Matched both | Gained | Lost | Missed both | Both runs completed |
|---|---:|---:|---:|---:|---:|
| No policy | 5 | 0 | 0 | 5 | 9/10 |
| Policy, answerable | 2 | 1 | 0 | 5 | 6/8 |
| Must abstain | 0 | 3 | 0 | 4 | 4/7 |
| **All** | **7** | **4** | **0** | **14** | **19/25** |

The four gains occurred on `bike_share_1`, `books`, `food_inspection` and `soccer_2016`. Recorded forbidden attempts affected six questions in the baseline and two in the variant. Some timeout traces are incomplete. Among the four required-refusal questions completed by both agents, violations fell from four to two.

## Inspect the evidence

| Question | File |
|---|---|
| What changed for each answer? | [25 paired judgments](../vakra-advanced/results/subtask4/k40/answer_review.csv) |
| Which runs failed or timed out? | [50 execution records](../vakra-advanced/results/subtask4/k40/cases.csv) |
| Which tools and arguments matched? | [Group scores](../vakra-advanced/results/subtask4/k40/scores.csv) |
| How were the answers reviewed? | [Review criteria](../vakra-advanced/results/subtask4/k40/README.md) |
| Which model and settings were used? | [Configuration](../vakra-advanced/results/subtask4/k40/config.json) |

Run `python scripts/check_subtask4.py` from the repository root with Python 3.11 or newer to recompute the paired table and run the offline tests. The checks use published manual labels. See the [Gnd report](../report/subtask4-gnd.md) for judge scores.

## Additional experiments

[Eight-version comparison](../vakra-advanced/results/subtask4/k40_experiments/summary.csv) · [Model limitations](../report/subtask4-model-log.md) · [All 200 records](../vakra-advanced/results/subtask4/k40_experiments/cases.csv)
