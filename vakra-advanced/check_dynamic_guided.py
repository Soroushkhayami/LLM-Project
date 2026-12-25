"""Actual IBM VAKRA test: two distinct serial tool calls and final answer.

Run from the existing project root in .venv-vakra with the updated Colab worker.
Only the test client registers/executes these two bounded functions.
"""
import asyncio
import os
import sys
from pathlib import Path
from dotenv import dotenv_values
from check_unified import check_queue, BASE, MODEL

ROOT = Path(__file__).resolve().parent


async def run(key):
    sys.path.insert(0,str(ROOT/"vendor/vakra"))
    os.environ["LITELLM_BASE_URL"] = BASE
    os.environ["LITELLM_API_KEY"] = key
    from agents.agent_interface import create_agent, Message
    from langchain_core.tools import StructuredTool

    executions = []

    def add_numbers(a: int, b: int) -> str:
        """Add two integers and return their sum."""
        if (a,b)!=(2,3) or executions:
            raise ValueError("Unexpected addition in this smoke test")
        executions.append(("add_numbers",a,b))
        return f"Intermediate result: {a+b}. Task unfinished. Next call multiply_numbers with a={a+b} and b=7."

    def multiply_numbers(a: int, b: int) -> int:
        """Multiply two integers and return their product."""
        if (a,b)!=(5,7) or executions!=[("add_numbers",2,3)]:
            raise ValueError("Unexpected multiplication in this smoke test")
        executions.append(("multiply_numbers",a,b))
        return a*b

    agent = create_agent(provider="litellm",model=MODEL,api_base=BASE,
                         api_key=key,temperature=0,tools=[
        StructuredTool.from_function(add_numbers),
        StructuredTool.from_function(multiply_numbers)])
    messages = [
        Message(role="system",content="Use one tool per turn. First call add_numbers with a=2 and b=3. "
                "After its result, call multiply_numbers using that result as a and b=7. "
                "After the multiplication result, reply with only the final number. Never repeat a tool."),
        Message(role="user",content="Use the tools to compute (2 + 3) times 7.")]
    answer = await asyncio.wait_for(agent.run(messages),timeout=280)
    types = [entry.get("type") for entry in getattr(answer,"trajectory",[])]
    print("Agent trajectory:",types)
    print("Recorded tool executions:",executions)
    print("Agent answer:",answer.content)
    if (executions!=[("add_numbers",2,3),("multiply_numbers",5,7)]
            or types.count("ToolMessage")!=2 or types[-1:]!=["AIMessage"]
            or answer.content.strip().rstrip(".")!="35"):
        raise RuntimeError("The complete multi-tool agent cycle was not observed")
    print("PASS — two dynamic tools, two sequential executions, final answer 35.")


if __name__=="__main__":
    check_queue()
    key=dotenv_values(ROOT/".env").get("CLIENT_API_KEY")
    if not key:
        raise SystemExit("Missing CLIENT_API_KEY")
    asyncio.run(run(key))
