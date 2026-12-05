"""Filtered query engine over normalized transactions."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class TransactionQuery:
    """Filters, sorts and paginates transactions from the JSONL store."""

    def filter_records(
        self,
        transactions: list[dict[str, Any]],
        *,
        source: str | None = None,
        account_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
    ) -> list[dict[str, Any]]:
        """Filter transactions by source, account, date range, amount and text.

        Args:
            transactions: Full list of loaded transaction dicts.
            source: Optional source filter (e.g. 'sskm').
            account_id: Optional account_id filter.
            date_from: Inclusive lower bound ISO date (YYYY-MM-DD).
            date_to: Inclusive upper bound ISO date (YYYY-MM-DD).
            query: Case-insensitive substring search in counterparty/purpose/type.
            min_amount: Inclusive minimum signed amount.
            max_amount: Inclusive maximum signed amount.

        Returns:
            Filtered list of transaction dicts.
        """
        needle = query.strip().lower() if query else None
        source_norm = source.strip().lower() if source else None
        account_norm = account_id.strip() if account_id else None

        matched: list[dict[str, Any]] = []
        for txn in transactions:
            if source_norm and str(txn.get("source", "")).lower() != source_norm:
                continue
            if account_norm and str(txn.get("account_id", "")) != account_norm:
                continue
            booking_date = str(txn.get("booking_date", ""))
            if date_from and booking_date < date_from:
                continue
            if date_to and booking_date > date_to:
                continue
            amount = float(txn.get("amount", 0.0))
            if min_amount is not None and amount < min_amount:
                continue
            if max_amount is not None and amount > max_amount:
                continue
            if needle and not self._matches_text(txn, needle):
                continue
            matched.append(txn)

        logger.debug("Filtered %d of %d transactions", len(matched), len(transactions))
        return matched

    def execute(
        self,
        transactions: list[dict[str, Any]],
        *,
        source: str | None = None,
        account_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
        limit: int = 50,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Run a filtered, newest-first paginated transaction query.

        Args:
            transactions: Full list of loaded transactions.
            source: Optional source filter.
            account_id: Optional account_id filter.
            date_from: Optional lower date bound.
            date_to: Optional upper date bound.
            query: Optional substring query.
            min_amount: Optional minimum amount.
            max_amount: Optional maximum amount.
            limit: Maximum returned items (<= 0 returns all from offset).
            offset: Number of matching items to skip.

        Returns:
            Dict with total, count and transactions list.
        """
        filtered = self.filter_records(
            transactions,
            source=source,
            account_id=account_id,
            date_from=date_from,
            date_to=date_to,
            query=query,
            min_amount=min_amount,
            max_amount=max_amount,
        )
        ordered = sorted(
            filtered,
            key=lambda item: (
                str(item.get("booking_date", "")),
                str(item.get("transaction_id", "")),
            ),
            reverse=True,
        )
        start = max(offset, 0)
        page = ordered[start:] if limit <= 0 else ordered[start : start + limit]
        return {
            "total": len(ordered),
            "count": len(page),
            "transactions": page,
        }

    @staticmethod
    def _matches_text(txn: dict[str, Any], needle: str) -> bool:
        """Return True if needle appears in counterparty name, purpose or booking type."""
        counterparty = txn.get("counterparty") or {}
        haystack = " ".join([
            str(counterparty.get("name") or ""),
            str(txn.get("purpose") or ""),
            str(txn.get("booking_type") or ""),
        ]).lower()
        return needle in haystack
