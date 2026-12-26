"""Filtering, sorting and aggregate summaries for insurance documents."""

from __future__ import annotations

import logging
from collections import Counter
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)


class InsuranceQuery:
    """Filters and paginates insurance document records from data/versicherungen/documents.jsonl."""

    def execute(
        self,
        documents: list[dict[str, Any]],
        *,
        provider: str | None = None,
        category: str | None = None,
        status: str | None = None,
        needs_review: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return filtered insurance documents sorted newest-first alongside summary counts."""
        scoped = [d for d in documents if not provider or d.get("provider") == provider]
        by_category = dict(sorted(Counter(str(d.get("category") or "unset") for d in scoped).items()))
        needs_review_count = sum(1 for d in scoped if d.get("needs_review"))

        needle = query.strip().lower() if isinstance(query, str) and query.strip() else None
        filtered = [
            doc
            for doc in scoped
            if self._matches(
                doc,
                category=category,
                status=status,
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
            "by_category": by_category,
            "summary": self._summarize(filtered),
            "documents": page,
        }

    @staticmethod
    def _matches(
        doc: dict[str, Any],
        *,
        category: str | None,
        status: str | None,
        needs_review: bool | None,
        date_from: str | None,
        date_to: str | None,
        needle: str | None,
    ) -> bool:
        """Check whether a single document satisfies all active filter criteria."""
        if category:
            if category == "unset":
                if doc.get("category") is not None:
                    return False
            elif doc.get("category") != category:
                return False

        if needs_review is not None and bool(doc.get("needs_review")) is not bool(needs_review):
            return False

        if status:
            if doc.get("category") == "abrechnung":
                st = (doc.get("settlement") or {}).get("status") if isinstance(doc.get("settlement"), dict) else None
                if st != status:
                    return False
            else:
                if doc.get("doc_subtype") != status:
                    return False

        doc_date = str(doc.get("doc_date") or "")
        if date_from and (not doc_date or doc_date < date_from):
            return False
        if date_to and (not doc_date or doc_date > date_to):
            return False

        if needle:
            s = doc.get("settlement") if isinstance(doc.get("settlement"), dict) else {}
            c = doc.get("contract") if isinstance(doc.get("contract"), dict) else {}
            parts: list[str] = [
                str(part)
                for part in (
                    doc.get("title") or "",
                    doc.get("filename") or "",
                    doc.get("source_relpath") or "",
                    doc.get("doc_subtype") or "",
                    doc.get("notes") or "",
                    s.get("settlement_number") or "",
                    s.get("policy_number") or "",
                    s.get("aerzte_doc_id") or "",
                    s.get("transaction_id") or "",
                    c.get("policy_number") or "",
                    c.get("tariff") or "",
                )
            ]
            for flag in s.get("rule_flags") or []:
                parts.append(str(flag))
            for ann in s.get("annotations") or []:
                if isinstance(ann, dict):
                    parts.append(str(ann.get("text") or ""))
            for pos in s.get("positions") or []:
                if isinstance(pos, dict):
                    parts.extend(
                        str(pos.get(k) or "")
                        for k in ("receipt_number", "description", "tariff", "treatment_period")
                    )
                    for pann in pos.get("annotations") or []:
                        if isinstance(pann, dict):
                            parts.extend(str(pann.get(k) or "") for k in ("code", "title", "text"))
            if needle not in " ".join(parts).lower():
                return False

        return True

    @staticmethod
    def _summarize(documents: list[dict[str, Any]]) -> dict[str, Any]:
        """Compute Decimal-accurate settlement sums and latest monthly contribution."""
        submitted = Decimal("0.00")
        reimbursed = Decimal("0.00")
        own_share = Decimal("0.00")
        latest_key = ""
        latest_monthly: float | None = None
        latest_tariff: str | None = None
        latest_effective: str | None = None

        for doc in documents:
            s = doc.get("settlement")
            if isinstance(s, dict):
                if s.get("submitted_amount") is not None:
                    submitted += Decimal(str(s["submitted_amount"])).quantize(Decimal("0.01"))
                if s.get("reimbursed_amount") is not None:
                    reimbursed += Decimal(str(s["reimbursed_amount"])).quantize(Decimal("0.01"))
                if s.get("own_share") is not None:
                    own_share += Decimal(str(s["own_share"])).quantize(Decimal("0.01"))
            c = doc.get("contract")
            if isinstance(c, dict) and c.get("monthly_contribution") is not None:
                eff = str(c.get("effective_from") or doc.get("doc_date") or "")
                sort_key = f"{eff}|{doc.get('doc_id') or ''}"
                if sort_key >= latest_key:
                    latest_key = sort_key
                    latest_monthly = float(Decimal(str(c["monthly_contribution"])).quantize(Decimal("0.01")))
                    latest_tariff = c.get("tariff")
                    latest_effective = c.get("effective_from") or doc.get("doc_date")

        annual = (
            float((Decimal(str(latest_monthly)) * Decimal(12)).quantize(Decimal("0.01")))
            if latest_monthly is not None
            else None
        )
        return {
            "submitted_total": float(submitted.quantize(Decimal("0.01"))),
            "reimbursed_total": float(reimbursed.quantize(Decimal("0.01"))),
            "own_share_total": float(own_share.quantize(Decimal("0.01"))),
            "latest_monthly_contribution": latest_monthly,
            "annual_contribution": annual,
            "latest_tariff": latest_tariff,
            "latest_effective_from": latest_effective,
            "currency": "EUR",
        }
