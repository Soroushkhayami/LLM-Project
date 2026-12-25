"""Subtask 2 Agent — LangGraph ReAct with Layer 2 (Hybrid RRF Shortlister)
and Layer 3 (compact_observation) + per-query token usage tracking.
"""

from __future__ import annotations

import logging
from typing import Any, List, Union

from langchain_core.language_models.chat_models import BaseChatModel
from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langchain_core.runnables import RunnableConfig
from langchain_core.tools import StructuredTool
from langgraph.prebuilt import create_react_agent

from .compact_observation import CompactionStats, compact_observation
from .hybrid_shortlister import HybridRRFToolShortlister

logger = logging.getLogger(__name__)


def _extract_token_usage(messages: list) -> dict:
    """Sum prompt/completion/total tokens across all AIMessage responses."""
    prompt_tokens = 0
    completion_tokens = 0
    total_tokens = 0
    llm_calls = 0

    for msg in messages:
        if msg.__class__.__name__ != "AIMessage":
            continue
        llm_calls += 1
        usage = getattr(msg, "usage_metadata", None) or {}
        if isinstance(usage, dict) and usage:
            prompt_tokens += int(usage.get("input_tokens") or usage.get("prompt_tokens") or 0)
            completion_tokens += int(usage.get("output_tokens") or usage.get("completion_tokens") or 0)
            total_tokens += int(usage.get("total_tokens") or 0)
            continue

        resp_meta = getattr(msg, "response_metadata", None) or {}
        tok_usage = resp_meta.get("token_usage") or resp_meta.get("usage") or {}
        if isinstance(tok_usage, dict) and tok_usage:
            prompt_tokens += int(tok_usage.get("prompt_tokens") or tok_usage.get("input_tokens") or 0)
            completion_tokens += int(tok_usage.get("completion_tokens") or tok_usage.get("output_tokens") or 0)
            total_tokens += int(tok_usage.get("total_tokens") or 0)

    if total_tokens == 0 and (prompt_tokens or completion_tokens):
        total_tokens = prompt_tokens + completion_tokens

    return {
        "llm_calls": llm_calls,
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
    }


def _wrap_tool_with_compaction(
    tool: StructuredTool,
    query: str,
    max_chars: int,
    max_items: int,
    stats: CompactionStats,
) -> StructuredTool:
    """Return a thin StructuredTool wrapper that compacts long tool outputs."""

    async def _acompact_call(**kwargs: Any) -> str:
        raw = await tool.ainvoke(kwargs)
        return compact_observation(
            str(raw),
            query=query,
            max_chars=max_chars,
            max_items=max_items,
            stats=stats,
        )

    def _sync_compact_call(**kwargs: Any) -> str:
        raw = tool.invoke(kwargs)
        return compact_observation(
            str(raw),
            query=query,
            max_chars=max_chars,
            max_items=max_items,
            stats=stats,
        )

    return StructuredTool(
        name=tool.name,
        description=tool.description,
        args_schema=tool.args_schema,
        func=_sync_compact_call,
        coroutine=_acompact_call,
    )


class Subtask2Agent:
    """ReAct agent for VAKRA Capability 2 (Dashboard APIs) with Layers 2 & 3."""

    def __init__(
        self,
        llm: BaseChatModel,
        tools: List[StructuredTool],
        top_k_tools: int = 20,
        use_hybrid_rrf: bool = True,
        use_compaction: bool = True,
        max_obs_chars: int = 2400,
        max_obs_items: int = 12,
        max_iterations: int | None = None,
    ):
        self._llm = llm
        self._tools = list(tools)
        self._top_k_tools = top_k_tools
        self._use_compaction = use_compaction
        self._max_obs_chars = max_obs_chars
        self._max_obs_items = max_obs_items
        self._max_iterations = max_iterations

        self._shortlister = None
        if top_k_tools > 0 and top_k_tools < len(self._tools):
            if use_hybrid_rrf:
                self._shortlister = HybridRRFToolShortlister(top_k=top_k_tools)
            else:
                from agents.components.tool_shortlister import ToolShortlister
                self._shortlister = ToolShortlister(top_k=top_k_tools)
            self._shortlister.encode_tools(self._tools)

    async def run(self, query: str) -> dict:
        """Execute one Dashboard API query and return answer, tool calls, and usage."""
        if self._shortlister is not None:
            active_tools = self._shortlister.shortlist(query, self._tools)
        else:
            active_tools = list(self._tools)

        compaction_stats = CompactionStats()
        if self._use_compaction:
            bound_tools = [
                _wrap_tool_with_compaction(
                    t,
                    query=query,
                    max_chars=self._max_obs_chars,
                    max_items=self._max_obs_items,
                    stats=compaction_stats,
                )
                for t in active_tools
            ]
        else:
            bound_tools = active_tools

        agent = create_react_agent(self._llm, bound_tools)
        config: RunnableConfig | None = None
        if self._max_iterations is not None:
            config = RunnableConfig(recursion_limit=self._max_iterations * 2 + 1)

        result = await agent.ainvoke({"messages": [HumanMessage(content=query)]}, config=config)
        messages = result.get("messages", []) if isinstance(result, dict) else []

        tool_calls = []
        tool_call_args = {}
        final_content = ""
        trajectory = []

        for msg in messages:
            msg_class = msg.__class__.__name__
            entry = {"type": msg_class, "content": getattr(msg, "content", "")}
            if msg_class == "AIMessage":
                if msg.content:
                    final_content = msg.content
                if hasattr(msg, "tool_calls") and msg.tool_calls:
                    entry["tool_calls"] = []
                    for tc in msg.tool_calls:
                        tc_id = tc.get("id", "") or tc.get("tool_call_id", "")
                        tool_call_args[tc_id] = {
                            "name": tc.get("name", "unknown"),
                            "args": tc.get("args", {}),
                        }
                        entry["tool_calls"].append(
                            {"id": tc_id, "name": tc.get("name", "unknown"), "args": tc.get("args", {})}
                        )
            elif msg_class == "ToolMessage":
                tc_id = getattr(msg, "tool_call_id", "")
                info = tool_call_args.get(tc_id, {})
                tname = getattr(msg, "name", None) or info.get("name", "unknown")
                tool_calls.append(
                    {
                        "tool_name": tname,
                        "arguments": info.get("args", {}),
                        "result": msg.content,
                    }
                )
                entry["tool_name"] = tname
                entry["tool_call_id"] = tc_id
                entry["result"] = msg.content
            trajectory.append(entry)

        token_usage = _extract_token_usage(messages)
        return {
            "content": final_content,
            "tool_calls": tool_calls,
            "trajectory": trajectory,
            "all_tools": [t.name for t in self._tools],
            "shortlisted_tools": [t.name for t in active_tools],
            "token_usage": token_usage,
            "compaction": {
                "calls": compaction_stats.calls,
                "compacted_calls": compaction_stats.compacted_calls,
                "raw_chars": compaction_stats.raw_chars,
                "compacted_chars": compaction_stats.compacted_chars,
                "est_tokens_saved": compaction_stats.est_tokens_saved,
            },
        }
