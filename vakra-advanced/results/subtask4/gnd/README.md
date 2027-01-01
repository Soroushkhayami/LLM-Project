# K=40 grounded-answer evaluation

[Evaluation report](../../../../report/subtask4-gnd.md) · [Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4)

The Jan 1 status output supplied the paired scores, change counts, pilot flags and draft comparisons. The existing diagnostic log supplied completion, refusal and violation counts. All six versions use the same 25 development IDs. Grading status and agent execution status are separate.

- [Six versions](six_versions.csv) includes available Gnd scores. Use [matched comparisons](paired_gnd.csv) for changes. Each row there uses its own intersection of IDs. A gain increases the score relative to the left column. The last column uses percentage points.
- [Drafts](changed_drafts.csv) contains only the eight completed items where Full changed B's draft. [DeRef](deref_pilot.csv) records comparisons with Retry v2, with 1 for a change and 0 for no change.
- [Groups](group_scores.csv), [score changes](changes.csv) and [exception records](exceptions.csv) describe the earlier Baseline and Full comparison only. The reported failure adjustment is a sensitivity check. The ungraded baseline item is excluded.
- Tool-path diagnostics and agent times are in [the eight-version log](../k40_experiments/summary.csv). Only completed traces support a complete forbidden-use check. The optional policy judge was off.

## Source tables from Azure

The five exports below were checked against the Jan 1 summary and earlier tool traces. They contain scores, domain labels and diagnostic flags. Raw model responses and judge transcripts remain private.

- [items.csv](azure/items.csv) contains one row per version and domain. A blank Gnd field is ungraded. A blank forbidden flag means the run did not complete.
- [groups.csv](azure/groups.csv) reports all three groups and an overall row for each of the six versions.
- [pairs.csv](azure/pairs.csv) contains seven comparisons on two subsets each. The presentation table above adds the percentage-point difference.
- [changed_drafts.csv](azure/changed_drafts.csv) identifies the eight completed B–Full pairs whose answer text differed.
- [pilot.csv](azure/pilot.csv) records the five DeRef checks against Retry v2.

Run `python3 scripts/check_subtask4.py` from the repository root to recompute the comparisons from these records. This needs no credentials. It does not rerun inference or grading.
