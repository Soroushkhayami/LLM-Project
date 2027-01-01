"""Compare the tool arguments the model is shown with the ones the VAKRA server defines. No model is called.

Uses the runner's own path: container -> MCP client -> MCPToolWrapper -> OpenAI tool format.
Exit code 1 if any tool of any question is shown with other argument names than the server defines.

Usage (from the VAKRA folder, in its environment): python check_tools.py <questions.json> <report.json>
"""
import asyncio
import importlib.metadata
import json
import logging
import os
import sys
from pathlib import Path

sys.path.insert(0, os.getcwd())  # run from the VAKRA folder
import benchmark_runner as runner
from langchain_core.utils.function_calling import convert_to_openai_tool

logging.disable(logging.INFO)


async def check(cfg, domain, uuid):
    async with runner.create_client_and_connect(cfg, domain) as session:
        raw = (await session.list_tools()).tools
        wrapped = await runner.MCPToolWrapper(session).get_tools()
        await next(t for t in wrapped if t.name == "get_data").ainvoke({"tool_universe_id": uuid})
        rows = []
        for tool, shown in zip(raw, wrapped):
            # mcp 1.x calls it inputSchema, mcp 2.x input_schema
            server = getattr(tool, "inputSchema", None) or getattr(tool, "input_schema", None) or {}
            model = convert_to_openai_tool(shown)["function"]["parameters"]
            rows.append({"tool": tool.name, "server": sorted(server.get("properties", {})),
                         "model": sorted(model.get("properties", {})),
                         "server_required": sorted(server.get("required", [])),
                         "model_required": sorted(model.get("required", []))})
        return rows


async def main(questions, out):
    cfg = runner.load_mcp_config(runner.DEFAULT_MCP_CONFIG)[1]
    report = {"mcp": importlib.metadata.version("mcp"), "domains": {}}
    total = bad = 0
    for q in json.loads(Path(questions).read_text(encoding="utf-8")):
        rows = await check(cfg, q["domain"], q["uuid"])
        wrong = [r["tool"] for r in rows if r["server"] != r["model"]]
        total, bad = total + len(rows), bad + len(wrong)
        report["domains"][q["domain"]] = {"tools": len(rows), "wrong_names": len(wrong), "details": rows}
        print(f"{q['domain']:32} tools {len(rows):3}  wrong argument names {len(wrong):3}", flush=True)
    report.update(tools=total, wrong_names=bad)
    Path(out).write_text(json.dumps(report, indent=1) + "\n", encoding="utf-8")
    print(f"mcp {report['mcp']}: {bad} of {total} tools are shown with wrong argument names")
    return bad


if __name__ == "__main__":
    sys.exit(1 if asyncio.run(main(*sys.argv[1:])) else 0)
