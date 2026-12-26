# VAKRA · Capability 4 on mini_dev

Run the 25-question development comparison for [Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4) from the directory containing this file.

## Run

Use the prepared Ubuntu VM with Docker, the capability 4 container, the existing virtual environment, the shared mini_dev split and the team Colab notebook. The default root is ~/LLM-Project/vakra-advanced. Set VAKRA_ADVANCED to use another prepared checkout. Python 3.11 or newer is recommended. Run from a terminal in tmux.

```bash
python3 test_policy.py
python3 run.py check
python3 run.py both
```

The check validates the 25 UUIDs against the team's mini_dev manifest. The program starts an existing stopped container, waits for ports 8000 and 8001 inside the container, and prompts for the current Colab endpoint and temporary key using the team's model setup script. Use the Qwen2.5 7B Instruct AWQ notebook configuration with a T4. Keep the Colab runtime connected.

The launcher invokes the same VAKRA run_benchmark_for_domain routine, checksum validation, OpenAI provider and runner defaults as the team baseline command. It adds a process-local MCP input schema alias for SDK compatibility and manages checkpoints outside the repository. It uses the existing provided container. No files in vendor are patched. Both arms use temperature zero, K=40 before any smaller catalog cap, the upstream iteration default and a 300-second agent budget. The baseline uses the original message conversion, including the single-turn omission documented in the K=10 pilot. Conditional classification in the improved arm has a separate 60-second limit. Include policy_s when comparing costs. Stage 4 runs inside the agent budget.

## Method and limitations

- Stage 1. Parse global tool restrictions. For a conditional policy, ask the same model once if its topic applies. Filter the catalog before shortlisting, ReAct binding and fallback. An unrecognized rule or ambiguous classification fails closed. Source identification follows the observed capability 4 tool naming convention. The classifier can misread scope.
- Pass single-turn instructions through the existing message-list path. The improved version bundles this delivery correction with both stages. A difference between arms cannot be attributed to just one component.
- Stage 4. Abstain if no permitted tools exist, if there is no usable evidence or if the same model does not confirm support for a candidate. The check sees at most the last four eligible results, 1,200 characters per result, and 1,800 characters of the answer. Truncation and self-evaluation can cause both false refusals and false acceptances. The model never receives reference answers for the last turn.
- The script does not use the held-out split. Its scope is the team's 25 mini_dev questions. It leaves the original vendor code and K=10 outputs in place.

## Restart and inspection

Use `python3 run.py status` in a second SSH session. Restart with `python3 run.py both` after an interrupted process or a renewed tunnel. Items with saved outcomes, including timeouts and context errors, remain counted. A transport failure leaves the interrupted attempt in a separate directory for diagnosis. Three consecutive execution failures pause the current run. Check the cause before continuing. To run arms separately, use `baseline` and `improved`. Do not change the program or dataset between arms.

Local output is under ~/vakra4-k40-paired-v1/. Run `python3 run.py report` to rebuild the report from completed checkpoints. The report uses references only after both arms have been recorded. The groups are no policy, policy with an answer and required abstention. Policy scoring uses the scope of the supplied 25 questions and their reference paths. It counts recorded attempts at forbidden tool names even if an endpoint did not execute. Timeout traces can be incomplete.

The diagnostics include completion, ordered tool names, argument matches, forbidden tool attempts, canonical refusals and unnecessary refusals. They do not measure semantic answer accuracy. Check private_review.json for alternative valid tool paths, paraphrases and grounding. Review the error analysis and team evaluator outputs before closing the issue. The K=10 pilot is an earlier experiment with a different timeout and iteration limit.

## Delivery

The generated submission.zip contains an allowlist of source files and aggregate or per-case diagnostics. Inspect it before publishing. Private review, logs, model environment, keys, data and vendor source stay out of the archive. Coordinate the remaining Stage 4 responsibilities with the team.

## Frozen comparison

See the [subtask results](../../results/subtask4/README.md) for the reviewed K=40 experiment. Run `python3 verify_results.py` from this directory to check the published numbers without access to the VM. The two measured source files are checked byte for byte. Preserve LF line endings for these files.

The runner's generated ZIP contains diagnostics from a run. The curated analysis, review labels and offline verifier accompany the frozen experiment separately. Regenerating a run does not regenerate the semantic review. Keep any new results separate and reassess the responses before updating the labels.
