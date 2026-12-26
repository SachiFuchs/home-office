"""Schema and read-only path-link validator for data/aerzte/documents.jsonl."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from core.aerzte.document_store import DocumentStore
from core.constants import (
    DOCUMENT_ID_PATTERN,
    ISO_DATE_PATTERN,
    SCHEMA_VERSION,
    VALID_BILLING_STATUSES,
    VALID_DOC_TYPES,
    VALID_PAYMENT_STATUSES,
)

logger = logging.getLogger(__name__)


class DocumentValidator:
    """Validates schema, unique IDs, invoice values and source_path links."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize validator bound to `<home_dir>`."""
        self._store = DocumentStore(home_dir)

    def validate(self) -> dict[str, Any]:
        """Validate data/aerzte/documents.jsonl and return structured errors/warnings/counts."""
        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        docs_path = self._store.documents_path

        if not docs_path.exists():
            return {
                "ok": True,
                "errors": errors,
                "warnings": warnings,
                "counts": {"documents": 0, "open_invoices": 0},
            }

        seen_ids: set[str] = set()
        doc_count = 0
        open_invoices = 0

        with docs_path.open("r", encoding="utf-8") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                where = f"documents.jsonl:{line_no}"
                try:
                    rec = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    errors.append({"where": where, "message": f"Ungültiges JSON: {exc}"})
                    continue

                if not isinstance(rec, dict):
                    errors.append({"where": where, "message": "Zeile ist kein JSON-Objekt"})
                    continue

                doc_count += 1
                self._validate_record(rec, where, seen_ids, errors, warnings)
                inv = rec.get("invoice")
                if isinstance(inv, dict) and inv.get("payment_status") == "open":
                    open_invoices += 1

        return {
            "ok": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "counts": {"documents": doc_count, "open_invoices": open_invoices},
        }

    @staticmethod
    def _validate_record(
        rec: dict[str, Any],
        where: str,
        seen_ids: set[str],
        errors: list[dict[str, str]],
        warnings: list[dict[str, str]],
    ) -> None:
        """Validate a single document metadata dict."""
        if rec.get("schema_version") != SCHEMA_VERSION:
            errors.append({"where": where, "message": f"Ungültige schema_version: {rec.get('schema_version')}"})

        doc_id = rec.get("doc_id")
        if not isinstance(doc_id, str) or not DOCUMENT_ID_PATTERN.match(doc_id):
            errors.append({"where": where, "message": f"Ungültige doc_id: {doc_id}"})
        elif doc_id in seen_ids:
            errors.append({"where": where, "message": f"Doppelte doc_id: {doc_id}"})
        else:
            seen_ids.add(doc_id)

        doc_type = rec.get("doc_type")
        if doc_type is not None and doc_type not in VALID_DOC_TYPES:
            errors.append({"where": where, "message": f"Ungültiger doc_type: {doc_type}"})

        doc_date = rec.get("doc_date")
        if doc_date is not None and (not isinstance(doc_date, str) or not ISO_DATE_PATTERN.match(doc_date)):
            errors.append({"where": where, "message": f"Ungültiges doc_date: {doc_date}"})

        billing_status = rec.get("billing_status")
        if billing_status is not None and billing_status not in VALID_BILLING_STATUSES:
            errors.append({"where": where, "message": f"Ungültiger billing_status: {billing_status}"})

        inv = rec.get("invoice")
        if inv is not None:
            if not isinstance(inv, dict):
                errors.append({"where": where, "message": "Feld 'invoice' muss ein Objekt sein"})
            else:
                pay_status = inv.get("payment_status", "unknown")
                if pay_status not in VALID_PAYMENT_STATUSES:
                    errors.append({"where": where, "message": f"Ungültiger payment_status: {pay_status}"})
                amount = inv.get("amount_total")
                if amount is not None and not isinstance(amount, (int, float)):
                    errors.append({"where": where, "message": f"Ungültiger amount_total: {amount}"})
                for date_key in ("invoice_date", "due_date"):
                    dval = inv.get(date_key)
                    if dval is not None and (not isinstance(dval, str) or not ISO_DATE_PATTERN.match(dval)):
                        errors.append({"where": where, "message": f"Ungültiges {date_key}: {dval}"})
                positions = inv.get("positions")
                if positions is not None:
                    if not isinstance(positions, list):
                        errors.append({"where": where, "message": "Feld 'invoice.positions' muss eine Liste sein"})
                    else:
                        for idx, pos in enumerate(positions):
                            if not isinstance(pos, dict):
                                errors.append({"where": where, "message": f"Position #{idx + 1} ist kein Objekt"})
                            elif pos.get("amount") is not None and not isinstance(pos.get("amount"), (int, float)):
                                errors.append({"where": where, "message": f"Ungültiger Positionsbetrag #{idx + 1}: {pos.get('amount')}"})

        source_path = rec.get("source_path")
        if not isinstance(source_path, str) or not source_path.strip():
            errors.append({"where": where, "message": "Feld 'source_path' fehlt"})
        elif not Path(source_path).is_file():
            warnings.append({"where": where, "message": f"Originaldatei nicht gefunden: {source_path}"})
