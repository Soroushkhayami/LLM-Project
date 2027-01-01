# max_tokens: no limit, 256, 512, 1024 and 2048

> Summary of all changes, with checked references: [`IMPROVEMENTS_REPORT.md`](../../IMPROVEMENTS_REPORT.md)

Status: all five runs complete, 25 of 25 questions each (mini_dev, 30 December 2026). Official Gnd of all five was judged on 31 December 2026 and 1 January 2027.

Only `max_tokens` differs by design. Model, temperature 0, 40 tools, the 300 s limit per question and all packages are the same, and no other mechanism is on. A, C and D ran on Kaggle. B and E ran on Google Colab, because Kaggle had no free GPU left.

| | A: no limit | B: 256 | C: 512 | D: 1024 | E: 2048 |
|---|---|---|---|---|---|
| Tool (SLOT / SEL) | 8 (6 / 2) | 7 (5 / 2) | 7 (5 / 2) | 8 (6 / 2) | 8 (6 / 2) |
| ArgN / ArgV | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 | 0 / 0 |
| Gnd (SLOT / SEL) | 10 (6 / 4) | 10 (6 / 4) | 10 (6 / 4) | 10 (6 / 4) | 10 (6 / 4) |
| Timeouts | 2 | 0 | 0 | 0 | 1 |
| HTTP 524 | 0 | 0 | 0 | 0 | 0 |
| Cut-off replies | 0 | 4 | 3 | 2 | 1 |
| of these, complete replies in A | - | 2 | 1 | 0 | 0 |
| Total time | 1,285 s | 883 s | 971 s | 1,106 s* | 1,075 s |

\* About 980 s without one connection error.

Folders: A `baseline_kaggle`, C `max_tokens_512`, D `max_tokens_1024_uninterrupted` (all here); B `../colab_session_2/max_tokens_256`, E `../colab_session_2/max_tokens_2048`.

## What changed

The other 21 questions gave the same output in all five runs.

| Question | A | B | C | D | E |
|---|---|---|---|---|---|
| `airline` (SLOT) | 5 tool calls in a reply of 561 tokens | cut off, Tool point lost | cut off, Tool point lost | same as A | same as A |
| `bike_share_1` (SEL) | reply of 298 tokens | cut off, tool call lost | same as A | same as A | same as A |
| `book_publishing_company` (SEL) | timeout | cut off, 231 s | cut off, 248 s | cut off, 267 s | timeout |
| `shakespeare` (SEL) | timeout | cut off, 26 s | cut off, 36 s | cut off, 52 s | cut off, 95 s |

- In `shakespeare` and `book_publishing_company` the model repeats itself. A limit ends the loop, but the recorded answer is an unfinished text, so neither question is solved.
- A cut can turn tool calls into text. The `shakespeare` reply of D holds 22 calls, but the last one is incomplete, so the parser returns all of them as text. This happens at every limit, and at 256 also in `bike_share_1`.
- The longest complete reply without a limit has 561 tokens. 256 and 512 are too low, because they cut off complete replies.
- 2048 is too high to stop the loop in `book_publishing_company` before the 300 s limit.

## Conclusion

1024 is the best of the tested values: it removes both timeouts and cuts off no complete reply. It is a safeguard against long loops. It has not improved Tool, ArgN, ArgV or Gnd.

## Official Gnd

**10 of 25 (SLOT 6, SEL 4) in every run.** Each run was judged separately on all 25 questions with the unchanged VAKRA evaluator and judge (gpt-oss-120b, `--k 1`). There were no judge errors, and nothing was judged twice.

- Every question has the same verdict in all five runs, including the four questions whose output differs.
- So the limit changes Tool (256 and 512 each lose one point) but not Gnd.

Files: `eval/` in each run folder.

### Earlier unofficial number for 1024

Before the official judging, a combined number for D was also 10 (SLOT 6, SEL 4). Only `shakespeare` and `book_publishing_company` were judged for it (both 0); the other 23 verdicts came from `../kaggle_session_3/baseline_kaggle`. It is kept in `max_tokens_1024_uninterrupted/eval_partial_unofficial/` and is not used in the table.

## Notes on the runs

- Kaggle and Colab can be compared here: the KV cache size is the same (111,616 tokens), and every question without a cut-off reply or a timeout has the same output as A. A itself was not repeated on Colab.
- `max_tokens_1024` is the first run of D. The Kaggle cell ended at 13:02 as planned, after 19 questions, and the model was restarted. Two failed results are in its `unreachable/` folder. The last 6 questions ran on the new server process. There `shakespeare` got a different first reply for the same prompt and never reached the limit, so its better result is not an effect of `max_tokens`. D was then repeated from the start without a restart. Both runs score Tool 8.
- In the repeat of D, one connection error in `authors` was retried by the client and added about 127 s. The output is the same as in A.
- Full reply texts, token counts and finish reasons are in `replies.jsonl` of each folder. The text of a reply lost to the 300 s limit cannot be logged.
