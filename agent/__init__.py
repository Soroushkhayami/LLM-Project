"""Subtask 2 (Tool Selection — Dashboard APIs) agent components.

- Layer 2: HybridRRFToolShortlister (BM25 + dense embeddings fused with RRF)
- Layer 3: compact_observation (query-aware compaction for long JSON tool outputs)
- Subtask2Agent: LangGraph ReAct agent wiring Layers 2 & 3 with token-usage tracking
"""

from .compact_observation import compact_observation, CompactionStats
from .hybrid_shortlister import HybridRRFToolShortlister
from .subtask2_agent import Subtask2Agent

__all__ = [
    "HybridRRFToolShortlister",
    "compact_observation",
    "CompactionStats",
    "Subtask2Agent",
]
