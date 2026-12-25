"""Layer 3 — Output Compaction for long JSON tool observations.

Dashboard API tools frequently return large JSON arrays or verbose objects
(hundreds of rows/items), causing both token blow-up and final-stage extraction
errors. `compact_observation` keeps short outputs untouched and compresses
long JSON payloads while preserving exact counts, numeric aggregates,
query-relevant items, and head/tail samples.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any, List, Sequence, Tuple

_WORD_RE = re.compile(r"[a-z0-9]+")
_QUERY_STOPWORDS = frozenset(
    {
        "what", "which", "who", "when", "where", "how", "many", "much", "list",
        "tell", "give", "show", "find", "the", "and", "for", "with", "from",
        "that", "this", "are", "was", "were", "have", "has", "does", "did",
    }
)


@dataclass
class CompactionStats:
    calls: int = 0
    compacted_calls: int = 0
    raw_chars: int = 0
    compacted_chars: int = 0

    @property
    def chars_saved(self) -> int:
        return max(0, self.raw_chars - self.compacted_chars)

    @property
    def est_tokens_saved(self) -> int:
        return self.chars_saved // 4


def _query_terms(query: str) -> List[str]:
    tokens = _WORD_RE.findall((query or "").lower())
    return [t for t in tokens if len(t) > 2 and t not in _QUERY_STOPWORDS]


def _item_relevance(item: Any, terms: Sequence[str]) -> int:
    if not terms:
        return 0
    text = json.dumps(item, ensure_ascii=False).lower() if not isinstance(item, str) else item.lower()
    return sum(1 for t in terms if t in text)


def _compact_list(items: List[Any], terms: Sequence[str], max_items: int) -> Any:
    n = len(items)
    if n <= max_items:
        return [_compact_value(x, terms, max_items) for x in items]

    # Numeric summary if list is purely numeric
    nums = [x for x in items if isinstance(x, (int, float)) and not isinstance(x, bool)]
    summary: dict[str, Any] = {"total_count": n}
    if len(nums) == n and n > 0:
        summary["min"] = min(nums)
        summary["max"] = max(nums)
        summary["sum"] = round(sum(nums), 6)
        summary["mean"] = round(sum(nums) / n, 6)

    # Deduplicated count for scalar lists
    if all(isinstance(x, (str, int, float, bool, type(None))) for x in items):
        unique_vals = list(dict.fromkeys(items))
        summary["unique_count"] = len(unique_vals)
        if len(unique_vals) <= max_items:
            summary["unique_values"] = unique_vals
            return summary

    # Select query-matching items first, then head + tail
    chosen_indices: List[int] = []
    chosen_set: set[int] = set()

    if terms:
        scored: List[Tuple[int, int]] = [
            (_item_relevance(item, terms), idx) for idx, item in enumerate(items)
        ]
        matches = [idx for score, idx in sorted(scored, key=lambda x: (-x[0], x[1])) if score > 0]
        for idx in matches[: max(4, max_items // 2)]:
            chosen_indices.append(idx)
            chosen_set.add(idx)

    head_slots = max(3, (max_items - len(chosen_indices)) * 2 // 3)
    for idx in range(n):
        if len(chosen_indices) >= max_items - 2 or head_slots <= 0:
            break
        if idx not in chosen_set:
            chosen_indices.append(idx)
            chosen_set.add(idx)
            head_slots -= 1

    for idx in range(n - 1, -1, -1):
        if len(chosen_indices) >= max_items:
            break
        if idx not in chosen_set:
            chosen_indices.append(idx)
            chosen_set.add(idx)

    chosen_indices.sort()
    sampled = [_compact_value(items[idx], terms, max_items) for idx in chosen_indices]
    summary["shown_count"] = len(sampled)
    summary["omitted_count"] = n - len(sampled)
    summary["items"] = sampled
    return summary


def _compact_value(value: Any, terms: Sequence[str], max_items: int, max_str: int = 300) -> Any:
    if isinstance(value, str):
        if len(value) <= max_str:
            return value
        return value[:max_str] + f"... [+{len(value) - max_str} chars]"
    if isinstance(value, list):
        return _compact_list(value, terms, max_items)
    if isinstance(value, dict):
        # Drop null/empty string fields inside bulky objects when many keys exist
        out = {}
        drop_empties = len(value) > 8
        for k, v in value.items():
            if drop_empties and (v is None or v == "" or v == []):
                continue
            out[k] = _compact_value(v, terms, max_items, max_str=max_str)
        return out
    return value


def compact_observation(
    raw_output: str,
    query: str = "",
    max_chars: int = 2400,
    max_items: int = 12,
    stats: CompactionStats | None = None,
) -> str:
    """Compact long JSON (or plain text) tool observations for LLM consumption.

    Outputs shorter than ``max_chars`` are returned verbatim to avoid any loss
    of precision on normal responses.
    """
    text = raw_output if isinstance(raw_output, str) else str(raw_output)
    raw_len = len(text)
    if stats is not None:
        stats.calls += 1
        stats.raw_chars += raw_len

    if raw_len <= max_chars:
        if stats is not None:
            stats.compacted_chars += raw_len
        return text

    terms = _query_terms(query)
    compacted: str

    try:
        parsed = json.loads(text)
    except (ValueError, TypeError):
        half = max(200, (max_chars - 80) // 2)
        compacted = (
            text[:half]
            + f"\n... [truncated {raw_len - 2 * half} chars] ...\n"
            + text[-half:]
        )
    else:
        compacted_obj = _compact_value(parsed, terms, max_items=max_items)
        compacted = json.dumps(compacted_obj, ensure_ascii=False, separators=(",", ":"))
        # If still over budget after first pass, tighten max_items
        if len(compacted) > max_chars:
            compacted_obj = _compact_value(parsed, terms, max_items=max(4, max_items // 2), max_str=160)
            compacted = json.dumps(compacted_obj, ensure_ascii=False, separators=(",", ":"))
        if len(compacted) > max_chars:
            compacted = compacted[: max_chars - 40] + "... [compacted JSON truncated]"

    if stats is not None:
        stats.compacted_calls += 1
        stats.compacted_chars += len(compacted)
    return compacted
