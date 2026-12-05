"""Decimal-accurate statistics for Aerzte/medical documents and invoices."""

from __future__ import annotations

import logging
from collections import Counter
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class DocumentStats:
    """Computes summary counts and invoice totals across data/aerzte/documents.jsonl."""

    def compute(self, documents: list[dict[str, Any]]) -> dict[str, Any]:
        """Aggregate document counts by type and invoice totals using Decimal."""
        by_type = dict(sorted(Counter(str(d.get("doc_type") or "unset") for d in documents).items()))
        needs_review_count = sum(1 for d in documents if d.get("needs_review"))

        inv_count = 0
        open_count = 0
        paid_count = 0
        open_total = Decimal("0.00")
        paid_total = Decimal("0.00")
        total_amount = Decimal("0.00")

        for doc in documents:
            inv = doc.get("invoice")
            if not isinstance(inv, dict):
                continue
            inv_count += 1
            amount = inv.get("amount_total")
            dec = Decimal(str(amount)).quantize(Decimal("0.01")) if amount is not None else Decimal("0.00")
            total_amount += dec
            status = inv.get("payment_status")
            if status == "open":
                open_count += 1
                open_total += dec
            elif status == "paid":
                paid_count += 1
                paid_total += dec

        return {
            "total_count": len(documents),
            "needs_review_count": needs_review_count,
            "by_type": by_type,
            "invoices": {
                "count": inv_count,
                "open_count": open_count,
                "paid_count": paid_count,
                "open_total": float(open_total.quantize(Decimal("0.01"))),
                "paid_total": float(paid_total.quantize(Decimal("0.01"))),
                "total_amount": float(total_amount.quantize(Decimal("0.01"))),
                "currency": "EUR",
            },
        }
