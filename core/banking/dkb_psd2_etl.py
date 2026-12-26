"""Idempotent PSD2 / Enable Banking ETL pipeline for Deutsche Kreditbank (DKB)."""

from __future__ import annotations

import hashlib
import json
import logging
import os
import re
import tempfile
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.banking.account_store import AccountStore
from core.banking.enable_banking_client import EnableBankingClient, EnableBankingError
from core.banking.transaction_fingerprint import TransactionFingerprint
from core.banking.transaction_store import TransactionStore
from core.constants import BANK_SYNC_META_FILENAME, BANKING_SUBDIR, SCHEMA_VERSION

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")
DEFAULT_PSD2_LOOKBACK_DAYS = 90


def _collapse_ws(value: Any) -> str:
    if value is None:
        return ""
    return _WHITESPACE_RE.sub(" ", str(value)).strip()


def _normalize_iban(value: Any) -> str | None:
    cleaned = re.sub(r"\s+", "", str(value or "")).upper()
    return cleaned or None


def _optional_text(value: Any) -> str | None:
    cleaned = _collapse_ws(value)
    return cleaned or None


def _normalize_iso_date(value: Any) -> str | None:
    text = _collapse_ws(value)
    if not text:
        return None
    if len(text) >= 10:
        candidate = text[:10]
        try:
            date.fromisoformat(candidate)
            return candidate
        except ValueError:
            return None
    return None


