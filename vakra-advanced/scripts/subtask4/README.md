# VAKRA · Capability 4 on mini_dev

Run the 25-question development comparison for [Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4) from the directory containing this file.

## MCP compatibility

The Azure diagnostic session reported MCP 2.4.1. Direct API and document calls worked, but the model saw generic parameters instead of the tool schemas. Both the K=10 pilot and the K=40 runner provide a process-local alias from `inputSchema` to `input_schema` when needed. [Detection, before-and-after checks and version evidence](../../../report/subtask4-improvements.md) explain the fix.

## Run

Use the prepared Ubuntu VM with Docker, the capability 4 container, the existing virtual environment, the shared mini_dev split and the team Colab notebook. The default root is ~/LLM-Project/vakra-advanced. Set VAKRA_ADVANCED to use another prepared checkout. Python 3.11 or newer is recommended. Run from a terminal in tmux.

```bash
python3 test_policy.py
python3 test_score.py
python3 run.py check
python3 run.py both
```

The check validates all 25 UUIDs and the input fingerprint against the shared mini_dev configuration. When there are pending items, the `both` command starts an existing stopped container, waits for ports 8000 and 8001 inside the container, and prompts for the current Colab endpoint and temporary key using the team's model setup script. Use the Qwen2.5 7B Instruct AWQ notebook configuration with a T4. Keep the Colab runtime connected.

The launcher invokes the same VAKRA run_benchmark_for_domain routine, checksum validation, OpenAI provider and runner defaults as the team baseline command. It adds a process-local MCP input schema alias for SDK compatibility and manages checkpoints outside the repository. It uses the existing provided container. No files in vendor are patched. Both arms use temperature zero, K=40 before any smaller catalog cap, the upstream iteration default and a 300-second agent budget. The baseline uses the original message conversion, including the single-turn omission documented in the K=10 pilot. Conditional classification in the improved arm has a separate 60-second limit. Include policy_s when comparing costs. Stage 4 runs inside the agent budget.

## Method and limitations

- Stage 1. Parse global tool restrictions. For a conditional policy, ask the same model once if its topic applies. Filter the catalog before shortlisting, ReAct binding and fallback. An unrecognized rule or ambiguous classification fails closed. Source identification follows the observed capability 4 tool naming convention. The classifier can misread scope.
- Pass single-turn instructions through the existing message-list path. The improved version bundles this delivery correction with both stages. A difference between arms cannot be attributed to just one component.
- Stage 4. Abstain if no permitted tools exist, if there is no usable evidence or if the same model does not confirm support for a candidate. The check sees at most the last four eligible results, 1,200 characters per result, and 1,800 characters of the answer. Truncation and self-evaluation can cause both false refusals and false acceptances. The model never receives reference answers for the last turn.
- The script does not use the held-out split. Its scope is the team's 25 mini_dev questions. It leaves the original vendor code and K=10 outputs in place.

## Restart and inspection

Use `python3 run.py status` in a second SSH session. Restart with `python3 run.py both` after an interrupted process or a renewed tunnel. Items with saved outcomes, including timeouts and context errors, remain counted. A transport failure leaves the interrupted attempt in a separate directory for diagnosis. Three consecutive execution failures pause the current run. Check the cause before continuing. To run arms separately, use `baseline` and `improved`. Do not change the program or dataset between arms.

Local output is under ~/vakra4-k40-paired-v1/. Run `python3 run.py report` to rebuild the report from completed checkpoints. The report uses references only after both arms have been recorded. The groups are no policy, policy with an answer and required abstention. Policy scoring uses the scope of the supplied 25 questions and their reference paths. It counts recorded attempts at forbidden tool names even if an endpoint did not execute. Timeout traces can be incomplete.

Document calls compare by domain. The diagnostics include completion, ordered tool names, API argument matches, forbidden tool attempts, canonical refusals and unnecessary refusals. They do not measure semantic answer accuracy. Check private_review.json for alternative valid tool paths, paraphrases and grounding. Review the error analysis and team evaluator outputs before closing the issue. The K=10 pilot is an earlier experiment with a different timeout and iteration limit.

## Delivery

The generated submission.zip contains an allowlist of source files and aggregate or per-case diagnostics. Inspect it before publishing. Private review, logs, model environment, keys, data and vendor source stay out of the archive. Coordinate the remaining Stage 4 responsibilities with the team.

## Frozen comparison

See the [subtask results](../../results/subtask4/README.md) for the reviewed K=40 experiment. Run `python3 verify_results.py` from this directory to check the published numbers without access to the VM. The two measured source files are checked byte for byte. Preserve LF line endings for these files.

The runner's generated ZIP contains diagnostics from a run. The curated analysis, review labels and offline verifier accompany the frozen experiment separately. Regenerating a run does not regenerate the semantic review. Keep any new results separate and reassess the responses before updating the labels.

## Follow-up experiments

Use the same prepared private environment. Keep the paired checkpoints. To check the published logs without running inference, run `python3 scripts/check_subtask4.py` at the repository root. The following commands are for reproducing experiments on Azure from this script directory. Live commands require the configured model. Run the B reconstruction only once for a new comparison.

```bash
python3 reconstruct_b.py
python3 ablate_ac.py check
python3 ablate_ac.py both
python3 topic_check.py
python3 run_topic_v1.py check
python3 run_topic_v1.py run
python3 compare_topic_v1.py
python3 run_retry_v1.py check
python3 run_retry_v1.py run
python3 run_retry_v1.py report
python3 run_retry_v2.py check
python3 run_retry_v2.py pilot
python3 run_retry_v2.py run
python3 run_retry_v2.py report
python3 export_k40_logs.py
```

The V2 pilot and the remaining questions share checkpoints. Do not add the pilot to the total of 25. B shares Full execution and has no independent timing. The one-word recheck is a judge request. The corrective pass is an agent invocation. The distinction matters because a retry need not make a new tool call. Use [the model log](../../../report/subtask4-model-log.md) for definitions.

## Jan 1 evaluation snapshot

The [six-version results](../../../report/subtask4-gnd.md) have a separate offline arithmetic check. From the repository root run `python3 scripts/check_subtask4.py`.

`finish_subtask4.py` imports the exact, hash-checked `vakra4_allturns.py` next to it. Preserve LF line endings. These are scripts for the original Linux VM with its retained predictions, matching V3 audit, V2 history, Groq-backed evaluator and the run-specific B directory. They are included to document the actual evaluation. Public summaries alone cannot reconstruct private model responses. The status command reads the original predictions and writes local follow-up summaries. Grade requires the Docker container and prompts for the judge key. It may incur provider usage.

```bash
python3 finish_subtask4.py status
# Only on the prepared VM with missing follow-up grades
sg docker -c 'python3 finish_subtask4.py grade'
```

With a fresh B reconstruction, select the matching private folder in the follow-up script and keep its results separate. Do not copy secrets, endpoint addresses, private prompts, raw evaluator outputs or keys into Git.
