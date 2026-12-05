"""Persistent JSON registry for bank, credit card and payment accounts."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from core.constants import (
    ACCOUNT_ID_PATTERN,
    ACCOUNTS_FILENAME,
    BANKING_SUBDIR,
    CURRENCY_PATTERN,
    INSTITUTION_DEFAULT_ACCOUNT_TYPE,
    SCHEMA_VERSION,
    VALID_ACCOUNT_TYPES,
)

logger = logging.getLogger(__name__)


class AccountStore:
    """Manages reading, matching and atomic persistence of accounts.json."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the account store for a given project root.

        Args:
            home_dir: Resolved HOME_OFFICE_HOME directory.
        """
        self._path = home_dir / BANKING_SUBDIR / ACCOUNTS_FILENAME

    @property
    def path(self) -> Path:
        """Return the absolute path to accounts.json."""
        return self._path

    def load(self) -> list[dict[str, Any]]:
        """Load all accounts from accounts.json.

        Returns:
            List of account dicts (empty list if file does not yet exist).

        Raises:
            ValueError: If accounts.json is invalid JSON or has invalid structure.
        """
        if not self._path.exists():
            logger.debug("Account file does not exist yet: %s", self._path)
            return []
        try:
            payload = json.loads(self._path.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ValueError(f"Ungültiges JSON in {self._path.name}: {exc}") from exc
        if not isinstance(payload, dict) or not isinstance(payload.get("accounts"), list):
            raise TypeError(f"Ungültige Struktur in {self._path.name}: 'accounts' fehlt")
        logger.debug("Loaded %d accounts from %s", len(payload["accounts"]), self._path)
        return list(payload["accounts"])

    def save_all(self, accounts: list[dict[str, Any]]) -> None:
        """Atomically persist the full account list to accounts.json.

        Args:
            accounts: Account dicts to store.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        sorted_accounts = sorted(accounts, key=lambda item: str(item.get("id", "")))
        payload = {"schema_version": SCHEMA_VERSION, "accounts": sorted_accounts}
        content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        self._atomic_write(content)
        logger.info("Saved %d accounts to %s", len(sorted_accounts), self._path)

    def find_or_create(
        self,
        accounts: list[dict[str, Any]],
        institution: str,
        iban: str | None = None,
        account_number: str | None = None,
        currency: str = "EUR",
    ) -> tuple[dict[str, Any], bool]:
        """Find an existing account by (institution, iban/account_number) or create one.

        Args:
            accounts: Mutable list of loaded accounts (updated in place if created).
            institution: Lowercase institution key (e.g. 'sskm').
            iban: Optional normalized IBAN.
            account_number: Optional account number (for non-IBAN sources).
            currency: ISO-4217 currency code.

        Returns:
            Tuple of (account_dict, was_created).
        """
        inst = institution.strip().lower()
        norm_iban = self._normalize_identifier(iban)
        norm_number = self._normalize_identifier(account_number)

        for entry in accounts:
            if str(entry.get("institution", "")).lower() != inst:
                continue
            if norm_iban and self._normalize_identifier(entry.get("iban")) == norm_iban:
                return entry, False
            if (
                not norm_iban
                and norm_number
                and self._normalize_identifier(entry.get("account_number")) == norm_number
            ):
                return entry, False

        account = self._build_auto_account(inst, norm_iban, norm_number, currency)
        accounts.append(account)
        logger.info("Auto-registered account %s for institution %s", account["id"], inst)
        return account, True

    def upsert(self, account_input: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Validate and insert or update a single account in accounts.json.

        Args:
            account_input: Account fields provided by the caller.

        Returns:
            Tuple of (saved_account, was_created).

        Raises:
            ValueError: If validation fails.
        """
        validated = self._validate_account_input(account_input)
        accounts = self.load()
        for index, existing in enumerate(accounts):
            if existing.get("id") == validated["id"]:
                accounts[index] = validated
                self.save_all(accounts)
                return validated, False
        accounts.append(validated)
        self.save_all(accounts)
        return validated, True

    def _build_auto_account(
        self,
        institution: str,
        iban: str | None,
        account_number: str | None,
        currency: str,
    ) -> dict[str, Any]:
        """Create a normalized auto-registered account dictionary."""
        raw_key = iban or account_number or "unknown"
        slug_suffix = re.sub(r"[^a-z0-9]+", "-", raw_key.lower()).strip("-") or "unknown"
        account_id = f"{institution}-{slug_suffix}"
        masked = self._mask_identifier(raw_key)
        default_type = INSTITUTION_DEFAULT_ACCOUNT_TYPE.get(institution, "checking")
        return {
            "id": account_id,
            "name": f"{institution.upper()} Konto ({masked})",
            "institution": institution,
            "account_type": default_type,
            "iban": iban,
            "account_number": account_number,
            "currency": currency.strip().upper() or "EUR",
            "auto_created": True,
        }

    def _validate_account_input(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize an account payload for ACCOUNT_SAVE."""
        if not isinstance(raw, dict):
            raise TypeError("Konto muss ein JSON-Objekt sein")
        account_id = str(raw.get("id", "")).strip()
        if not ACCOUNT_ID_PATTERN.match(account_id):
            raise ValueError(f"Ungültige Konto-ID (kebab-case erwartet): {account_id!r}")
        name = str(raw.get("name", "")).strip()
        if not name:
            raise ValueError("Kontoname darf nicht leer sein")
        institution = str(raw.get("institution", "")).strip().lower()
        if not ACCOUNT_ID_PATTERN.match(institution):
            raise ValueError(f"Ungültiges Institut: {institution!r}")
        account_type = str(raw.get("account_type", "")).strip()
        if account_type not in VALID_ACCOUNT_TYPES:
            raise ValueError(f"Ungültiger Kontotyp: {account_type!r}")
        currency = str(raw.get("currency") or "EUR").strip().upper()
        if not CURRENCY_PATTERN.match(currency):
            raise ValueError(f"Ungültige Währung: {currency!r}")
        return {
            "id": account_id,
            "name": name,
            "institution": institution,
            "account_type": account_type,
            "iban": self._normalize_identifier(raw.get("iban")),
            "account_number": self._normalize_identifier(raw.get("account_number")),
            "currency": currency,
            "auto_created": False,
        }

    def _atomic_write(self, content: str) -> None:
        """Write text atomically via a temporary file in the same directory."""
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self._path.parent),
            prefix=".accounts_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            os.replace(tmp_name, self._path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise

    @staticmethod
    def _normalize_identifier(value: Any) -> str | None:
        """Normalize an IBAN or account number by removing spaces and uppercasing."""
        if value is None:
            return None
        cleaned = re.sub(r"\s+", "", str(value)).upper()
        return cleaned or None

    @staticmethod
    def _mask_identifier(value: str) -> str:
        """Format a short masked label for auto-created account display names."""
        if len(value) <= 8:
            return value
        return f"{value[:4]}...{value[-4:]}"
