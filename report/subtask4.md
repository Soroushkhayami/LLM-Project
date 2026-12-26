# Subtask 4 · When should an agent decline to answer?

**VAKRA · Multi-source reasoning**  |  Politecnico di Torino  |  [Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4)

[Method](../agent/subtask4.md) · [25 paired questions](../data/mini_dev/subtask4.csv) · [Results](../results/subtask4.md) · [Failure analysis](../vakra-advanced/results/subtask4/k40/README.md)

## Main finding

The policy-aware agent matched the reference on **11 of 25 questions**, compared with **7 of 25** for ReAct. Three additional matches came from declining to answer after a permitted search. The remaining gain was a correct book count. The variant also declined five answerable requests.

| Question group | Questions | ReAct matches | Variant matches |
|---|---:|---:|---:|
| Unrestricted | 10 | 5 | 5 |
| Restricted and answerable | 8 | 2 | 3 |
| Refusal required | 7 | 0 | 3 |
| **Total** | **25** | **7 (28%)** | **11 (44%)** |

The table shows manual final-answer judgments on the shared development set. Each question contributes four percentage points. Official VAKRA scoring is pending.

## What changed in the agent?

Both runs used Qwen2.5-7B-Instruct-AWQ, temperature zero, a shortlist of up to 40 tools and a 300-second agent budget. The variant delivered missing single-turn instructions, filtered tools by policy before shortlisting and checked the draft against permitted evidence. The experiment measures those changes together.

## What explains the difference?

- **Permitted search followed by refusal.** On bike sharing, the baseline attempted a prohibited API twelve times. The variant searched one permitted document source and declined. All three new correct refusals used a permitted search, so both versions scored 0/7 under the stricter zero-call rule.
- **A matching answer can hide a wrong call.** On the address question both agents returned zero but supplied a threshold of 10 instead of 20. Requiring both the answer and the tool path to match gives 6/25 for ReAct and 7/25 for the variant.
- **Incomplete runs affect interpretation.** Both agents finished 21 questions, with 19 finished by both. Two gains occurred where the baseline hit an execution limit. In the 19 jointly completed cases, the manual match counts were 7 and 9.

## Next experiment

Test instruction delivery alone, then add filtering and verification separately. Record the verifier's decision on each answerable item to distinguish missing evidence from mistaken rejection. Keep the final split held out until the team agrees on the evaluation.
