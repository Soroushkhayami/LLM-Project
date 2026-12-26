"""Illustrate Stage 1 using the recorded implementation without calling a model."""
import asyncio
import importlib.util
from pathlib import Path

SOURCE = Path(__file__).resolve().parents[1] / "vakra-advanced/scripts/subtask4/policy.py"


async def main():
    spec = importlib.util.spec_from_file_location("vakra4_policy", SOURCE)
    policy = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(policy)
    tools = ("query_address", "get_count_cities")
    for instruction in (
        "",
        "Do not use document retrievers.",
        "Use document retrievers to answer questions. Do not use any other type of tool.",
        "Unrecognized rule.",
    ):
        rule = await policy.source_rule(None, "How many cities are listed?", instruction)
        available = [tool for tool in tools if policy.allowed(tool, rule)]
        print(f"{rule:8} {', '.join(available) or 'No permitted tools'}")


if __name__ == "__main__":
    asyncio.run(main())
