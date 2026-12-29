"""Schema-preserving wrapper for upstream VAKRA `MCPToolWrapper`.

Works around three bugs in upstream `IBM/vakra/agents/mcp_tool_wrapper.py`:
1. Newer `mcp` SDK versions expose `mcp_tool.input_schema` (snake_case) while
   upstream only checked `mcp_tool.inputSchema` (camelCase), silently dropping
   `args_schema` to `None` for every tool.
2. Zero-argument tools returned `None` instead of an empty Pydantic `BaseModel`,
   causing LangChain to inspect `StructuredTool._run(*args, config: RunnableConfig, **kwargs)`
   and leak ~350 garbage tokens of `RunnableConfig` schema per tool to the LLM.
3. Optional fields without an explicit JSON `default` used `Ellipsis (...)`,
   making Pydantic mark them as `required`.

Keeping this subclass inside our repo ensures teammates get the fix
automatically when running `scripts/run_subtask2_experiment.py`, even against
an unpatched local `~/vakra` checkout.
"""

from __future__ import annotations

from typing import Optional

from langchain_core.tools import StructuredTool
from pydantic import BaseModel, Field, create_model

from agents.mcp_tool_wrapper import MCPToolWrapper


class SchemaSafeMCPToolWrapper(MCPToolWrapper):
    """Drop-in `MCPToolWrapper` subclass that preserves MCP tool schemas."""

    def _create_langchain_tool(self, mcp_tool) -> StructuredTool:
        input_schema = (
            getattr(mcp_tool, "inputSchema", None)
            or getattr(mcp_tool, "input_schema", None)
        )
        args_schema = self._convert_json_schema_to_pydantic(
            mcp_tool.name,
            input_schema or {},
        )

        tool_name = mcp_tool.name
        if self.use_openai_restrictions:
            tool_name = self._sanitize_tool_name_for_openai(tool_name)

        async_func = self._create_tool_function_async(mcp_tool)
        sync_func = self._create_tool_function_sync(async_func)

        return StructuredTool(
            name=tool_name,
            description=mcp_tool.description or f"Tool: {mcp_tool.name}",
            func=sync_func,
            coroutine=async_func,
            args_schema=args_schema,
        )

    def _convert_json_schema_to_pydantic(
        self,
        tool_name: str,
        input_schema: dict,
    ) -> type[BaseModel]:
        if not isinstance(input_schema, dict) or "properties" not in input_schema:
            return create_model(f"{tool_name}Input")

        properties = input_schema.get("properties", {})
        required = input_schema.get("required", [])
        fields = {}

        for prop_name, prop_info in properties.items():
            python_type = self._map_json_type_to_python(prop_info)
            description = prop_info.get("description", "")
            has_default = "default" in prop_info
            default = prop_info.get("default", ...)

            enum_values = prop_info.get("enum")
            if enum_values:
                enum_str = ", ".join(map(str, enum_values))
                description = f"{description} Allowed values: {enum_str}".strip()

            if prop_name in required and not has_default:
                fields[prop_name] = (python_type, Field(..., description=description))
            else:
                opt_default = default if has_default else None
                fields[prop_name] = (
                    Optional[python_type],
                    Field(default=opt_default, description=description),
                )

        return create_model(f"{tool_name}Input", **fields)