class Psd2Etl:
    """Fetches bank transactions via Enable Banking PSD2 API and loads them idempotently."""

    def __init__(
        self,
        home_dir: Path,
        *,
        bank_id: str = "sskm",
        client: EnableBankingClient | None = None,
    ) -> None:
        self._home_dir = home_dir
        self._client = (
            client
            if client is not None
            else EnableBankingClient(home_dir, bank_id=bank_id)
        )
        self._bank_id = self._client.bank_id
        self._bank_label = self._client.bank_label
        self._account_store = AccountStore(home_dir)
        self._transaction_store = TransactionStore(home_dir)

    @property
    def SOURCE_NAME(self) -> str:
        return self._bank_id

    def run(
        self,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Fetch transactions for all linked DKB accounts and merge into transactions.jsonl."""
        cfg = self._client.load_config()
        status = self._client.get_status()
        if not status["configured"]:
            raise EnableBankingError(
                "Enable Banking ist noch nicht konfiguriert (Application ID und .pem Private Key benötigt)."
            )
        if not status["session_id"] or not status["accounts"]:
            raise EnableBankingError(
                f"Noch kein {self._bank_label}-Konto per PSD2 verbunden. Bitte zuerst „Per PSD2 verbinden“ ausführen."
            )
        if status["consent_expired"]:
            raise EnableBankingError(
                f"Der {self._bank_label} PSD2-Consent ist abgelaufen. Bitte über „Per PSD2 verbinden / erneuern“ neu freigeben."
            )

        effective_date_from = self._validate_optional_date(date_from)
        effective_date_to = self._validate_optional_date(date_to) or date.today().isoformat()
        if effective_date_from is None:
            effective_date_from = (
                date.today() - timedelta(days=DEFAULT_PSD2_LOOKBACK_DAYS)
            ).isoformat()

        normalized_rows: list[dict[str, Any]] = []
        raw_snapshot: list[dict[str, Any]] = []
        warnings: list[str] = []

        for acc in status["accounts"]:
            uid = str(acc.get("uid") or "").strip()
            iban = _normalize_iban(acc.get("iban"))
            account_number = _optional_text(acc.get("account_number")) or (None if iban else uid)
            canonical_key = iban or account_number or uid
            currency = str(acc.get("currency") or "EUR").strip().upper()
            if not uid:
                continue
            raw_txns = self._client.fetch_account_transactions(
                uid,
                date_from=effective_date_from,
                date_to=effective_date_to,
                cfg=cfg,
            )
            raw_snapshot.append(
                {"uid": uid, "iban": iban, "account_number": account_number, "transactions": raw_txns}
            )
            for raw_txn in raw_txns:
                parsed = self._normalize_transaction(
                    raw_txn,
                    account_iban=iban,
                    account_number=account_number,
                    canonical_key=canonical_key,
                    default_currency=currency,
                )
                if parsed is None:
                    warnings.append("Übersprungene PSD2-Buchung ohne gültiges Datum oder Betrag.")
                    continue
                normalized_rows.append(parsed)

        source_sha256 = hashlib.sha256(
            json.dumps(raw_snapshot, sort_keys=True, ensure_ascii=False).encode("utf-8")
        ).hexdigest()
        source_label = f"enable_banking_psd2:{effective_date_from}..{effective_date_to}"

        accounts = self._account_store.load()
        existing_txns = self._transaction_store.load()
        outcome = self._transform_rows(
            parsed_rows=normalized_rows,
            accounts=accounts,
            existing_txns=existing_txns,
            include_pending=include_pending,
            source_file=source_label,
            source_sha256=source_sha256,
        )
        warnings.extend(outcome["warnings"])

        all_txns = existing_txns + outcome["new_txns"]
        synced_at: str | None = None
        if not dry_run:
            if outcome["auto_created_accounts"]:
                self._account_store.save_all(accounts)
            if outcome["new_txns"] or not self._transaction_store.path.exists():
                self._transaction_store.save_all(all_txns)
            synced_at = self._record_sync_meta(
                source_file=source_label,
                inserted=len(outcome["new_txns"]),
                total_rows=len(normalized_rows),
            )

        logger.info(
            "%s PSD2 ETL (%s): total=%d inserted=%d dup=%d pending=%d dry_run=%s",
            self._bank_label,
            source_label,
            len(normalized_rows),
            len(outcome["new_txns"]),
            outcome["skipped_duplicate"],
            outcome["skipped_pending"],
            dry_run,
        )
        return {
            "ok": True,
            "source": self.SOURCE_NAME,
            "input_file": source_label,
            "date_from": effective_date_from,
            "date_to": effective_date_to,
            "dry_run": dry_run,
            "synced_at": synced_at,
            "total_rows": len(normalized_rows),
            "inserted": len(outcome["new_txns"]),
            "skipped_duplicate": outcome["skipped_duplicate"],
            "skipped_pending": outcome["skipped_pending"],
            "total_in_store": len(all_txns),
            "auto_created_accounts": outcome["auto_created_accounts"],
            "warnings": warnings,
        }

    @staticmethod
    def _validate_optional_date(raw_value: str | None) -> str | None:
        cleaned = (raw_value or "").strip()
        if not cleaned:
            return None
        try:
            date.fromisoformat(cleaned)
        except ValueError as exc:
            raise EnableBankingError(
                f"Ungültiges Datum '{cleaned}' (erwartet YYYY-MM-DD)."
            ) from exc
        return cleaned

    def _normalize_transaction(
        self,
        raw: dict[str, Any],
        *,
        account_iban: str | None,
        account_number: str | None = None,
        canonical_key: str | None = None,
        default_currency: str,
    ) -> dict[str, Any] | None:
        """Map an Enable Banking JSON transaction to DkbEtl's normalized row format."""
        booking_date = (
            _normalize_iso_date(raw.get("booking_date") or raw.get("bookingDate"))
            or _normalize_iso_date(raw.get("value_date") or raw.get("valueDate"))
            or _normalize_iso_date(raw.get("transaction_date") or raw.get("transactionDate"))
        )
        if not booking_date:
            return None
        value_date = _normalize_iso_date(raw.get("value_date") or raw.get("valueDate"))

        amount_obj = raw.get("transaction_amount") or raw.get("transactionAmount") or {}
        if not isinstance(amount_obj, dict):
            return None
        raw_amount = amount_obj.get("amount")
        if raw_amount is None:
            return None
        try:
            amount = Decimal(str(raw_amount).replace(",", ".").strip()).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

        cd_ind = _collapse_ws(
            raw.get("credit_debit_indicator") or raw.get("creditDebitIndicator")
        ).upper()
        if cd_ind == "DBIT" and amount > 0:
            amount = -amount
        elif cd_ind == "CRDT" and amount < 0:
            amount = abs(amount)

        currency = _collapse_ws(amount_obj.get("currency") or default_currency).upper() or "EUR"

        raw_status = _collapse_ws(raw.get("status")).upper()
        status = "pending" if raw_status in ("PDNG", "PENDING", "OTHR") else "booked"

        booking_type = "Eingang" if amount >= 0 else "Ausgang"

        debtor = raw.get("debtor") if isinstance(raw.get("debtor"), dict) else {}
        creditor = raw.get("creditor") if isinstance(raw.get("creditor"), dict) else {}
        debtor_name = _collapse_ws(debtor.get("name"))
        creditor_name = _collapse_ws(creditor.get("name"))

        debtor_acc = (
            raw.get("debtor_account")
            if isinstance(raw.get("debtor_account"), dict)
            else raw.get("debtorAccount")
            if isinstance(raw.get("debtorAccount"), dict)
            else {}
        )
        creditor_acc = (
            raw.get("creditor_account")
            if isinstance(raw.get("creditor_account"), dict)
            else raw.get("creditorAccount")
            if isinstance(raw.get("creditorAccount"), dict)
            else {}
        )
        debtor_iban = _normalize_iban(debtor_acc.get("iban"))
        creditor_iban = _normalize_iban(creditor_acc.get("iban"))

        if booking_type == "Eingang":
            counterparty_name = debtor_name or creditor_name
            counterparty_iban = debtor_iban or creditor_iban
        else:
            counterparty_name = creditor_name or debtor_name
            counterparty_iban = creditor_iban or debtor_iban

        remittance = (
            raw.get("remittance_information")
            or raw.get("remittanceInformation")
            or raw.get("remittance_information_unstructured")
            or raw.get("remittanceInformationUnstructured")
        )
        if isinstance(remittance, list):
            purpose = _collapse_ws(" ".join(str(part) for part in remittance if part))
        else:
            purpose = _collapse_ws(remittance)

        end_to_end = _optional_text(
            raw.get("reference_number")
            or raw.get("end_to_end_id")
            or raw.get("endToEndId")
            or raw.get("entry_reference")
            or raw.get("entryReference")
        )
        external_id = _optional_text(
            raw.get("entry_reference")
            or raw.get("entryReference")
            or raw.get("transaction_id")
            or raw.get("transactionId")
        )

        return {
            "account_iban": account_iban,
            "account_number": account_number,
            "canonical_key": canonical_key or account_iban or account_number or "",
            "booking_date": booking_date,
            "value_date": value_date,
            "amount": amount,
            "currency": currency,
            "status": status,
            "booking_type": booking_type,
            "counterparty_name": counterparty_name,
            "counterparty_iban": counterparty_iban,
            "counterparty_bic": None,
            "purpose": purpose,
            "end_to_end": end_to_end,
            "mandate_id": None,
            "creditor_id": None,
            "batch_ref": None,
            "external_id": external_id,
            "raw": raw,
        }

    def _transform_rows(
        self,
        *,
        parsed_rows: list[dict[str, Any]],
        accounts: list[dict[str, Any]],
        existing_txns: list[dict[str, Any]],
        include_pending: bool,
        source_file: str,
        source_sha256: str,
    ) -> dict[str, Any]:
        """Transform normalized PSD2 rows, auto-register accounts and deduplicate."""
        existing_ids = {str(item.get("transaction_id", "")) for item in existing_txns}
        existing_ext_refs: set[str] = set()
        for item in existing_txns:
            raw_obj = item.get("raw")
            if isinstance(raw_obj, dict):
                ext = _optional_text(
                    raw_obj.get("entry_reference")
                    or raw_obj.get("entryReference")
                    or raw_obj.get("transaction_id")
                    or raw_obj.get("transactionId")
                )
                if ext:
                    existing_ext_refs.add(f"{item.get('account_id', '')}:{ext}")

        imported_at = datetime.now().astimezone().isoformat(timespec="seconds")
        fingerprint = TransactionFingerprint()
        new_txns: list[dict[str, Any]] = []
        auto_created_accounts: list[str] = []
        warnings: list[str] = []
        skipped_pending = 0
        skipped_duplicate = 0

        for row in parsed_rows:
            if row["status"] == "pending" and not include_pending:
                skipped_pending += 1
                continue
            account, was_created = self._account_store.find_or_create(
                accounts,
                institution=self.SOURCE_NAME,
                iban=row["account_iban"],
                account_number=row.get("account_number"),
                currency=row["currency"],
            )
            if was_created:
                auto_created_accounts.append(account["id"])
                label_ref = row["account_iban"] or row.get("account_number") or account["id"]
                warnings.append(
                    f"Konto automatisch angelegt: {account['id']} ({label_ref})"
                )

            ext_key = (
                f"{account['id']}:{row['external_id']}" if row.get("external_id") else None
            )
            if ext_key and ext_key in existing_ext_refs:
                skipped_duplicate += 1
                continue

            txn_id = fingerprint.compute(
                source=self.SOURCE_NAME,
                canonical_account_key=row["canonical_key"],
                booking_date=row["booking_date"],
                value_date=row["value_date"],
                amount=row["amount"],
                currency=row["currency"],
                counterparty_name=row["counterparty_name"],
                counterparty_iban=row["counterparty_iban"],
                purpose=row["purpose"],
                booking_type=row["booking_type"],
                end_to_end=row["end_to_end"],
            )
            if txn_id in existing_ids:
                skipped_duplicate += 1
                continue

            existing_ids.add(txn_id)
            if ext_key:
                existing_ext_refs.add(ext_key)

            new_txns.append(
                {
                    "schema_version": SCHEMA_VERSION,
                    "transaction_id": txn_id,
                    "source": self.SOURCE_NAME,
                    "account_id": account["id"],
                    "booking_date": row["booking_date"],
                    "value_date": row["value_date"],
                    "amount": float(row["amount"]),
                    "currency": row["currency"],
                    "status": row["status"],
                    "booking_type": row["booking_type"],
                    "counterparty": {
                        "name": row["counterparty_name"],
                        "iban": row["counterparty_iban"],
                        "bic": row["counterparty_bic"],
                    },
                    "purpose": row["purpose"],
                    "references": {
                        "end_to_end": row["end_to_end"],
                        "mandate_id": row["mandate_id"],
                        "creditor_id": row["creditor_id"],
                        "batch_ref": row["batch_ref"],
                    },
                    "category": None,
                    "import_meta": {
                        "imported_at": imported_at,
                        "source_file": source_file,
                        "source_sha256": source_sha256,
                    },
                    "raw": row["raw"],
                }
            )

        return {
            "new_txns": new_txns,
            "auto_created_accounts": auto_created_accounts,
            "warnings": warnings,
            "skipped_pending": skipped_pending,
            "skipped_duplicate": skipped_duplicate,
        }

    def _record_sync_meta(self, *, source_file: str, inserted: int, total_rows: int) -> str:
        """Persist the latest successful DKB sync timestamp atomically to sync_meta.json."""
        meta_dir = self._home_dir / BANKING_SUBDIR
        meta_dir.mkdir(parents=True, exist_ok=True)
        meta_path = meta_dir / BANK_SYNC_META_FILENAME
        payload: dict[str, Any] = {"schema_version": SCHEMA_VERSION, "institutions": {}}
        if meta_path.exists():
            try:
                existing = json.loads(meta_path.read_text(encoding="utf-8"))
                if isinstance(existing, dict) and isinstance(existing.get("institutions"), dict):
                    payload["institutions"] = dict(existing["institutions"])
            except (OSError, json.JSONDecodeError):
                pass
        now_iso = datetime.now(UTC).isoformat()
        payload["institutions"][self.SOURCE_NAME] = {
            "last_sync_at": now_iso,
            "source_file": source_file,
            "inserted": inserted,
            "total_rows": total_rows,
        }
        content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(dir=str(meta_dir), prefix=".sync_meta_", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
            os.replace(tmp_name, meta_path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return now_iso


class SskmPsd2Etl(Psd2Etl):
    """Enable Banking PSD2 ETL pipeline for Stadtsparkasse München (SSKM)."""

    def __init__(self, home_dir: Path, *, client: EnableBankingClient | None = None) -> None:
        super().__init__(home_dir, bank_id="sskm", client=client)


class DkbPsd2Etl(Psd2Etl):
    """Enable Banking PSD2 ETL pipeline for Deutsche Kreditbank (DKB)."""

    def __init__(self, home_dir: Path, *, client: EnableBankingClient | None = None) -> None:
        super().__init__(home_dir, bank_id="dkb", client=client)


class PaypalPsd2Etl(Psd2Etl):
    """Enable Banking PSD2 ETL pipeline for PayPal."""

    def __init__(self, home_dir: Path, *, client: EnableBankingClient | None = None) -> None:
        super().__init__(home_dir, bank_id="paypal", client=client)
