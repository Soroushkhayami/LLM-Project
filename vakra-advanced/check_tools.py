"""Run from ~/projects/vakra-advanced. Use --vakra for the IBM agent test."""
import argparse
import asyncio
import os
from pathlib import Path
import sqlite3
import sys
import httpx
from dotenv import dotenv_values
from vakra_tools import MODEL, MESSAGES, TOOL, execute_test_tool, check_final

ROOT = Path(__file__).resolve().parent
BASE = "http://127.0.0.1:8001/v1"


def check_queue():
    db = ROOT / "data/jobs.db"
    with sqlite3.connect(db.as_uri() + "?mode=ro", uri=True) as conn:
        waiting = conn.execute("SELECT COUNT(*) FROM jobs WHERE status IN ('pending','processing')").fetchone()[0]
    if waiting:
        raise SystemExit(f"Pause. {waiting} pending/processing jobs in the shared queue. Finish those first.")
    print("Queue ready. Keep other workers and job producers paused during the test.")


def direct(key):
    with httpx.Client(base_url=BASE + "/", timeout=100, trust_env=False,
                      headers={"Authorization": "Bearer " + key}) as client:
        def turn(messages):
            r = client.post("chat/completions", json={"model": MODEL, "tools": [TOOL],
                            "messages": messages, "temperature": 0, "stream": False})
            if r.status_code != 200:
                raise RuntimeError(f"HTTP {r.status_code}: {r.text[:250]}")
            return r.json()["choices"][0]
        first = turn(MESSAGES)
        if first["finish_reason"] != "tool_calls":
            raise ValueError("No tool request. Received " + repr(first["message"].get("content"))[:250])
        call = first["message"]
        result = execute_test_tool(call)
        final = turn(MESSAGES + [call, result])
        check_final(final["message"], final["finish_reason"])


async def with_ibm_agent(key):
    # This mode assumes VAKRA's Python dependencies are already installed.
    sys.path.insert(0, str(ROOT / "vendor/vakra"))
    os.environ["LITELLM_BASE_URL"] = BASE
    os.environ["LITELLM_API_KEY"] = key
    from agents.agent_interface import create_agent, Message
    from langchain_core.tools import StructuredTool
    executions = []

    def multiply_numbers(a: int, b: int) -> int:
        """Multiply two integers."""
        if (a, b) != (17, 23) or executions:
            raise ValueError("Expected one multiply_numbers(17, 23) invocation.")
        executions.append((a, b))
        return a * b

    agent = create_agent(provider="litellm", model=MODEL, api_base=BASE,
                         api_key=key, temperature=0,
                         tools=[StructuredTool.from_function(multiply_numbers)])
    answer = await asyncio.wait_for(
        agent.run([Message(**m) for m in MESSAGES]), timeout=200)
    trace = getattr(answer, "trajectory", [])
    types = [entry.get("type") for entry in trace]
    print("Agent trajectory:", types)
    print("Recorded tool executions:", executions)
    print("Agent answer:", answer.content)
    if executions != [(17, 23)] or "ToolMessage" not in types or types[-1:] != ["AIMessage"]:
        raise RuntimeError("The complete built-in agent cycle was not observed.")
    if answer.content.strip().rstrip(".") != "391":
        raise RuntimeError("Check final answer formatting or model behavior.")
    print("PASS — VAKRA built-in agent ran the tool and returned 391.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--vakra", action="store_true")
    parser.add_argument("--preflight", action="store_true")
    options = parser.parse_args()
    check_queue()
    if not options.preflight:
        key = dotenv_values(ROOT / ".env")["CLIENT_API_KEY"]
        if not key:
            raise SystemExit("Missing CLIENT_API_KEY")
        if options.vakra:
            asyncio.run(with_ibm_agent(key))
        else:
            direct(key)
