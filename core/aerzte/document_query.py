"""Filtering, sorting and aggregate counts for Aerzte/medical documents."""

from __future__ import annotations

import logging
from collections import Counter
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class DocumentQuery:
    """Filters and paginates document records from data/aerzte/documents.jsonl."""

    def execute(
        self,
        documents: list[dict[str, Any]],
        *,
        doc_type: str | None = None,
        payment_status: str | None = None,
        needs_review: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return filtered documents sorted newest-first alongside summary counts."""
        by_type = dict(sorted(Counter(str(d.get("doc_type") or "unset") for d in documents).items()))
        needs_review_count = sum(1 for d in documents if d.get("needs_review"))
        open_count, open_total = self._sum_open_invoices(documents)

        needle = query.strip().lower() if isinstance(query, str) and query.strip() else None
        filtered = [
            doc for doc in documents
            if self._matches(
                doc,
                doc_type=doc_type,
                payment_status=payment_status,
                needs_review=needs_review,
                date_from=date_from,
                date_to=date_to,
                needle=needle,
            )
        ]

        filtered.sort(
            key=lambda d: (str(d.get("doc_date") or ""), str(d.get("doc_id") or "")),
            reverse=True,
        )
        total = len(filtered)
        start = max(0, int(offset))
        page = filtered[start:] if int(limit) <= 0 else filtered[start : start + int(limit)]

        return {
            "total": total,
            "count": len(page),
            "needs_review_count": needs_review_count,
            "open_invoices_count": open_count,
            "open_invoices_total": open_total,
            "by_type": by_type,
            "documents": page,
        }

    @staticmethod
    def _matches(
        doc: dict[str, Any],
        *,
        doc_type: str | None,
        payment_status: str | None,
        needs_review: bool | None,
        date_from: str | None,
        date_to: str | None,
        needle: str | None,
    ) -> bool:
        """Check whether a single document satisfies all active filter criteria."""
        if doc_type:
            if doc_type == "unset":
                if doc.get("doc_type") is not None:
                    return False
            elif doc.get("doc_type") != doc_type:
                return False

        if needs_review is not None and bool(doc.get("needs_review")) is not bool(needs_review):
            return False

        if payment_status:
            inv = doc.get("invoice")
            inv_status = inv.get("payment_status") if isinstance(inv, dict) else None
            if inv_status != payment_status:
                return False

        doc_date = str(doc.get("doc_date") or "")
        if date_from and (not doc_date or doc_date < date_from):
            return False
        if date_to and (not doc_date or doc_date > date_to):
            return False

        if needle:
            issuer = doc.get("issuer") if isinstance(doc.get("issuer"), dict) else {}
            inv = doc.get("invoice") if isinstance(doc.get("invoice"), dict) else {}
            haystack = " ".join(
                str(part)
                for part in (
                    doc.get("title") or "",
                    doc.get("filename") or "",
                    doc.get("source_relpath") or "",
                    issuer.get("name") or "",
                    doc.get("recipient") or "",
                    doc.get("notes") or "",
                    inv.get("invoice_number") or "",
                    inv.get("customer_number") or "",
                )
            ).lower()
            if needle not in haystack:
                return False

        return True

    @staticmethod
    def _sum_open_invoices(documents: list[dict[str, Any]]) -> tuple[int, float]:
        """Count open invoices and compute Decimal-accurate EUR total."""
        count = 0
        total = Decimal("0.00")
        for doc in documents:
            inv = doc.get("invoice")
            if not isinstance(inv, dict):
                continue
            if inv.get("payment_status") == "open":
                count += 1
                amount = inv.get("amount_total")
                if amount is not None:
                    total += Decimal(str(amount)).quantize(Decimal("0.01"))
        return count, float(total.quantize(Decimal("0.01")))
