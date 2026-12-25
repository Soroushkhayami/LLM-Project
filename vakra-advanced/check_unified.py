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
BASE = os.environ.get("VAKRA_BASE_URL", "http://127.0.0.1:8000/v1").rstrip("/")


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


def check_basic(key):
    origin = BASE.removesuffix("/v1")
    with httpx.Client(base_url=origin, timeout=100, trust_env=False,
                      headers={"Authorization": "Bearer " + key}) as client:
        response = client.post("/v1/chat/completions", json={
            "model": MODEL, "messages": [
                {"role":"system","content":"Answer briefly."},
                {"role":"user","content":"What is machine learning?"}
            ]})
        response.raise_for_status()
        answer = response.json()["choices"][0]["message"]
        if not answer.get("content") or answer.get("tool_calls"):
            raise RuntimeError("Expected text-only chat response.")
        print("Chat completion:", answer["content"])
        response = client.post("/jobs", json={"prompt":"What is a GPU? Answer in one sentence."})
        response.raise_for_status()
        job_id = response.json()["id"]
        import time
        deadline = time.monotonic() + 90
        while time.monotonic() < deadline:
            response = client.get("/jobs/" + job_id)
            response.raise_for_status()
            job = response.json()
            if job["status"] == "completed":
                if not job.get("result"):
                    raise RuntimeError("Empty legacy result.")
                print("Legacy job result:", job["result"])
                print("PASS — text chat and ordinary asynchronous jobs.")
                return
            if job["status"] == "failed":
                raise RuntimeError("Legacy job failed.")
            time.sleep(.5)
        raise TimeoutError("Legacy job timed out; inspect queue before retrying.")


def preflight(key):
    origin = BASE.removesuffix("/v1")
    with httpx.Client(base_url=origin, timeout=10, trust_env=False) as client:
        r = client.get("/health")
        r.raise_for_status()
        # This check must never claim a real job.
        assert client.post("/worker/jobs/00000000-0000-0000-0000-000000000000/heartbeat",
                           json={"claim_token":"preflight"}).status_code == 401
        assert client.get("/v1/models").status_code == 401
        assert client.post("/worker/jobs/00000000-0000-0000-0000-000000000000/heartbeat",
                           headers={"Authorization": "Bearer " + key},
                           json={"claim_token":"preflight"}).status_code == 401
        r = client.get("/v1/models", headers={"Authorization": "Bearer " + key})
        r.raise_for_status()
        assert MODEL in [m["id"] for m in r.json()["data"]]
        print("PASS — gateway health, client auth, worker auth separation, and model list.")


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    modes = parser.add_mutually_exclusive_group()
    modes.add_argument("--vakra", action="store_true")
    modes.add_argument("--preflight", action="store_true")
    modes.add_argument("--basic", action="store_true")
    options = parser.parse_args()
    check_queue()
    config = dotenv_values(ROOT / ".env")
    key = config.get("CLIENT_API_KEY")
    if key and key == config.get("WORKER_API_KEY"):
        raise SystemExit("Client and worker keys must differ.")
    if not key:
        raise SystemExit("Missing CLIENT_API_KEY")
    if options.preflight:
        preflight(key)
    elif options.basic:
        check_basic(key)
    elif options.vakra:
        asyncio.run(with_ibm_agent(key))
    else:
        direct(key)
