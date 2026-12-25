"""Layer 2 — Hybrid RRF Tool Shortlister (BM25 + Dense Embeddings via RRF).

Combines lexical BM25Okapi over rich tool signatures (name + snake_case tokens +
description + parameter names/descriptions) with dense cosine similarity
(sentence-transformers) using Reciprocal Rank Fusion (RRF), keeping pinned
utility tools (e.g. `query_*`) and returning top_k tools per query.
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any, Dict, List, Sequence

import numpy as np
from sentence_transformers import SentenceTransformer

_TOKEN_RE = re.compile(r"[a-z0-9]+")
_STOPWORDS = frozenset(
    {
        "a", "an", "the", "of", "in", "on", "for", "to", "by", "from", "with",
        "at", "as", "is", "are", "was", "were", "be", "or", "and", "that",
        "this", "which", "what", "who", "how", "many", "all", "get", "return",
        "returns", "retrieve", "retrieves", "given", "based", "using",
    }
)


def _tokenize(text: str, drop_stopwords: bool = True) -> List[str]:
    """Tokenize text while splitting snake_case and camelCase identifiers."""
    # Split camelCase before lowercasing
    spaced = re.sub(r"([a-z0-9])([A-Z])", r"\1 \2", text)
    spaced = spaced.replace("_", " ").replace("-", " ").lower()
    tokens = _TOKEN_RE.findall(spaced)
    if drop_stopwords:
        filtered = [t for t in tokens if t not in _STOPWORDS and len(t) > 1]
        return filtered or tokens
    return tokens


def _extract_tool_fields(tool: Any) -> Dict[str, Any]:
    """Extract name, description, and parameter schema details from a tool."""
    if isinstance(tool, dict):
        name = tool.get("name", "") or ""
        description = tool.get("description", "") or ""
        schema = tool.get("inputSchema") or tool.get("input_schema") or tool.get("parameters") or {}
    else:
        name = getattr(tool, "name", "") or ""
        description = getattr(tool, "description", "") or ""
        schema = {}
        args_schema = getattr(tool, "args_schema", None)
        if isinstance(args_schema, dict):
            schema = args_schema
        elif args_schema is not None and hasattr(args_schema, "model_json_schema"):
            try:
                schema = args_schema.model_json_schema()
            except Exception:
                schema = {}
        elif hasattr(tool, "args") and isinstance(tool.args, dict):
            schema = {"properties": tool.args}

    props = schema.get("properties", {}) if isinstance(schema, dict) else {}
    param_parts: List[str] = []
    if isinstance(props, dict):
        for pname, pmeta in props.items():
            pdesc = pmeta.get("description", "") if isinstance(pmeta, dict) else ""
            param_parts.append(f"{pname} {pdesc}".strip())

    return {
        "name": name,
        "description": description,
        "params_text": "; ".join(param_parts),
    }


class _BM25Index:
    """Lightweight pure-Python BM25Okapi index (zero external dependencies)."""

    def __init__(self, corpus_tokens: Sequence[List[str]], k1: float = 1.5, b: float = 0.75):
        self.k1 = k1
        self.b = b
        self.n_docs = len(corpus_tokens)
        self.doc_lens = [len(doc) for doc in corpus_tokens]
        self.avgdl = (sum(self.doc_lens) / self.n_docs) if self.n_docs else 1.0
        self.doc_freqs: List[Counter] = [Counter(doc) for doc in corpus_tokens]

        df: Counter = Counter()
        for freq in self.doc_freqs:
            for term in freq:
                df[term] += 1
        self.idf: Dict[str, float] = {
            term: math.log(1.0 + (self.n_docs - count + 0.5) / (count + 0.5))
            for term, count in df.items()
        }

    def score(self, query_tokens: Sequence[str]) -> np.ndarray:
        scores = np.zeros(self.n_docs, dtype=np.float64)
        if not query_tokens or self.n_docs == 0:
            return scores
        for i, freq in enumerate(self.doc_freqs):
            dl = self.doc_lens[i]
            denom_norm = self.k1 * (1.0 - self.b + self.b * (dl / self.avgdl))
            total = 0.0
            for term in query_tokens:
                tf = freq.get(term, 0)
                if tf > 0:
                    idf = self.idf.get(term, 0.0)
                    total += idf * (tf * (self.k1 + 1.0)) / (tf + denom_norm)
            scores[i] = total
        return scores


class HybridRRFToolShortlister:
    """Hybrid BM25 + dense-embedding shortlister fused via Reciprocal Rank Fusion.

    Drop-in replacement for VAKRA's dense-only ``ToolShortlister`` (same
    ``encode_tools`` and ``shortlist`` interface).
    """

    def __init__(
        self,
        top_k: int = 20,
        model_name: str = "all-MiniLM-L6-v2",
        rrf_k: int = 60,
        bm25_weight: float = 1.0,
        dense_weight: float = 1.0,
        utility_prefixes: tuple[str, ...] = ("query_", "list_", "get_all_"),
        max_pinned_utility: int = 3,
    ):
        self.top_k = top_k
        self.model_name = model_name
        self.rrf_k = rrf_k
        self.bm25_weight = bm25_weight
        self.dense_weight = dense_weight
        self.utility_prefixes = utility_prefixes
        self.max_pinned_utility = max_pinned_utility

        self.model = SentenceTransformer(model_name)
        self._tools: List[Any] | None = None
        self._tool_embeddings: np.ndarray | None = None
        self._bm25: _BM25Index | None = None

    @staticmethod
    def _tool_name(tool: Any) -> str:
        if isinstance(tool, dict):
            return tool.get("name", "") or ""
        return getattr(tool, "name", "") or ""

    @staticmethod
    def _tool_dense_text(tool: Any) -> str:
        fields = _extract_tool_fields(tool)
        readable_name = fields["name"].replace("_", " ")
        parts = [f"{fields['name']} ({readable_name})"]
        if fields["description"]:
            parts.append(fields["description"])
        if fields["params_text"]:
            parts.append(f"Parameters: {fields['params_text']}")
        return " | ".join(parts)

    @staticmethod
    def _tool_bm25_tokens(tool: Any) -> List[str]:
        fields = _extract_tool_fields(tool)
        # Boost tool name tokens (2x) since Dashboard API names encode intent strongly
        name_tokens = _tokenize(fields["name"], drop_stopwords=True)
        desc_tokens = _tokenize(fields["description"], drop_stopwords=True)
        param_tokens = _tokenize(fields["params_text"], drop_stopwords=True)
        return name_tokens + name_tokens + desc_tokens + param_tokens

    def _is_pinned_utility(self, tool: Any) -> bool:
        name = self._tool_name(tool)
        if name.startswith("query_"):
            return True
        return False

    def _is_soft_utility(self, tool: Any) -> bool:
        name = self._tool_name(tool)
        return any(name.startswith(p) for p in self.utility_prefixes if p != "query_")

    def encode_tools(self, tools: Sequence[Any]) -> None:
        """Pre-compute dense embeddings and BM25 index once per domain."""
        self._tools = list(tools)
        dense_texts = [self._tool_dense_text(t) for t in self._tools]
        embs = self.model.encode(dense_texts, convert_to_numpy=True)
        norms = np.linalg.norm(embs, axis=1, keepdims=True)
        self._tool_embeddings = embs / np.where(norms == 0, 1.0, norms)
        self._bm25 = _BM25Index([self._tool_bm25_tokens(t) for t in self._tools])

    def shortlist(self, query: str, tools: Sequence[Any]) -> List[Any]:
        """Return top_k tools ranked by Hybrid BM25 + Dense RRF fusion."""
        tools_list = list(tools)
        if len(tools_list) <= self.top_k:
            return tools_list

        # Ensure index matches current catalog
        if (
            self._tools is None
            or len(self._tools) != len(tools_list)
            or self._tool_embeddings is None
            or self._bm25 is None
        ):
            self.encode_tools(tools_list)

        assert self._tool_embeddings is not None and self._bm25 is not None

        # 1. Dense cosine similarity
        query_emb = self.model.encode([query], convert_to_numpy=True)
        q_norm = np.linalg.norm(query_emb, axis=1, keepdims=True)
        query_emb = query_emb / np.where(q_norm == 0, 1.0, q_norm)
        dense_scores = (self._tool_embeddings @ query_emb.T).reshape(-1)

        # 2. BM25 lexical similarity
        q_tokens = _tokenize(query, drop_stopwords=True)
        bm25_scores = self._bm25.score(q_tokens)

        # 3. Compute 1-based ranks (higher score -> rank 1)
        n = len(tools_list)
        dense_order = np.argsort(-dense_scores, kind="stable")
        bm25_order = np.argsort(-bm25_scores, kind="stable")

        dense_ranks = np.empty(n, dtype=np.int64)
        bm25_ranks = np.empty(n, dtype=np.int64)
        dense_ranks[dense_order] = np.arange(1, n + 1)
        bm25_ranks[bm25_order] = np.arange(1, n + 1)

        # 4. Reciprocal Rank Fusion
        rrf_scores = np.zeros(n, dtype=np.float64)
        for i in range(n):
            score = self.dense_weight / (self.rrf_k + dense_ranks[i])
            if bm25_scores[i] > 0:
                score += self.bm25_weight / (self.rrf_k + bm25_ranks[i])
            rrf_scores[i] = score

        # 5. Pin query_* tools + up to max_pinned_utility soft utility tools (e.g., list_* / get_all_*)
        selected_indices: List[int] = []
        selected_set: set[int] = set()

        for i, tool in enumerate(tools_list):
            if self._is_pinned_utility(tool):
                selected_indices.append(i)
                selected_set.add(i)

        soft_utilities = [
            i for i in np.argsort(-rrf_scores, kind="stable")
            if i not in selected_set and self._is_soft_utility(tools_list[i])
        ][: self.max_pinned_utility]
        for i in soft_utilities:
            if len(selected_indices) < self.top_k:
                selected_indices.append(int(i))
                selected_set.add(int(i))

        # 6. Fill remaining slots by RRF score
        for i in np.argsort(-rrf_scores, kind="stable"):
            if len(selected_indices) >= self.top_k:
                break
            idx = int(i)
            if idx not in selected_set:
                selected_indices.append(idx)
                selected_set.add(idx)

        # Preserve RRF priority ordering for non-pinned items
        selected_indices.sort(
            key=lambda idx: (0 if self._is_pinned_utility(tools_list[idx]) else 1, -rrf_scores[idx])
        )
        return [tools_list[idx] for idx in selected_indices[: self.top_k]]
