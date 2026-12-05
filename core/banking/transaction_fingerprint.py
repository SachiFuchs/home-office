"""Deterministic transaction ID generator for idempotent multi-bank ETL."""

from __future__ import annotations

import hashlib
import logging
from decimal import Decimal

logger = logging.getLogger(__name__)


class TransactionFingerprint:
    """Computes stable transaction IDs independent of mutable account labels."""

    _SEPARATOR = "\x1f"

    def __init__(self) -> None:
        """Initialize per-file occurrence counters for identical rows."""
        self._occurrences: dict[str, int] = {}

    def compute(
        self,
        *,
        source: str,
        canonical_account_key: str,
        booking_date: str,
        value_date: str | None,
        amount: Decimal,
        currency: str,
        counterparty_name: str,
        counterparty_iban: str | None,
        purpose: str,
        booking_type: str,
        end_to_end: str | None,
    ) -> str:
        """Compute a deterministic transaction_id ('txn_<16-hex>').

        Uses an occurrence index within the current import file so genuinely
        identical transactions on the same day each receive a unique ID while
        re-importing the same file remains fully idempotent.

        Args:
            source: Lowercase source key (e.g. 'sskm', 'dkb', 'adac', 'paypal').
            canonical_account_key: Stable IBAN or account number.
            booking_date: ISO-8601 booking date (YYYY-MM-DD).
            value_date: Optional ISO-8601 value date.
            amount: Signed transaction amount as Decimal.
            currency: 3-letter ISO-4217 currency code.
            counterparty_name: Normalized counterparty name.
            counterparty_iban: Optional normalized counterparty IBAN.
            purpose: Normalized payment purpose text.
            booking_type: Normalized booking type text.
            end_to_end: Optional end-to-end reference.

        Returns:
            Deterministic transaction identifier matching ^txn_[0-9a-f]{16}$.
        """
        amount_cents = int((amount * Decimal(100)).to_integral_value())
        base_parts = [
            source.strip().lower(),
            canonical_account_key.strip().upper(),
            booking_date,
            value_date or "",
            str(amount_cents),
            currency.strip().upper(),
            counterparty_name,
            counterparty_iban or "",
            purpose,
            booking_type,
            end_to_end or "",
        ]
        base_key = self._SEPARATOR.join(base_parts)
        occurrence_index = self._occurrences.get(base_key, 0)
        self._occurrences[base_key] = occurrence_index + 1

        full_key = f"{base_key}{self._SEPARATOR}{occurrence_index}"
        digest = hashlib.sha256(full_key.encode("utf-8")).hexdigest()[:16]
        return f"txn_{digest}"
