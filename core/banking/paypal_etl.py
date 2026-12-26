"""Idempotent CSV ETL pipeline for PayPal transaction exports."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.banking.account_store import AccountStore
from core.banking.paypal_csv_parser import PaypalCsvParser
from core.banking.transaction_fingerprint import TransactionFingerprint
from core.banking.transaction_store import TransactionStore
from core.constants import BANK_SYNC_META_FILENAME, BANKING_SUBDIR, SCHEMA_VERSION

logger = logging.getLogger(__name__)


class PaypalEtl:
    """Extracts PayPal CSV rows, transforms them to unified records and loads them."""

    SOURCE_NAME = "paypal"

    def __init__(self, home_dir: Path) -> None:
        self._home_dir = home_dir
        self._parser = PaypalCsvParser()
        self._account_store = AccountStore(home_dir)
        self._transaction_store = TransactionStore(home_dir)

    def run(
        self,
        *,
        input_path: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Execute the PayPal CSV ETL pipeline."""
        csv_path = self._resolve_input_path(input_path)
        parsed_rows, source_sha256 = self._parser.parse_file(csv_path)

        accounts = self._account_store.load()
        existing_txns = self._transaction_store.load()
        outcome = self._transform_rows(
            parsed_rows=parsed_rows,
            accounts=accounts,
            existing_txns=existing_txns,
            include_pending=include_pending,
            source_file=csv_path.name,
            source_sha256=source_sha256,
        )

        all_txns = existing_txns + outcome["new_txns"]
        synced_at: str | None = None
        if not dry_run:
            if outcome["auto_created_accounts"]:
                self._account_store.save_all(accounts)
            if outcome["new_txns"] or not self._transaction_store.path.exists():
                self._transaction_store.save_all(all_txns)
            synced_at = self._record_sync_meta(
                source_file=csv_path.name,
                inserted=len(outcome["new_txns"]),
                total_rows=len(parsed_rows),
            )

        logger.info(
            "PayPal ETL (%s): total=%d inserted=%d dup=%d pending=%d dry_run=%s",
            csv_path.name,
            len(parsed_rows),
            len(outcome["new_txns"]),
            outcome["skipped_duplicate"],
            outcome["skipped_pending"],
            dry_run,
        )
        return {
            "ok": True,
            "source": self.SOURCE_NAME,
            "input_file": str(csv_path),
            "dry_run": dry_run,
            "synced_at": synced_at,
            "total_rows": len(parsed_rows),
            "inserted": len(outcome["new_txns"]),
            "skipped_duplicate": outcome["skipped_duplicate"],
            "skipped_pending": outcome["skipped_pending"],
            "total_in_store": len(all_txns),
            "auto_created_accounts": outcome["auto_created_accounts"],
            "warnings": outcome["warnings"],
        }

    def _resolve_input_path(self, input_path: str | None) -> Path:
        if input_path:
            candidate = Path(input_path).expanduser()
            if not candidate.is_absolute():
                candidate = self._home_dir / candidate
            resolved = candidate.resolve()
            if not resolved.exists():
                raise FileNotFoundError(f"PayPal-CSV nicht gefunden: {resolved}")
            return resolved

        data_dir = self._home_dir / "data"
        matches = sorted(
            data_dir.glob("*paypal*.csv"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        if not matches:
            raise FileNotFoundError(
                f"Keine PayPal-CSV in {data_dir} gefunden. Bitte eine CSV hochladen oder aus Downloads importieren."
            )
        return matches[0].resolve()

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
        existing_ids = {str(item.get("transaction_id", "")) for item in existing_txns}
        existing_ext_refs: set[str] = set()
        for item in existing_txns:
            if item.get("source") != self.SOURCE_NAME:
                continue
            refs = item.get("references") if isinstance(item.get("references"), dict) else {}
            e2e = refs.get("end_to_end")
            if e2e:
                existing_ext_refs.add(f"{item.get('account_id', '')}:{e2e}")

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
                iban=None,
                account_number=row["account_number"],
                currency=row["currency"],
            )
            if was_created:
                account["account_type"] = "payment_service"
                account["name"] = f"PayPal ({row['currency']})"
                auto_created_accounts.append(account["id"])
                warnings.append(
                    f"Konto automatisch angelegt: {account['id']} ({account['name']})"
                )

            ext_key = (
                f"{account['id']}:{row['external_id']}" if row.get("external_id") else None
            )
            if ext_key and ext_key in existing_ext_refs:
                skipped_duplicate += 1
                continue

            txn_id = fingerprint.compute(
                source=self.SOURCE_NAME,
                canonical_account_key=row["account_number"],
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
