#!/usr/bin/env python3
"""Verify MCP -> LangChain -> OpenAI tool schema preservation (unit + live Docker MCP).

Usage:
  ~/vakra/.venv/bin/python scripts/verify_mcp_schemas.py          # unit + live MCP (genes, disney, hockey)
  ~/vakra/.venv/bin/python scripts/verify_mcp_schemas.py --unit   # unit tests only (no Docker needed)
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
from contextlib import AsyncExitStack
from pathlib import Path
from types import SimpleNamespace

REPO_ROOT = Path(__file__).resolve().parents[1]
VAKRA_DIR = Path(os.environ.get("VAKRA_DIR", str(Path.home() / "vakra"))).expanduser().resolve()

sys.path.insert(0, str(REPO_ROOT))
sys.path.insert(0, str(VAKRA_DIR))

from langchain_core.utils.function_calling import convert_to_openai_tool  # noqa: E402
from langchain_openai import ChatOpenAI  # noqa: E402

from agent.compact_observation import CompactionStats  # noqa: E402
from agent.hybrid_shortlister import _extract_tool_fields  # noqa: E402
from agent.mcp_schema_fix import SchemaSafeMCPToolWrapper  # noqa: E402
from agent.subtask2_agent import _wrap_tool_with_compaction  # noqa: E402
from agents.mcp_tool_wrapper import MCPToolWrapper  # noqa: E402

BOGUS_KEYS = {"args", "config", "kwargs"}


def _assert_no_bogus_keys(oai_tool: dict, label: str) -> None:
    params = oai_tool["function"].get("parameters", {})
    props = params.get("properties", {})
    leaked = BOGUS_KEYS.intersection(props.keys())
    assert not leaked, f"[{label}] Leaked LangChain fallback keys {leaked}: {oai_tool}"
    assert "RunnableConfig" not in json.dumps(oai_tool), f"[{label}] Leaked RunnableConfig docstring!"


def run_unit_tests() -> None:
    llm = ChatOpenAI(model="Qwen/Qwen2.5-7B-Instruct-AWQ", api_key="test", temperature=0.0)

    for cls_name, wrapper_cls in (
        ("upstream MCPToolWrapper", MCPToolWrapper),
        ("repo SchemaSafeMCPToolWrapper", SchemaSafeMCPToolWrapper),
    ):
        w = wrapper_cls(session=None)

        # 1. snake_case `input_schema` (newer mcp SDK) with required params
        t_snake = SimpleNamespace(
            name="get_average_weight_by_height",
            description="Average weight of players taller than min_height.",
            input_schema={
                "type": "object",
                "properties": {"min_height": {"type": "integer", "description": "Minimum height"}},
                "required": ["min_height"],
            },
        )
        lc_snake = w._create_langchain_tool(t_snake)
        oai_snake = llm.bind_tools([lc_snake]).kwargs["tools"][0]
        _assert_no_bogus_keys(oai_snake, f"{cls_name}:snake_case")
        assert oai_snake["function"]["parameters"]["properties"]["min_height"]["type"] == "integer"
        assert oai_snake["function"]["parameters"]["required"] == ["min_height"]

        # 2. camelCase `inputSchema` (older mcp SDK)
        t_camel = SimpleNamespace(
            name="compare_segments",
            description="Compare two segments.",
            inputSchema={
                "type": "object",
                "properties": {
                    "segment1": {"type": "string", "description": "First segment"},
                    "segment2": {"type": "string", "description": "Second segment"},
                    "year": {"type": "integer", "description": "Year"},
                },
                "required": ["segment1", "segment2", "year"],
            },
        )
        lc_camel = w._create_langchain_tool(t_camel)
        oai_camel = convert_to_openai_tool(lc_camel)
        _assert_no_bogus_keys(oai_camel, f"{cls_name}:camelCase")
        assert set(oai_camel["function"]["parameters"]["properties"].keys()) == {"segment1", "segment2", "year"}
        assert set(oai_camel["function"]["parameters"]["required"]) == {"segment1", "segment2", "year"}

        # 3. 0-arg tool (`properties: {}`) must NOT leak RunnableConfig/args/config/kwargs
        t_zero = SimpleNamespace(
            name="get_top_goalie_minutes_deceased",
            description="Top deceased goalie.",
            input_schema={"type": "object", "properties": {}, "required": []},
        )
        lc_zero = w._create_langchain_tool(t_zero)
        oai_zero = llm.bind_tools([lc_zero]).kwargs["tools"][0]
        _assert_no_bogus_keys(oai_zero, f"{cls_name}:zero_arg")
        assert oai_zero["function"]["parameters"]["properties"] == {}
        assert oai_zero["function"]["parameters"].get("required", []) == []

        # 4. Optional parameter without explicit JSON default must NOT be marked required
        t_opt = SimpleNamespace(
            name="search_movies",
            description="Search movies.",
            input_schema={
                "type": "object",
                "properties": {
                    "title": {"type": "string", "description": "Movie title"},
                    "year": {"type": "integer", "description": "Optional release year"},
                },
                "required": ["title"],
            },
        )
        lc_opt = w._create_langchain_tool(t_opt)
        oai_opt = llm.bind_tools([lc_opt]).kwargs["tools"][0]
        _assert_no_bogus_keys(oai_opt, f"{cls_name}:optional")
        assert set(oai_opt["function"]["parameters"]["properties"].keys()) == {"title", "year"}
        assert oai_opt["function"]["parameters"]["required"] == ["title"]

        # 5. Compaction wrapper preserves exact schema
        compacted = _wrap_tool_with_compaction(
            lc_snake, query="height > 72", max_chars=2400, max_items=12, stats=CompactionStats()
        )
        oai_comp = llm.bind_tools([compacted]).kwargs["tools"][0]
        assert oai_comp == oai_snake, f"[{cls_name}] Compaction wrapper altered schema!"

        # 6. HybridRRFToolShortlister sees real parameter names & descriptions
        fields = _extract_tool_fields(lc_snake)
        assert "min_height" in fields["params_text"], f"[{cls_name}] Shortlister missed min_height: {fields}"
        assert "Minimum height" in fields["params_text"], f"[{cls_name}] Shortlister missed desc: {fields}"

    print("[PASS] All 12 unit assertions passed for both MCPToolWrapper and SchemaSafeMCPToolWrapper.")


async def run_live_mcp_tests(domains: list[str]) -> None:
    from benchmark.mcp_client import create_client_and_connect, load_mcp_config

    mcp_cfg = load_mcp_config(str(VAKRA_DIR / "benchmark" / "mcp_connection_config.yaml"))[2]
    llm = ChatOpenAI(model="Qwen/Qwen2.5-7B-Instruct-AWQ", api_key="test", temperature=0.0)

    sample_tools_to_print = {
        "get_average_weight_by_height",
        "get_players_by_position_no_shoot_catch",
        "get_top_goalie_minutes_deceased",
        "compare_segments",
        "get_percentage_chromosome_expression_corr",
    }

    total_checked = 0
    total_with_params = 0
    total_zero_arg = 0

    for domain in domains:
        async with AsyncExitStack() as stack:
            session = await stack.enter_async_context(create_client_and_connect(mcp_cfg, domain))
            raw_resp = await session.list_tools()
            raw_by_name = {t.name: t for t in raw_resp.tools}

            wrapper = SchemaSafeMCPToolWrapper(session)
            tools = await wrapper.get_tools()
            bound_tools = llm.bind_tools(tools).kwargs["tools"]
            assert len(bound_tools) == len(raw_resp.tools)

            for oai_tool in bound_tools:
                name = oai_tool["function"]["name"]
                raw = raw_by_name[name]
                raw_schema = getattr(raw, "inputSchema", None) or getattr(raw, "input_schema", None) or {}
                expected_props = set((raw_schema.get("properties") or {}).keys())
                expected_req = set(raw_schema.get("required") or [])

                _assert_no_bogus_keys(oai_tool, f"live:{domain}:{name}")
                actual_params = oai_tool["function"].get("parameters", {})
                actual_props = set((actual_params.get("properties") or {}).keys())
                actual_req = set(actual_params.get("required") or [])

                assert actual_props == expected_props, (
                    f"[{domain}:{name}] properties mismatch: expected={expected_props}, actual={actual_props}"
                )
                assert actual_req == expected_req, (
                    f"[{domain}:{name}] required mismatch: expected={expected_req}, actual={actual_req}"
                )

                total_checked += 1
                if expected_props:
                    total_with_params += 1
                else:
                    total_zero_arg += 1

                if name in sample_tools_to_print:
                    print(f"\n--- Sample OpenAI tool payload sent to vLLM ({domain}: {name}) ---")
                    print(json.dumps(oai_tool, indent=2))

            print(f"[PASS] Live MCP '{domain}': verified all {len(tools)} tools match OpenAPI/MCP schemas.")

    print(
        f"\n[PASS] Live MCP summary: {total_checked} tools verified "
        f"({total_with_params} parameterized, {total_zero_arg} zero-arg, 0 schema leaks)."
    )


def main() -> None:
    ap = argparse.ArgumentParser(description="Verify MCP tool schema preservation.")
    ap.add_argument("--unit", action="store_true", help="Run unit tests only (skip live Docker MCP).")
    ap.add_argument("--domain", action="append", default=None, help="Domains for live MCP verification.")
    args = ap.parse_args()

    run_unit_tests()
    if not args.unit:
        domains = args.domain or ["genes", "disney", "hockey"]
        asyncio.run(run_live_mcp_tests(domains))


if __name__ == "__main__":
    main()
