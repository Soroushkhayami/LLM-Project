# S1-5. Check for tool calls written as text

> Summary of all changes, with checked references: [`IMPROVEMENTS_REPORT.md`](../../IMPROVEMENTS_REPORT.md)

- **Date, who:** built 28 Dec 2026, run 29 and 30 Dec 2026, Mohammadreza Babaei, with Claude Code
- **Status:** run on the 25 questions. **The check never acted**, because the model wrote no tool call as text in this session. All 25 answers and
  call sequences are the same as without the check. So the run shows that the check does no harm here. It does **not** show that it helps.
- **Gnd:** 10 of 25 with the check (SLOT 6, SEL 4), the same as the baseline. Judged 30 Dec, all 25 questions, no judge errors.
- **Asked for in:** [issue 1, comment of 17:20](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8158318987)
  and [comment of 18:09](https://github.com/Soroushkhayami/LLM-Project/issues/1#issuecomment-8159647437)

## Result of the real run

Both runs used the same model server on Kaggle, one after the other. The only difference in behaviour is the check. Files: `../kaggle_session_3/baseline_kaggle/` and
`../kaggle_session_3/text_tool_call_check/`.

| | Baseline, SLOT (12) | Check, SLOT | Baseline, SEL (13) | Check, SEL | Baseline, all | Check, all |
|---|---|---|---|---|---|---|
| Tool | 6 | 6 | 2 | 2 | **8** | **8** |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Gnd | 6 | 6 | 4 | 4 | **10** | **10** |
| Final answers that are a text call | 0 | 0 | 0 | 0 | 0 | 0 |
| Timeouts | 0 | 0 | 2 | 2 | 2 | 2 |
| Model replies | 44 | 44 | 52 | 52 | 96 | 96 |
| Real tool calls | 43 | 43 | 53 | 53 | 96 | 96 |
| Reply tokens | 4,240 | 4,240 | 5,250 | 5,250 | 9,490 | 9,490 |
| Prompt tokens | 145,304 | 145,304 | 387,555 | 387,555 | 532,859 | 532,859 |
| Seconds | 296.0 | 312.1 | 1,010.1 | 1,002.2 | 1,306.1 | 1,314.3 |

| What the check did | Count |
|---|---|
| Questions caught, interventions, retries | 0, 0, 0 |
| Calls written as text, broken calls, crashes on arguments | 0, 0, 0 |
| HTTP 524 | 0 |

- The timeouts are `book_publishing_company` and `shakespeare` in both runs. The tokens of a reply that a timeout cut off are not in the table.
- Gnd is the same for every question in both runs.
- With no intervention there were no extra tokens. The 8 s difference is normal variation of the server and the network.
- `mondial_geo` lost its connection for a few seconds in the check run. The invalid result was moved to `unreachable/`, and the question was
  repeated on the same server. The table has the repeated result, which is the same as in the baseline.

### Kaggle and Colab baselines

| | Colab, 28 Dec | Kaggle 1 | Kaggle 2 | Kaggle 3 |
|---|---|---|---|---|
| Tool (SLOT, SEL) | 8 (6, 2) | 8 (6, 2) | 8 (6, 2) | 8 (6, 2) |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Gnd | 11 (6, 5) | not judged | not judged | 10 (6, 4) |
| Text calls as final answer | 1 (`soccer_2016`) | 0 | 0 | 0 |
| Timeouts / questions with HTTP 524 | 2 / 1 | 1 / 0 | 2 / 0 | 2 / 0 |
| Replies / tool calls | 95 / 95 | 94 / 96 | 96 / 96 | 96 / 96 |
| Seconds | 1,273.8 | 990.8 | 1,290.2 | 1,306.1 |
| KV cache, tokens | not recorded | 40,512 | 111,616 | 111,616 |
| Tunnel | Cloudflare | Cloudflare | ngrok | ngrok |
| Questions with the same answer and calls as Kaggle 3 | 24 of 25 | 16 of 25 | 25 of 25 | - |

- **Kaggle 3 and Colab differ in one question only, `soccer_2016`, and it is the one this check was built for.** The first reply is the same. In the
  second reply Colab wrote a broken `select_unique_values` call as text; Kaggle made a real `compute_data_count` call. Its answer (17 overs) is still
  a count and not the list of IDs that was asked for.
- Kaggle 1 differs in 9 questions from Kaggle 3. Its KV cache was smaller. We do not know if that is the cause.
- Gnd differs in `olympics` only (1 on Colab, 0 on Kaggle 3). The answer, 404, is the same; the judge is not stable on this question.
- In the judging of Kaggle 3, the judge lost its connection once (`authors`). Only this question was repeated, in `eval_judge_retry/`; it stays 0.
- Cloudflare stops a reply after about 2 minutes (HTTP 524). No 524 was seen with ngrok, so `shakespeare` ran into the 300 s limit in one long reply.

### Interrupted runs

| Session | Baseline | Check | What happened |
|---|---|---|---|
| Kaggle 1 (`../baseline_kaggle/`, this folder) | 25 of 25 | 5 of 25 | The server was lost, and the run stopped itself |
| Kaggle 2 (`../kaggle_session_2/`) | 25 of 25 | 5 of 25 | The server was lost. Two results with HTTP 404 were moved to `unreachable/` by hand, because the script knows only connection errors and HTTP 5xx |
| **Kaggle 3** (`../kaggle_session_3/`) | **25 of 25** | **25 of 25** | Complete. Only this session is used for the comparison |

The 5 finished questions of the check in sessions 1 and 2 are also the same as in the baseline of their session. They are not scored.

## Problem

The model sometimes writes a tool call that never becomes a real call. There are two forms:

1. **Text call.** The call is plain text, so no tool runs, and the agent takes the text as the final answer. If one call in a
   reply is not valid JSON, vLLM's `hermes` parser turns every call in that reply into text.
2. **Crash.** The arguments are a list and not an object. The parser accepts this, but the agent stops with a
   `ValidationError`.

Example, `soccer_2016` in the new baseline: the final answer is a `select_unique_values` call with a Python list
comprehension in its arguments.

### How often: questions, replies and calls are different numbers

| Run | Questions with a text call | Replies | Calls in these replies | Broken calls | Questions that crashed |
|---|---|---|---|---|---|
| First run, 10 questions, `mcp` 2.4.0 | 5 | 5 | 6 | 3 | 0 |
| Old baseline, 25 questions, `mcp` 2.4.0 | 2 | 2 | 5 | 3 | 1 (`books`) |
| **New baseline, 25 questions, `mcp` 1.30.0** | **1** | **1** | **1** | **1** | **0** |

- One reply can hold several calls. In `world` (old baseline) one reply has 4 calls: 2 are valid and 2 are broken, and all 4
  were lost. That is why 2 questions give 5 calls.
- "Broken" means that the call itself is wrong. The other calls are valid, but were in a code block or next to a broken call.
- Questions and replies are equal here only because a text call always ended the question. With the check, one question can
  have up to three such replies, so `check_report.json` counts all three levels separately.

The first two rows are the 7 text answers already in the team log. After the `mcp` fix the error is rarer (2 text calls and
1 crash before, 1 text call and no crash after, on the same 25 questions), but it is not zero.

## Change

| File | Content |
|---|---|
| `scripts/mcp1/text_tool_call_check.py` | the check, and the `prepare`, `verify` and `report` commands |
| `scripts/mcp1/run_text_tool_call_check.sh` | runs the 25 questions with the check |
| `offline_tests/tests.py`, `offline_tests/results.json` | tests without a model |
| `config.json` | versions, settings and file hashes for the interrupted run of session 1. The complete run has its own in `../kaggle_session_3/text_tool_call_check/` |

A reply is caught if it has a `<tool_call>` tag, or JSON with the name of a real tool and `"arguments"`, or real calls whose
arguments are not an object. Then:

1. Nothing in that reply is executed, not even its valid calls.
2. The model gets the exact error and is asked for one valid call.
3. This happens at most twice per question, inside the same 300 s limit.
4. If the last reply is still a text call, or there is an error or no time left, the first answer is kept.

VAKRA's files and its metrics are not changed. The check does not use reference answers. It does not import or need the
full-result check (S1-4), and the two are not active together.

## Reasons

| Choice | Reason |
|---|---|
| Never run or repair the text | A repaired call is partly our work and not the model's, so the score could rise for the wrong reason. This is why variant C was not built. |
| Exact error, not "invalid call" | A generic message lowered success in *Retry, Repeat or Quit*. |
| At most two tries | Requested in the issue. It also limits the extra time. |
| Ask for exactly one call | One broken call makes the parser drop the whole reply. |
| Handle the crash inside the reply converter | The error is raised before there is a final answer, so a check of the final answer would miss it. |
| Keep the first answer on failure | The check must not make a question worse than it was without the check. |

## References

None of them tests VAKRA or our quantized model, so they support the design but do not predict the result.

| Source | What it says | Difference from our case |
|---|---|---|
| [Retry, Repeat or Quit](https://arxiv.org/abs/2612.08648) | A generic error message lowered success by 9.6 points. Table VIII: Qwen2.5-7B wrote 0.0% of its turns as text calls. | Other tasks; 15 models of 0.36B to 8B; Q4_K_M and not AWQ |
| [Feedback That Backfires](https://arxiv.org/abs/2608.23651) | Keeping a failed call word for word in the history makes repeating it more likely. | Models up to 1.7B |
| [The Parser Is Part of the Agent](https://neurips.cc/virtual/2026/171301) | Silent repair raised Qwen2.5-1.5B from 7/40 to 26/40, with no effect for Qwen3-1.7B. | Smaller models |
| vLLM source, `hermes` tool parser | An exception in one call returns the whole reply as text. | Same parser as ours |

The quoted numbers were checked in the full text of the first two. Of the third, only the abstract is public.

**Known risk:** we keep the failed reply in the history, which the second paper warns about. The report therefore counts how
often the model repeats the same text.

## Tests without a model

| Test | Result |
|---|---|
| 8 saved replies with text calls: caught, with the right reason | 8 of 8 |
| Saved crash (`books`, rebuilt from its error message): no crash, nothing executed | passed; without the check the same input gives a `ValidationError` |
| 33 normal answers from the three runs: not caught | 0 false alarms |
| 10 scenarios with a scripted model, real LangChain and LangGraph code, and a recording tool | 10 of 10 |

The scenarios cover: a normal question; corrected after one and after two errors; never corrected; valid JSON as text; a
text call after a real call; a list as arguments; one good and one bad call together; a server error; no time left. Every text
call in them carries a marker, and the marker never reached the tool.

### Replay of all 25 questions

A fake model sent the saved replies of the new baseline again, through the real run script, VAKRA's runner and tool server, and
the Tool, ArgN and ArgV scorer. It ran twice: once the fake model never corrects its call, once it does so on the second try.

| | Never corrected | Corrected on the second try |
|---|---|---|
| Questions caught | 1 (`soccer_2016`) | 1 (`soccer_2016`) |
| Replies with a text call | 3 | 2 |
| Calls written as text | 3 | 2 |
| Outcome | first answer kept | text call gone, one more real call |
| Other questions with the same answer and calls as the baseline | 22 of 24 | 22 of 24 |
| Tool / ArgN / ArgV | 8 / 0 / 0 (same as the baseline) | 8 / 0 / 0 |

The 2 questions that differ are `book_publishing_company` and `shakespeare`. They timed out in the baseline, so there is no saved
final reply to replay, and the fake model sent a placeholder. The check did not act on them.

These scores test the code. They are **not** a result of the real model. Gnd was not computed.

## What worked and what did not

- **Worked:** the tests above.
- **Rejected before coding:** running the text (the first proposal) and automatic repair (variant C), for the reason above.
- **Not enough:** a check of the final answer alone. It misses the crash, so the reply converter is wrapped too.
- **Worked:** the real run finished, with no false alarm on 25 real questions.
- **Did not work:** the first two Kaggle sessions were lost during the check run. New Cloudflare tunnels also got no public address, so ngrok was used.
- **Not shown yet:** whether the real model corrects its call after the error. The error did not occur in the run, and the scripted model only does
  what the test says.

## Limits

- At most 1 of the 25 questions has this error now, and 0 in the three Kaggle baselines. That is too few to show an effect.
- `soccer_2016` needs `get_Over_Ids`, which is not shown to the model (the hidden `get_...` tools). The check can fix the form
  of the call but cannot give the model a missing tool.
- "Recovered" in the report means that the text call is gone. It does not mean that the answer is correct.
- The first 10-question run and the old baseline saved only final answers, so their counts are lower limits.
- The rules were written after seeing the 8 saved replies, so 8 of 8 is not an independent test.

## Open question

The plan says to stop if the error is "almost gone" in the new baseline. It was 1 of 25 questions on Colab and 0 of 25 in three Kaggle runs. We
suggest to stop here and to keep the check as a tested option. It can only show an effect on questions where the error occurs.
