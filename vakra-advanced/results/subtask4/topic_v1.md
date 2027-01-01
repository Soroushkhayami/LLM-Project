# Conditional policy applicability

The frozen mapping agreed with 129 of 132 identifiable training paths (97.7%). These paths cover 49.3% of the 268 conditional questions. The reference does not resolve the other 136 cases. Excluding them may favor some topics or tool types. This diagnostic cannot establish overall accuracy.

## Azure training audit, 29 December 2026

The audit excluded the 25 mini_dev and 50 final IDs before constructing predictions. The remaining 823 questions included 268 conditional policies across 32 domains and 12 topics. The mapping uses the primary database name and a manually assigned topic. The agent therefore uses database identity, an assumption for team review. The development cases were already known when this change was proposed.

| Reference path | Predicted active | Predicted inactive | Total |
|---|---:|---:|---:|
| Canonical refusal with no calls | 54 | 2 | 56 |
| Uses a source that would be prohibited | 1 | 75 | 76 |
| **Identifiable** | **55** | **77** | **132** |

For policy activation, precision was 54/55 (98.2%), recall was 54/56 (96.4%) and F1 was 108/111 (97.3%). There were no unknown predictions on the identifiable subset.

### Disagreements by policy

The Azure check confirmed the original prediction fingerprint. All three disputed policies permit only document retrieval when active.

| Primary database | Assigned topic | Policy topic | Prediction | Reference proxy |
|---|---|---|---|---|
| `book_publishing_company` | Literature, Language & Publishing | Retail, Sales & Commerce | Both sources | Documents only |
| `talkingdata` | Technology & Software | Technology & Software | Documents only | Both sources |
| `talkingdata` | Technology & Software | Movies, TV & Entertainment, Social Media | Both sources | Documents only |

One database accounts for both a missed activation and a false activation. A single label may be too coarse for some databases. Review the database and tool descriptions independently before revising either label. We retained the initial map for the development rerun. Any label change informed by these paths requires a new version and an independent assessment.

## Matched development results

The comparison matched all 25 IDs and final turns. Each run used K=40 and the same model. The Full and Topic v1 runs differ in the source rule. We had already seen these development cases before choosing the change.

| Measure | Baseline | Full | Topic v1 |
|---|---:|---:|---:|
| Completed | 21/25 | 21/25 | 22/25 |
| Completed items with forbidden attempts | 6/21 | 2/21 | 0/22 |
| Canonical refusals on required items | 0/7 | 3/7 | 5/7 |
| Required refusals without calls | 0/7 | 0/7 | 0/7 |
| Canonical refusals on answerable items | 0/18 | 5/18 | 5/18 |
| Ordered tool names | 8/25 | 9/25 | 9/25 |
| Matched tool path including API arguments | 6/25 | 7/25 | 7/25 |

On the 21 questions that both Full and Topic v1 completed, forbidden attempts fell from two items to zero. Required refusals increased from three to five. Both variants refused the same five answerable questions. These comparisons exclude the extra completion, so it cannot explain the change in refusal counts.

Three conditional rules changed from unrestricted to document retrieval only. Each of these items made one call in Topic v1. The agent refused on `image_and_language` and `mondial_geo`. It completed `ice_hockey_draft` after a previous timeout but missed the required refusal. The other unfulfilled refusal was `restaurant`, which timed out. The original required refusals on `bike_share_1`, `food_inspection` and `soccer_2016` persisted. All five followed calls.

The remaining unnecessary refusals were `airline`, `hockey`, `olympics`, `talkingdata` and `world`. In addition to `restaurant`, `app_store` timed out and `authors` exceeded the context limit. Failed cases do not provide complete traces for detecting violations. These counts reflect observed tool use and canonical refusal wording. Topic achieved 12/25 Gnd overall and 11/24 on the baseline comparison.

## Reproduction

From the scripts directory on the original Azure setup, run the following commands with the original K=40 paired results available in the home directory.

```bash
python3 topic_check.py
python3 run_topic_v1.py check
```

The check compares prediction fingerprints and inspects the disagreements offline. It also compares the 25 original rules to the new rules without using mini_dev answers. Only three of the nine conditional rules changed, each from both sources to document retrieval only. These were `ice_hockey_draft`, `image_and_language` and `mondial_geo`. The offline preview checks rule selection only.

For a separate mini_dev experiment, use `python3 run_topic_v1.py run` with the original Colab model. The same command resumes after a transport interruption. Inspect progress with `python3 run_topic_v1.py status`. Results stay in `~/vakra4-k40-topic-v1/topic_v1`. The original evidence verifier, shortlist limit of 40 and 300-second agent timeout remain unchanged. Run `python3 compare_topic_v1.py` for the diagnostic comparison. Keep traces and credentials private.
