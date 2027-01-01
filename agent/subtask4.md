# Subtask 4 · Choosing permitted sources

[Issue 4](https://github.com/Soroushkhayami/LLM-Project/issues/4) · [Policy implementation](../vakra-advanced/scripts/subtask4/policy.py) · [Tests](../vakra-advanced/scripts/subtask4/test_policy.py) · [Findings](../report/subtask4.md)

A document search and a database query may both be relevant to the same question. The agent has to decide which source it may use before it ranks individual tools.

## How a request moves through the agent

1. **Read the policy.** The variant passes single-turn instructions through the conversation path. For conditional rules, Qwen decides once whether the condition applies.
2. **Filter tools in code.** Stage 1 removes disallowed tools from the candidate list before the agent selects up to 40 tools. An unknown rule leaves no tools available.
3. **Run ReAct.** The existing VAKRA agent chooses tools and drafts an answer.
4. **Check the evidence.** Stage 4 checks the draft against the last four eligible results, limited to 1,200 characters each. Missing evidence, an unsupported answer or an unclear verdict leads to a refusal.

## Try a policy offline

Run the following command at the repository root with Python 3.11 or newer.

```bash
python agent/subtask4_demo.py
```

The example uses the measured filter with two illustrative tool names. It makes no model or network requests. Full asks Qwen to classify conditional policies. [Topic v1](../vakra-advanced/scripts/subtask4/topic_check.py) and the two retry variants instead use a fixed database map.

| Rule | Permitted tools in this example |
|---|---|
| No policy | `query_address`, `get_count_cities` |
| No document retrieval | `get_count_cities` |
| Documents only | `query_address` |
| Unsupported instruction | None |

A classification mistake can leave the wrong tools available. In the experiment, three of four conditional questions requiring refusal were classified as allowing both sources. Two led to observed violations and one timed out.
