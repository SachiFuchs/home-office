"""Local TF-IDF cosine similarity matcher over previously indexed document metadata."""

from __future__ import annotations

import logging
import math
from collections import Counter
from typing import Any

logger = logging.getLogger(__name__)


class SimilarityMatcher:
    """Learns from indexed document history via pure-Python TF-IDF cosine similarity."""

    def __init__(self, min_score: float = 0.25) -> None:
        """Initialize matcher with a minimum cosine similarity threshold."""
        self._min_score = min_score

    def suggest(
        self,
        query_tokens: list[str],
        history_records: list[dict[str, Any]],
    ) -> dict[str, Any] | None:
        """Return the best similarity-based suggestion from indexed history, or None."""
        matches = self.find_top_matches(
            query_tokens, history_records, limit=1, min_score=self._min_score
        )
        return matches[0] if matches else None

    def find_top_matches(
        self,
        query_tokens: list[str],
        history_records: list[dict[str, Any]],
        *,
        limit: int = 5,
        min_score: float = 0.08,
    ) -> list[dict[str, Any]]:
        """Return up to `limit` most similar indexed documents sorted by cosine score."""
        indexed = [
            r for r in history_records
            if r.get("status") == "indexed"
            and r.get("target_relpath")
            and (r.get("learning_tokens") or [])
        ]
        if not query_tokens or not indexed or limit <= 0:
            return []

        doc_freq: Counter[str] = Counter()
        doc_vectors: list[tuple[dict[str, Any], Counter[str]]] = []
        for rec in indexed:
            toks = [str(t).lower() for t in (rec.get("learning_tokens") or []) if t]
            if not toks:
                continue
            tf = Counter(toks)
            for t in tf:
                doc_freq[t] += 1
            doc_vectors.append((rec, tf))

        if not doc_vectors:
            return []

        n_docs = len(doc_vectors) + 1
        q_tf = Counter(t.lower() for t in query_tokens if t)
        for t in q_tf:
            doc_freq[t] += 1

        q_weights = self._tfidf(q_tf, doc_freq, n_docs)
        q_norm = self._norm(q_weights)
        if q_norm == 0.0:
            return []

        scored: list[tuple[float, dict[str, Any]]] = []
        for rec, tf in doc_vectors:
            d_weights = self._tfidf(tf, doc_freq, n_docs)
            d_norm = self._norm(d_weights)
            if d_norm == 0.0:
                continue
            dot = sum(w * d_weights.get(tok, 0.0) for tok, w in q_weights.items())
            score = dot / (q_norm * d_norm)
            if score >= min_score:
                scored.append((score, rec))

        scored.sort(key=lambda pair: pair[0], reverse=True)
        results: list[dict[str, Any]] = []
        for score, rec in scored[:limit]:
            target_rel = str(rec.get("target_relpath") or "")
            results.append({
                "source": "similarity",
                "confidence": round(min(0.95, score), 2),
                "reference_index_id": rec.get("index_id"),
                "reference_filename": rec.get("target_filename"),
                "target_relpath": target_rel,
                "target_levels": [seg for seg in target_rel.split("/") if seg],
                "doc_name": str(rec.get("doc_name") or ""),
                "doc_sub_name": str(rec.get("doc_sub_name") or ""),
                "tags": list(rec.get("tags") or []),
                "text_excerpt": str(rec.get("text_excerpt") or "")[:220],
                "extracted_metadata": rec.get("extracted_metadata"),
                "ai_feedback": rec.get("ai_feedback"),
            })
        return results

    @staticmethod
    def _tfidf(tf: Counter[str], df: Counter[str], n_docs: int) -> dict[str, float]:
        """Compute log-normalized TF-IDF vector."""
        return {
            tok: (1.0 + math.log(count)) * (math.log((n_docs + 1) / (df[tok] + 1)) + 1.0)
            for tok, count in tf.items()
        }

    @staticmethod
    def _norm(vec: dict[str, float]) -> float:
        """Compute Euclidean L2 norm of a sparse weight dict."""
        return math.sqrt(sum(v * v for v in vec.values()))
