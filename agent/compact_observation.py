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
        "what", "which", "who", "whom", "whose", "when", "where", "why", "how",
        "many", "much", "list", "tell", "give", "show", "find", "state", "get",
        "please", "return", "provide", "name", "names", "number", "total",
        "average", "count", "percentage", "sum", "min", "max", "all", "any",
        "both", "each", "every", "some", "such", "other", "more", "most",
        "less", "least", "only", "also", "very", "just", "than", "then", "not",
        "the", "and", "for", "with", "from", "into", "onto", "over", "under",
        "after", "before", "about", "between", "during", "without", "within",
        "through", "that", "this", "these", "those", "there", "their", "they",
        "them", "his", "her", "its", "our", "your", "are", "was", "were",
        "been", "being", "have", "has", "had", "does", "did", "will", "would",
        "could", "should", "can", "may", "might", "must", "one", "two", "out",
    }
)
# Terms appearing in at least this fraction of items are treated as generic
# (e.g., repeated schema keys or domain nouns like "player") rather than filters.
_MAX_TERM_DOC_FREQ = 0.5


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
    seen: set[str] = set()
    out: List[str] = []
    for t in tokens:
        if len(t) > 2 and t not in _QUERY_STOPWORDS and t not in seen:
            seen.add(t)
            out.append(t)
    return out


def _item_tokens(item: Any) -> set[str]:
    text = json.dumps(item, ensure_ascii=False).lower() if not isinstance(item, str) else item.lower()
    return set(_WORD_RE.findall(text))


def _compact_list(
    items: List[Any],
    terms: Sequence[str],
    max_items: int,
    max_str: int = 300,
    char_budget: int = 2400,
) -> Any:
    n = len(items)
    if n <= max_items:
        return [_compact_value(x, terms, max_items, max_str=max_str, char_budget=char_budget) for x in items]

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

    # Filter out generic terms that appear in > 50% of items so repeated keys
    # or domain nouns (e.g., "player") do not mark the whole list as matching.
    matches: List[int] = []
    if terms:
        item_toks = [_item_tokens(item) for item in items]
        discriminative_terms = [
            t for t in terms if sum(1 for toks in item_toks if t in toks) <= n * _MAX_TERM_DOC_FREQ
        ]
        if discriminative_terms:
            scored: List[Tuple[int, int]] = [
                (sum(1 for t in discriminative_terms if t in item_toks[idx]), idx)
                for idx in range(n)
            ]
            matches = [
                idx for score, idx in sorted(scored, key=lambda x: (-x[0], x[1])) if score > 0
            ]

    # Reserve budget for summary metadata keys and outer wrapper overhead.
    overhead_chars = len(json.dumps(summary, ensure_ascii=False, separators=(",", ":"))) + 160
    items_budget = max(200, char_budget - overhead_chars)
    used_chars = 2  # "[]"

    compacted_cache: dict[int, Tuple[Any, int]] = {}

    def _prepare_item(idx: int) -> Tuple[Any, int]:
        if idx not in compacted_cache:
            cval = _compact_value(
                items[idx], terms, max_items, max_str=max_str, char_budget=max(200, items_budget // 2)
            )
            clen = len(json.dumps(cval, ensure_ascii=False, separators=(",", ":")))
            compacted_cache[idx] = (cval, clen)
        return compacted_cache[idx]

    chosen_indices: List[int] = []
    chosen_set: set[int] = set()

    # 1. Keep ALL matching items that fit within char_budget (not capped at max_items // 2).
    matched_shown = 0
    if matches:
        summary["matched_count"] = len(matches)
        for idx in matches:
            _, item_len = _prepare_item(idx)
            add_len = item_len + (1 if chosen_indices else 0)
            if chosen_indices and used_chars + add_len > items_budget:
                break
            chosen_indices.append(idx)
            chosen_set.add(idx)
            used_chars += add_len
            matched_shown += 1
        summary["matched_shown_count"] = matched_shown
        if matched_shown < len(matches):
            summary["matched_omitted_count"] = len(matches) - matched_shown

    # 2. Only if slots remain below max_items AND budget allows, add head + tail samples.
    remaining_slots = max(0, max_items - len(chosen_indices))
    if remaining_slots > 0:
        tail_target = min(2, remaining_slots // 2) if remaining_slots >= 2 else 0
        head_target = remaining_slots - tail_target

        head_added = 0
        for idx in range(n):
            if head_added >= head_target:
                break
            if idx in chosen_set:
                continue
            _, item_len = _prepare_item(idx)
            add_len = item_len + (1 if chosen_indices else 0)
            if chosen_indices and used_chars + add_len > items_budget:
                break
            chosen_indices.append(idx)
            chosen_set.add(idx)
            used_chars += add_len
            head_added += 1

        tail_added = 0
        for idx in range(n - 1, -1, -1):
            if tail_added >= tail_target:
                break
            if idx in chosen_set:
                continue
            _, item_len = _prepare_item(idx)
            add_len = item_len + (1 if chosen_indices else 0)
            if chosen_indices and used_chars + add_len > items_budget:
                break
            chosen_indices.append(idx)
            chosen_set.add(idx)
            used_chars += add_len
            tail_added += 1

    chosen_indices.sort()
    sampled = [_prepare_item(idx)[0] for idx in chosen_indices]
    summary["shown_count"] = len(sampled)
    summary["omitted_count"] = n - len(sampled)
    summary["items"] = sampled
    return summary


def _compact_value(
    value: Any,
    terms: Sequence[str],
    max_items: int,
    max_str: int = 300,
    char_budget: int = 2400,
) -> Any:
    if isinstance(value, str):
        if len(value) <= max_str:
            return value
        return value[:max_str] + f"... [+{len(value) - max_str} chars]"
    if isinstance(value, list):
        return _compact_list(value, terms, max_items, max_str=max_str, char_budget=char_budget)
    if isinstance(value, dict):
        # Drop null/empty string fields inside bulky objects when many keys exist
        out = {}
        drop_empties = len(value) > 8
        list_keys = [k for k, v in value.items() if isinstance(v, list)]
        per_list_budget = max(300, (char_budget - 60) // max(1, len(list_keys)))
        for k, v in value.items():
            if drop_empties and (v is None or v == "" or v == []):
                continue
            child_budget = per_list_budget if isinstance(v, list) else char_budget
            out[k] = _compact_value(v, terms, max_items, max_str=max_str, char_budget=child_budget)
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
        compacted_obj = _compact_value(parsed, terms, max_items=max_items, char_budget=max_chars)
        compacted = json.dumps(compacted_obj, ensure_ascii=False, separators=(",", ":"))
        # If still over budget after first pass, tighten char_budget and string length
        if len(compacted) > max_chars:
            compacted_obj = _compact_value(
                parsed,
                terms,
                max_items=max(4, max_items // 2),
                max_str=160,
                char_budget=max(300, max_chars - 120),
            )
            compacted = json.dumps(compacted_obj, ensure_ascii=False, separators=(",", ":"))
        if len(compacted) > max_chars:
            compacted = compacted[: max_chars - 40] + "... [compacted JSON truncated]"

    if stats is not None:
        stats.compacted_calls += 1
        stats.compacted_chars += len(compacted)
    return compacted
