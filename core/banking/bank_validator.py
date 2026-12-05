"""Schema, reference, uniqueness and ordering validator for banking data."""

from __future__ import annotations

import json
import logging
from datetime import date
from pathlib import Path
from typing import Any

from core.constants import (
    ACCOUNT_ID_PATTERN,
    ACCOUNTS_FILENAME,
    BANKING_SUBDIR,
    CURRENCY_PATTERN,
    ISO_DATE_PATTERN,
    SCHEMA_VERSION,
    TRANSACTION_ID_PATTERN,
    TRANSACTION_REQUIRED_FIELDS,
    TRANSACTIONS_FILENAME,
    VALID_ACCOUNT_TYPES,
    VALID_TRANSACTION_STATUSES,
)

logger = logging.getLogger(__name__)


class BankValidator:
    """Validates data/banken/accounts.json and data/banken/transactions.jsonl."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the validator for a given project root.

        Args:
            home_dir: Resolved HOME_OFFICE_HOME directory.
        """
        banking_dir = home_dir / BANKING_SUBDIR
        self._accounts_path = banking_dir / ACCOUNTS_FILENAME
        self._transactions_path = banking_dir / TRANSACTIONS_FILENAME

    def validate(self) -> dict[str, Any]:
        """Run all validation checks across accounts.json and transactions.jsonl.

        Returns:
            Dictionary with keys: ok, errors, warnings, counts.
        """
        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []

        account_ids = self._validate_accounts(errors)
        txn_counts = self._validate_transactions(account_ids, errors, warnings)

        counts = {
            "accounts": len(account_ids),
            "transactions": txn_counts["total"],
            "booked": txn_counts["booked"],
            "pending": txn_counts["pending"],
        }
        logger.debug("Validation complete: errors=%d warnings=%d", len(errors), len(warnings))
        return {
            "ok": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "counts": counts,
        }

    def _validate_accounts(self, errors: list[dict[str, str]]) -> set[str]:
        """Validate accounts.json and return the set of valid account IDs."""
        if not self._accounts_path.exists():
            return set()
        try:
            payload = json.loads(self._accounts_path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            errors.append({"where": ACCOUNTS_FILENAME, "message": f"Kein gültiges JSON: {exc}"})
            return set()

        if not isinstance(payload, dict):
            errors.append({"where": ACCOUNTS_FILENAME, "message": "Wurzel muss ein Objekt sein"})
            return set()
        if payload.get("schema_version") != SCHEMA_VERSION:
            errors.append({
                "where": ACCOUNTS_FILENAME,
                "message": f"Ungültige schema_version: {payload.get('schema_version')!r}",
            })
        accounts = payload.get("accounts")
        if not isinstance(accounts, list):
            errors.append({"where": ACCOUNTS_FILENAME, "message": "'accounts' muss eine Liste sein"})
            return set()

        seen_ids: set[str] = set()
        for idx, item in enumerate(accounts):
            where = f"{ACCOUNTS_FILENAME}[{idx}]"
            if not isinstance(item, dict):
                errors.append({"where": where, "message": "Konto muss ein Objekt sein"})
                continue
            acc_id = str(item.get("id", ""))
            if not ACCOUNT_ID_PATTERN.match(acc_id):
                errors.append({"where": where, "message": f"Ungültige Konto-ID: {acc_id!r}"})
            elif acc_id in seen_ids:
                errors.append({"where": where, "message": f"Doppelte Konto-ID: {acc_id}"})
            else:
                seen_ids.add(acc_id)

            acc_type = item.get("account_type")
            if acc_type not in VALID_ACCOUNT_TYPES:
                errors.append({"where": where, "message": f"Ungültiger Kontotyp: {acc_type!r}"})

            currency = str(item.get("currency", ""))
            if not CURRENCY_PATTERN.match(currency):
                errors.append({"where": where, "message": f"Ungültige Währung: {currency!r}"})
        return seen_ids

    def _validate_transactions(
        self,
        account_ids: set[str],
        errors: list[dict[str, str]],
        warnings: list[dict[str, str]],
    ) -> dict[str, int]:
        """Validate transactions.jsonl line by line."""
        counts = {"total": 0, "booked": 0, "pending": 0}
        if not self._transactions_path.exists():
            return counts

        seen_txn_ids: set[str] = set()
        prev_sort_key: tuple[str, str] | None = None
        unsorted_reported = False

        raw_text = self._transactions_path.read_text(encoding="utf-8")
        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            where = f"{TRANSACTIONS_FILENAME}:{line_no}"
            try:
                txn = json.loads(stripped)
            except json.JSONDecodeError as exc:
                errors.append({"where": where, "message": f"Kein gültiges JSON: {exc}"})
                continue
            if not isinstance(txn, dict):
                errors.append({"where": where, "message": "Zeile muss ein JSON-Objekt sein"})
                continue

            counts["total"] += 1
            status = txn.get("status")
            if status == "booked":
                counts["booked"] += 1
            elif status == "pending":
                counts["pending"] += 1

            self._validate_transaction_record(txn, where, account_ids, seen_txn_ids, errors)

            sort_key = (str(txn.get("booking_date", "")), str(txn.get("transaction_id", "")))
            if prev_sort_key is not None and sort_key < prev_sort_key and not unsorted_reported:
                warnings.append({"where": where, "message": "Transaktionen nicht sortiert"})
                unsorted_reported = True
            prev_sort_key = sort_key

        return counts

    def _validate_transaction_record(
        self,
        txn: dict[str, Any],
        where: str,
        account_ids: set[str],
        seen_txn_ids: set[str],
        errors: list[dict[str, str]],
    ) -> None:
        """Validate all schema and reference constraints of one transaction."""
        missing = [field for field in TRANSACTION_REQUIRED_FIELDS if field not in txn]
        if missing:
            errors.append({"where": where, "message": f"Pflichtfelder fehlen: {', '.join(missing)}"})
            return

        txn_id = str(txn["transaction_id"])
        if not TRANSACTION_ID_PATTERN.match(txn_id):
            errors.append({"where": where, "message": f"Ungültige transaction_id: {txn_id!r}"})
        elif txn_id in seen_txn_ids:
            errors.append({"where": where, "message": f"Doppelte transaction_id: {txn_id}"})
        else:
            seen_txn_ids.add(txn_id)

        account_id = str(txn["account_id"])
        if account_id not in account_ids:
            errors.append({"where": where, "message": f"Unbekannte account_id: {account_id}"})

        if not self._is_valid_iso_date(txn["booking_date"]):
            errors.append({"where": where, "message": f"Ungültiges booking_date: {txn['booking_date']!r}"})
        if txn["value_date"] is not None and not self._is_valid_iso_date(txn["value_date"]):
            errors.append({"where": where, "message": f"Ungültiges value_date: {txn['value_date']!r}"})

        amount = txn["amount"]
        if isinstance(amount, bool) or not isinstance(amount, (int, float)):
            errors.append({"where": where, "message": f"Ungültiger Betrag: {amount!r}"})

        currency = str(txn["currency"])
        if not CURRENCY_PATTERN.match(currency):
            errors.append({"where": where, "message": f"Ungültige Währung: {currency!r}"})

        if txn["status"] not in VALID_TRANSACTION_STATUSES:
            errors.append({"where": where, "message": f"Ungültiger Status: {txn['status']!r}"})

    @staticmethod
    def _is_valid_iso_date(value: Any) -> bool:
        """Check whether value is a valid YYYY-MM-DD calendar date."""
        if not isinstance(value, str) or not ISO_DATE_PATTERN.match(value):
            return False
        try:
            date.fromisoformat(value)
            return True
        except ValueError:
            return False
