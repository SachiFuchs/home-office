"""Decimal-accurate statistics aggregator across accounts and currencies."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

from core.banking.transaction_query import TransactionQuery

logger = logging.getLogger(__name__)


class BankStats:
    """Computes global and per-account transaction statistics."""

    def __init__(self) -> None:
        """Initialize the statistics engine."""
        self._query = TransactionQuery()

    def compute(
        self,
        transactions: list[dict[str, Any]],
        accounts: list[dict[str, Any]],
        *,
        source: str | None = None,
        account_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
    ) -> dict[str, Any]:
        """Compute counts, date spans and Decimal-accurate totals.

        Args:
            transactions: Full list of loaded transactions.
            accounts: Full list of registered accounts.
            source: Optional source filter.
            account_id: Optional account_id filter.
            date_from: Optional lower date bound (YYYY-MM-DD).
            date_to: Optional upper date bound (YYYY-MM-DD).

        Returns:
            Aggregated statistics dictionary.
        """
        filtered = self._query.filter_records(
            transactions,
            source=source,
            account_id=account_id,
            date_from=date_from,
            date_to=date_to,
        )
        account_map = {str(acc.get("id", "")): acc for acc in accounts}
        global_summary = self._summarize_group(filtered)

        grouped: dict[str, list[dict[str, Any]]] = {}
        for txn in filtered:
            acc_id = str(txn.get("account_id", ""))
            grouped.setdefault(acc_id, []).append(txn)

        account_rows: list[dict[str, Any]] = []
        for acc_id in sorted(grouped):
            acc_info = account_map.get(acc_id, {})
            summary = self._summarize_group(grouped[acc_id])
            account_rows.append({
                "account_id": acc_id,
                "name": acc_info.get("name", acc_id),
                "institution": acc_info.get("institution", ""),
                "account_type": acc_info.get("account_type", ""),
                "count": summary["count"],
                "first_date": summary["first_date"],
                "last_date": summary["last_date"],
                "by_currency": summary["by_currency"],
            })

        logger.debug("Computed stats for %d transactions across %d accounts", len(filtered), len(account_rows))
        return {
            "total_count": global_summary["count"],
            "first_date": global_summary["first_date"],
            "last_date": global_summary["last_date"],
            "by_currency": global_summary["by_currency"],
            "accounts": account_rows,
        }

    def _summarize_group(self, items: list[dict[str, Any]]) -> dict[str, Any]:
        """Aggregate count, date span and per-currency sums for a group of transactions."""
        if not items:
            return {
                "count": 0,
                "first_date": None,
                "last_date": None,
                "by_currency": {},
            }

        dates = [str(item.get("booking_date", "")) for item in items if item.get("booking_date")]
        buckets: dict[str, dict[str, Any]] = {}
        for item in items:
            currency = str(item.get("currency", "EUR")).upper()
            amount = Decimal(str(item.get("amount", 0))).quantize(Decimal("0.01"))
            bucket = buckets.setdefault(
                currency,
                {
                    "count": 0,
                    "income_total": Decimal("0.00"),
                    "expense_total": Decimal("0.00"),
                    "net_total": Decimal("0.00"),
                },
            )
            bucket["count"] += 1
            if amount > 0:
                bucket["income_total"] += amount
            elif amount < 0:
                bucket["expense_total"] += amount
            bucket["net_total"] += amount

        by_currency = {
            currency: {
                "count": data["count"],
                "income_total": float(data["income_total"].quantize(Decimal("0.01"))),
                "expense_total": float(data["expense_total"].quantize(Decimal("0.01"))),
                "net_total": float(data["net_total"].quantize(Decimal("0.01"))),
            }
            for currency, data in sorted(buckets.items())
        }
        return {
            "count": len(items),
            "first_date": min(dates) if dates else None,
            "last_date": max(dates) if dates else None,
            "by_currency": by_currency,
        }
