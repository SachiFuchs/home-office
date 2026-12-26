"""Decimal-accurate statistics for insurance settlements and contract contributions."""

from __future__ import annotations

import logging
from collections import Counter
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class InsuranceStats:
    """Computes summary counts, settlement totals and latest contribution across insurance docs."""

    def compute(self, documents: list[dict[str, Any]], *, provider: str | None = None) -> dict[str, Any]:
        """Aggregate document counts, settlement totals, and latest monthly contribution."""
        scoped = [d for d in documents if not provider or d.get("provider") == provider]
        by_category = dict(sorted(Counter(str(d.get("category") or "unset") for d in scoped).items()))
        by_provider = dict(sorted(Counter(str(d.get("provider") or "unknown") for d in documents).items()))
        needs_review_count = sum(1 for d in scoped if d.get("needs_review"))

        s_count = 0
        s_open = 0
        submitted = Decimal("0.00")
        reimbursed = Decimal("0.00")
        own_share = Decimal("0.00")

        c_count = 0
        latest_key = ""
        latest_monthly: float | None = None
        latest_effective: str | None = None
        latest_tariff: str | None = None

        for doc in scoped:
            s = doc.get("settlement")
            if doc.get("category") == "abrechnung" or isinstance(s, dict):
                s_count += 1
                if isinstance(s, dict):
                    if s.get("status") == "open":
                        s_open += 1
                    if s.get("submitted_amount") is not None:
                        submitted += Decimal(str(s["submitted_amount"])).quantize(Decimal("0.01"))
                    if s.get("reimbursed_amount") is not None:
                        reimbursed += Decimal(str(s["reimbursed_amount"])).quantize(Decimal("0.01"))
                    if s.get("own_share") is not None:
                        own_share += Decimal(str(s["own_share"])).quantize(Decimal("0.01"))

            c = doc.get("contract")
            if doc.get("category") == "vertragsdokument" or isinstance(c, dict):
                c_count += 1
                if isinstance(c, dict) and c.get("monthly_contribution") is not None:
                    eff = str(c.get("effective_from") or doc.get("doc_date") or "")
                    sort_key = f"{eff}|{doc.get('doc_id') or ''}"
                    if sort_key >= latest_key:
                        latest_key = sort_key
                        latest_monthly = float(Decimal(str(c["monthly_contribution"])).quantize(Decimal("0.01")))
                        latest_effective = c.get("effective_from") or doc.get("doc_date")
                        latest_tariff = c.get("tariff")

        annual = (
            float((Decimal(str(latest_monthly)) * Decimal("12")).quantize(Decimal("0.01")))
            if latest_monthly is not None
            else None
        )
        return {
            "total_count": len(scoped),
            "needs_review_count": needs_review_count,
            "by_category": by_category,
            "by_provider": by_provider,
            "settlements": {
                "count": s_count,
                "open_count": s_open,
                "submitted_total": float(submitted.quantize(Decimal("0.01"))),
                "reimbursed_total": float(reimbursed.quantize(Decimal("0.01"))),
                "own_share_total": float(own_share.quantize(Decimal("0.01"))),
                "currency": "EUR",
            },
            "contracts": {
                "count": c_count,
                "latest_monthly_contribution": latest_monthly,
                "annual_contribution": annual,
                "latest_effective_from": latest_effective,
                "latest_tariff": latest_tariff,
                "currency": "EUR",
            },
        }
