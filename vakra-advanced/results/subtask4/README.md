# VAKRA · Subtask 4 | Multi-source reasoning

[Issue #4](https://github.com/Soroushkhayami/LLM-Project/issues/4) · [K=40 analysis](k40/README.md) · [Implementation and reproduction](../../scripts/subtask4/README.md) · [Earlier K=10 pilot](pilot_k10/README.md)

**On 25 paired development questions, the policy-aware agent matched four more final answers.** Three gains were refusals after a permitted document search. The remaining gain was a correct book count. The agent still attempted prohibited tools on two questions and declined five answerable requests.

| Question group | N | Completed, baseline → variant | Final answer matches, baseline → variant | Exact tool paths, baseline → variant |
|---|---:|---:|---:|---:|
| No policy | 10 | 9 → 9 | 5 → 5 | 5 → 5 |
| Policy, answerable | 8 | 6 → 7 | 2 → 3 | 1 → 2 |
| Must abstain | 7 | 6 → 5 | 0 → 3 | 0 → 0 |
| **All** | **25** | **21 → 21** | **7 → 11** | **6 → 7** |

The answer column is a qualitative review against supplied final-turn references. Official VAKRA evaluation is pending. The zero-call refusal diagnostic remains 0/7 in both runs because each of the three new refusals followed a permitted call. The variant combines single-turn instruction delivery, source filtering and evidence checking. This experiment measures the combination.

## Files to inspect

| File | Contents |
|---|---|
| [Paired review](k40/answer_review.csv) | One row per question, two review labels, number of calls and reasoning for each judgment |
| [Review summary](k40/review_summary.csv) | Counts and percentages, including agreement on both answer and exact tool path |
| [Runtime and tool scores](k40/scores.csv) | Diagnostics by arm and group from the runner |
| [Execution records](k40/cases.csv) | All 50 outcomes with timing, decision labels and policy indicators |
| [Configuration](k40/config.json) | Model, run settings, question IDs and fingerprints |
| [Pilot comparison](pilot_k10/policy_pairs.csv) | Earlier seven-question check of policy delivery alone at K=10 |

From the `vakra-advanced` directory, verify the published aggregates and run the policy tests offline.

```bash
python3 scripts/subtask4/verify_results.py
python3 scripts/subtask4/test_policy.py
```

The verifier checks consistency with the published case labels. Independent semantic review requires authorized access to the private predictions and reference data. Raw conversations, tool payloads, credentials and execution logs are excluded.
