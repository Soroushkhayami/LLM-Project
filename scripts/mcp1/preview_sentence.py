"""Variant B of the full-result check: only a sentence below the preview, such as "Showing 3 of 55 rows."

VAKRA shows the first 3 rows of every table. When a tool returns a table with more rows, this adds one sentence to the
text the model reads. Nothing else changes: no extra tool, no second round, same tools, prompt and settings. The system
message is left as it is, because it already calls its values a "preview of first few rows" and gives the total.

VAKRA's files are not changed: the sentence is added in memory. The saved predictions hold only the calls and their
arguments, so the unchanged official evaluator can replay them.

Usage (from the VAKRA folder, in its environment; normally through run_list_questions.sh):
  python preview_sentence.py run <log folder> [benchmark_runner.py options]
"""
import logging
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
from full_result_check import as_table

SENTENCE = "\nShowing {shown} of {rows} rows."


def add_sentence(text):
    """The tool result, with the sentence if the table has more rows than it shows. Errors and single values stay as they are."""
    table = as_table(text)
    if not table:
        return text
    shown = max((len(k.get("first_3_values") or []) for k in table.get("key_details") or []), default=0)
    return text + SENTENCE.format(shown=shown, rows=table["num_records"]) if 0 < shown < table["num_records"] else text


def with_sentence(tool, write):
    """A copy of the tool with the same name, description and arguments; only its result text can differ."""
    call = tool.coroutine

    async def called(**arguments):
        before = await call(**arguments)
        after = add_sentence(before)
        if after != before:
            write("sentences.jsonl", tool=tool.name, added=after[len(before):].strip())
        return after

    return tool.model_copy(update={"coroutine": called})


def run(logs, options):
    sys.argv = ["runner.py", "none", logs, *options]
    import runner  # logs replies and HTTP statuses exactly as in the baseline

    def write(name, **fields):
        runner.write(name, query=runner.current["query"], **fields)

    bench = runner.benchmark_runner
    agent = bench.LangGraphReActAgent
    build = agent._build_agent
    agent._build_agent = lambda self, tools: build(self, [with_sentence(t, write) for t in tools])
    bench.create_llm = runner.create_llm
    client = logging.getLogger("openai._base_client")
    client.setLevel(logging.DEBUG)
    client.addHandler(runner.HttpLog())
    sys.argv = ["benchmark_runner.py", *options]
    bench.main()


if __name__ == "__main__":
    if sys.argv[1] != "run":
        raise SystemExit(__doc__)
    run(sys.argv[2], sys.argv[3:])
