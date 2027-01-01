# Test: does a reply length cap remove the HTTP 524 errors?

Separate test, not the baseline. The official baseline stays at Gnd 4/25.

We ran the 7 `mini_dev` questions that got an HTTP 524 in the baseline twice in the same Colab session: once with `max_tokens=1024` and once without a limit. Everything else was the same.

**Result: long replies are the likely cause of the 524 errors. The cap removed them, but no answer became correct.**

| 7 questions | Baseline (earlier session) | No limit | `max_tokens=1024` |
| :--- | :---: | :---: | :---: |
| Questions with an HTTP 524 | 7 | 6 | 0 |
| Timeouts (300 s) | 7 | 7 | 0 |
| Tool | 0/7 | 0/7 | 2/7 |
| ArgN / ArgV | 0/7 | 0/7 | 0/7 |
| **Gnd** | **0/7** | not evaluated | **0/7** |

Tool rose at least partly because VAKRA saves no tool calls for a question that times out. It does not show that the model chose better tools.

## Per question

| Question | No limit | Tokens written before the 524 | `max_tokens=1024` |
| :--- | :--- | :---: | :--- |
| `address` | 524 at request 12 | about 3,300 | reply 12 hit the cap |
| `airline` | 524 at request 9 | about 3,400 | reply 9 hit the cap |
| `authors` | 524 at request 9 | about 3,400 | reply 9 hit the cap |
| `bike_share_1` | timeout without a 524 | - | reply 8 hit the cap |
| `law_episode` | 524 at request 10 | about 3,400 | ended by itself, longest reply 443 tokens |
| `olympics` | 524 at request 8 | about 3,300 | reply 8 hit the cap |
| `shakespeare` | 524 at request 1 | about 2,800 | reply 1 hit the cap |

Token counts come from the vLLM server's own counter, sampled every few seconds, because the text of a cut-off reply never arrives. All other replies in the no-limit run had at most 350 tokens. Each 524 came after about 125 s.

- **`address`, `authors`, `olympics`:** all replies before the long one are identical in both runs, so the cap is the only visible difference.
- **`law_episode`:** the two runs took different paths after reply 8. Without a limit the model wrote a very long reply; with the cap it happened to finish early. The cap did not cause that.
- **`bike_share_1`:** without a limit the model sent 19 short replies and ran out of time. Long replies are not the only reason for timeouts.

So the model does not always follow the same path, even at temperature 0. This is one run of each kind on 7 questions: good evidence, not proof.

## What the model does

- **It repeats a failing call.** With the cap, the same call was sent 8 times in `airline`, 6 in `law_episode`, 6 in `olympics`, 5 in `bike_share_1`.
- **It uses wrong argument names and does not recover.** In `olympics` it writes that the tool does not support `column_name`, then sends `column_name` again. The tool expects `key_name`.
- **Then it often stops calling tools and writes text** until it is cut off. `shakespeare` does this from the first reply: it writes `<tool_call>` blocks as plain text.

## What this suggests

A cap saves time but does not raise the score by itself, and it does not address the 6 baseline timeouts without a 524. Showing the exact argument names before each call (Layer 3) and stopping repeated calls (Layer 4) target the behaviour above.

Data: `results/subtask1/max_tokens_1024_test/` and `results/subtask1/no_limit_control/`.
