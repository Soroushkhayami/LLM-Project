#!/usr/bin/env python3
"""Unit tests for Layer 3 `compact_observation` (including S2-2 10-match & DF-filter cases)."""

from __future__ import annotations

import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO_ROOT))

from agent.compact_observation import CompactionStats, compact_observation  # noqa: E402


def _make_players(n_total: int, n_boston: int) -> list[dict]:
    """Build synthetic player list with `n_boston` players from Boston."""
    # Place Boston players spread across the list (not all at index 0)
    boston_positions = {int(i * n_total / max(1, n_boston)) for i in range(n_boston)}
    # Ensure exact count
    idx = 0
    while len(boston_positions) < n_boston:
        boston_positions.add(idx)
        idx += 1
    return [
        {
            "player": f"Player_{i}",
            "city": "Boston" if i in boston_positions else f"City_{i % 20}",
            "points": i % 50,
        }
        for i in range(n_total)
    ]


def test_short_output_verbatim() -> None:
    raw = json.dumps({"count": 42})
    stats = CompactionStats()
    out = compact_observation(raw, query="How many?", stats=stats)
    assert out == raw
    assert stats.calls == 1 and stats.compacted_calls == 0 and stats.chars_saved == 0
    print("[PASS] short output returned verbatim")


def test_numeric_list_summary() -> None:
    nums = list(range(1, 1001))
    raw = json.dumps(nums)
    stats = CompactionStats()
    out = compact_observation(raw, query="What is the average of these numbers?", stats=stats)
    parsed = json.loads(out)
    assert len(out) <= 2400
    assert parsed["total_count"] == 1000
    assert parsed["min"] == 1
    assert parsed["max"] == 1000
    assert parsed["sum"] == 500500
    assert parsed["mean"] == 500.5
    assert "matched_count" not in parsed
    print(f"[PASS] 1,000 numbers: {len(raw)} -> {len(out)} chars (mean={parsed['mean']})")


def test_500_players_2_from_boston() -> None:
    raw = json.dumps({"players": _make_players(500, 2)})
    out = compact_observation(raw, query="Which players are from Boston?")
    parsed = json.loads(out)["players"]
    boston_kept = [p for p in parsed["items"] if p["city"] == "Boston"]
    assert len(out) <= 2400
    assert parsed["total_count"] == 500
    assert parsed["matched_count"] == 2
    assert parsed["matched_shown_count"] == 2
    assert "matched_omitted_count" not in parsed
    assert len(boston_kept) == 2
    print(f"[PASS] 500 players, 2 Boston: {len(raw)} -> {len(out)} chars (kept 2/2, shown={parsed['shown_count']})")


def test_500_players_10_from_boston() -> None:
    raw = json.dumps({"players": _make_players(500, 10)})
    out = compact_observation(raw, query="Which players are from Boston?")
    parsed = json.loads(out)["players"]
    boston_kept = [p for p in parsed["items"] if p["city"] == "Boston"]
    assert len(out) <= 2400
    assert parsed["total_count"] == 500
    assert parsed["matched_count"] == 10
    assert parsed["matched_shown_count"] == 10
    assert "matched_omitted_count" not in parsed
    assert len(boston_kept) == 10, f"Expected all 10 Boston players, got {len(boston_kept)}"
    assert parsed["shown_count"] == 12  # 10 Boston + 2 head/tail context samples
    assert parsed["omitted_count"] == 488
    print(f"[PASS] 500 players, 10 Boston: {len(raw)} -> {len(out)} chars (kept 10/10, shown={parsed['shown_count']})")


def test_500_players_20_from_boston_exceeds_max_items_but_fits_chars() -> None:
    raw = json.dumps({"players": _make_players(500, 20)})
    out = compact_observation(raw, query="List all players from Boston", max_chars=2400, max_items=12)
    parsed = json.loads(out)["players"]
    boston_kept = [p for p in parsed["items"] if p["city"] == "Boston"]
    assert len(out) <= 2400
    assert parsed["matched_count"] == 20
    assert parsed["matched_shown_count"] == 20
    assert len(boston_kept) == 20, f"Expected all 20 Boston players fitting in max_chars, got {len(boston_kept)}"
    assert parsed["shown_count"] == 20  # no extra head/tail once >= max_items
    print(f"[PASS] 500 players, 20 Boston: {len(raw)} -> {len(out)} chars (kept 20/20)")


def test_500_players_100_from_boston_reports_omitted_matches() -> None:
    raw = json.dumps({"players": _make_players(500, 100)})
    out = compact_observation(raw, query="List all players from Boston", max_chars=2400, max_items=12)
    parsed = json.loads(out)["players"]
    assert len(out) <= 2400
    assert parsed["matched_count"] == 100
    assert parsed["matched_shown_count"] == len(parsed["items"])
    assert parsed["matched_shown_count"] > 12  # uses char_budget instead of capping at 6 or 12
    assert parsed["matched_omitted_count"] == 100 - parsed["matched_shown_count"]
    assert all(p["city"] == "Boston" for p in parsed["items"])
    print(
        f"[PASS] 500 players, 100 Boston: {len(raw)} -> {len(out)} chars "
        f"(kept {parsed['matched_shown_count']}/100, matched_omitted={parsed['matched_omitted_count']})"
    )


def test_generic_query_words_do_not_inflate_matched_count() -> None:
    # Every item contains "player" and "city"; only 10 contain "boston".
    raw = json.dumps({"players": _make_players(500, 10)})
    for q in (
        "Which players are from Boston?",
        "Which player is from Boston?",
        "Please state the names of all player records with city Boston",
    ):
        out = compact_observation(raw, query=q)
        parsed = json.loads(out)["players"]
        assert parsed["matched_count"] == 10, f"Query {q!r} inflated matched_count to {parsed.get('matched_count')}"
        boston_kept = [p for p in parsed["items"] if p["city"] == "Boston"]
        assert len(boston_kept) == 10
    print("[PASS] generic/ubiquitous words ignored ('players' & 'player' both give matched_count=10)")


def main() -> None:
    test_short_output_verbatim()
    test_numeric_list_summary()
    test_500_players_2_from_boston()
    test_500_players_10_from_boston()
    test_500_players_20_from_boston_exceeds_max_items_but_fits_chars()
    test_500_players_100_from_boston_reports_omitted_matches()
    test_generic_query_words_do_not_inflate_matched_count()
    print("\n[PASS] All 7 compact_observation tests passed.")


if __name__ == "__main__":
    main()
