# Subtask 4 · Model setup

[Team notebook at the setup revision](https://github.com/Soroushkhayami/LLM-Project/blob/db846c4e432cf246fb61d3ba9a908dc9b35323c2/vakra-advanced/colab/vakra_vllm.ipynb) · [Runner instructions](../vakra-advanced/scripts/subtask4/README.md) · [Recorded settings](../vakra-advanced/results/subtask4/k40/config.json)

The published comparison used a Colab T4 serving `Qwen/Qwen2.5-7B-Instruct-AWQ` through vLLM. The VM ran Docker, MCP, retrieval and the benchmark. Review the saved results offline with `python scripts/check_subtask4.py`. A live rerun is optional.

## Reproducing the live setup

1. Prepare a separate [team checkout](https://github.com/Soroushkhayami/LLM-Project/tree/db846c4e432cf246fb61d3ba9a908dc9b35323c2) on Ubuntu. Set up VAKRA and generate the shared split as described in [Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4). The runner expects an existing capability 4 container.
2. Use the linked notebook in a private Colab session. Confirm the served model matches the recorded configuration. The notebook can choose a different model on larger GPUs.
3. In the terminal on the prepared VM, point the branch runner to the prepared environment. Replace the first path if necessary. Run these commands from the root of the Subtask 4 branch.

```bash
export VAKRA_ADVANCED="$HOME/LLM-Project/vakra-advanced"
python3 vakra-advanced/scripts/subtask4/run.py check
```

The runner uses a fixed checkpoint directory at `~/vakra4-k40-paired-v1`. Existing completed items are skipped. Use a fresh environment for an independent replication. Start the next command only for a live run.

```bash
python3 vakra-advanced/scripts/subtask4/run.py both
```

Enter the current endpoint and temporary key only when prompted. Keep notebook outputs, keys, raw logs and private predictions outside the repository. If the Colab runtime resets, restore the model and tunnel before resuming.
