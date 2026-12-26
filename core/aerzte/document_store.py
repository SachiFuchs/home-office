"""Atomic JSONL & config store for Aerzte/medical document metadata in data/aerzte/."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.constants import (
    AERZTE_SUBDIR,
    CURRENCY_PATTERN,
    DOCS_CONFIG_FILENAME,
    DOCUMENTS_FILENAME,
    ISO_DATE_PATTERN,
    SCHEMA_VERSION,
    VALID_BILLING_STATUSES,
    VALID_DATE_PRECISIONS,
    VALID_DOC_TYPES,
    VALID_PAYMENT_STATUSES,
    resolve_default_aerzte_root,
)

logger = logging.getLogger(__name__)


class DocumentStore:
    """Reads and atomically writes data/aerzte/config.json and data/aerzte/documents.jsonl."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the store under `<home_dir>/data/aerzte/`."""
        self._dir = home_dir / AERZTE_SUBDIR
        self._config_path = self._dir / DOCS_CONFIG_FILENAME
        self._docs_path = self._dir / DOCUMENTS_FILENAME

    @property
    def config_path(self) -> Path:
        """Return path to data/aerzte/config.json."""
        return self._config_path

    @property
    def documents_path(self) -> Path:
        """Return path to data/aerzte/documents.jsonl."""
        return self._docs_path

    def load_config(self) -> dict[str, Any]:
        """Load configured read-only source_root (or default if config.json does not exist)."""
        source_root = resolve_default_aerzte_root()
        if self._config_path.exists():
            try:
                raw = json.loads(self._config_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict) and isinstance(raw.get("source_root"), str) and raw["source_root"].strip():
                    source_root = raw["source_root"].strip()
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Konnte %s nicht lesen: %s", self._config_path, exc)
        root_path = Path(source_root)
        return {"source_root": source_root, "exists": root_path.exists() and root_path.is_dir()}

    def save_config(self, source_root: str) -> dict[str, Any]:
        """Persist source_root atomically to data/aerzte/config.json."""
        cleaned = source_root.strip()
        if not cleaned:
            raise ValueError("Feld 'source_root' darf nicht leer sein")
        payload = {"schema_version": SCHEMA_VERSION, "source_root": cleaned}
        self._write_atomic(self._config_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        root_path = Path(cleaned)
        return {"ok": True, "source_root": cleaned, "exists": root_path.exists() and root_path.is_dir()}

    def load(self) -> list[dict[str, Any]]:
        """Load all document metadata records from data/aerzte/documents.jsonl."""
        if not self._docs_path.exists():
            return []
        docs: list[dict[str, Any]] = []
        with self._docs_path.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    item = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Ungültiges JSON in documents.jsonl Zeile {line_no}: {exc}") from exc
                if not isinstance(item, dict):
                    raise TypeError(f"Zeile {line_no} in documents.jsonl ist kein Objekt")
                docs.append(item)
        return docs

    def save_all(self, documents: list[dict[str, Any]]) -> None:
        """Sort deterministically by (doc_date, doc_id) and write documents.jsonl atomically."""
        ordered = sorted(documents, key=lambda d: (str(d.get("doc_date") or ""), str(d.get("doc_id") or "")))
        lines = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in ordered]
        self._write_atomic(self._docs_path, ("\n".join(lines) + "\n") if lines else "")
        logger.info("Gespeichert: %d Dokumente in %s", len(ordered), self._docs_path)

    def get(self, doc_id: str) -> dict[str, Any] | None:
        """Return a single document record by doc_id, or None if not found."""
        return next((doc for doc in self.load() if doc.get("doc_id") == doc_id), None)

    def update(self, doc_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist editable metadata fields for an existing document."""
        docs = self.load()
        target = next((doc for doc in docs if doc.get("doc_id") == doc_id), None)
        if target is None:
            raise FileNotFoundError(f"Dokument nicht gefunden: {doc_id}")
        self._apply_changes(target, changes)
        target["updated_at"] = datetime.now(UTC).isoformat()
        self.save_all(docs)
        return target

    def _apply_changes(self, target: dict[str, Any], changes: dict[str, Any]) -> None:
        """Validate and apply editable fields onto a document dict in-place."""
        if "doc_type" in changes:
            val = changes["doc_type"]
            if val is not None and val != "" and val not in VALID_DOC_TYPES:
                raise ValueError(f"Ungültiger doc_type: {val}")
            target["doc_type"] = val or None
        if "doc_subtype" in changes:
            target["doc_subtype"] = self._clean_str(changes["doc_subtype"])
        if "doc_date" in changes:
            target["doc_date"] = self._clean_date(changes["doc_date"], "doc_date")
        if "date_precision" in changes:
            prec = changes["date_precision"] or "unknown"
            if prec not in VALID_DATE_PRECISIONS:
                raise ValueError(f"Ungültige date_precision: {prec}")
            target["date_precision"] = prec
        for key in ("title", "recipient", "notes", "billing_reference"):
            if key in changes:
                target[key] = self._clean_str(changes[key])
        if "needs_review" in changes:
            target["needs_review"] = bool(changes["needs_review"])
        if "issuer" in changes:
            target["issuer"] = self._normalize_issuer(changes["issuer"], target.get("issuer"))
        if "invoice" in changes:
            target["invoice"] = self._normalize_invoice(changes["invoice"], target.get("invoice"))
        if "billing_status" in changes:
            bstat = self._clean_str(changes["billing_status"])
            if bstat is not None:
                bstat = bstat.lower()
                if bstat not in VALID_BILLING_STATUSES:
                    raise ValueError(f"Ungültiger billing_status: {bstat}")
            target["billing_status"] = bstat

    def _normalize_issuer(self, raw: Any, existing: Any = None) -> dict[str, Any] | None:
        """Normalize issuer object or string into structured doctor/bank dict or None."""
        if raw is None:
            return None
        base = dict(existing) if isinstance(existing, dict) else {}
        if isinstance(raw, str):
            cleaned = self._clean_str(raw)
            return {**base, "name": cleaned} if cleaned else None
        if not isinstance(raw, dict):
            raise TypeError("'issuer' muss ein Objekt oder String sein")
        name = self._clean_str(raw.get("name", base.get("name")))
        iban_raw = self._clean_str(raw.get("iban", base.get("iban")))
        iban = "".join(iban_raw.split()).upper() if iban_raw else None
        bic_raw = self._clean_str(raw.get("bic", base.get("bic")))
        bic = "".join(bic_raw.split()).upper() if bic_raw else None
        if not name and not iban:
            return None
        return {
            "name": name, "specialty": self._clean_str(raw.get("specialty", base.get("specialty"))),
            "address": self._clean_str(raw.get("address", base.get("address"))), "iban": iban, "bic": bic,
            "bank_name": self._clean_str(raw.get("bank_name", base.get("bank_name"))),
            "account_holder": self._clean_str(raw.get("account_holder", base.get("account_holder"))),
            "billing_service": self._clean_str(raw.get("billing_service", base.get("billing_service"))),
        }

    def _normalize_invoice(self, raw: Any, existing: Any) -> dict[str, Any] | None:
        """Normalize invoice details dict while preserving extracted positions, diagnoses & rules."""
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise TypeError("'invoice' muss ein Objekt sein")
        base = dict(existing) if isinstance(existing, dict) else {}
        amount_float = self._clean_money(raw.get("amount_total", base.get("amount_total")), "Rechnungsbetrag")
        currency = str(raw.get("currency") or base.get("currency") or "EUR").strip().upper()
        if not CURRENCY_PATTERN.match(currency):
            raise ValueError(f"Ungültige Währung: {currency}")
        pay_status = str(raw.get("payment_status") or base.get("payment_status") or "unknown").strip().lower()
        if pay_status not in VALID_PAYMENT_STATUSES:
            raise ValueError(f"Ungültiger payment_status: {pay_status}")

        pat_no = self._clean_str(raw.get("patient_number", raw.get("customer_number", base.get("patient_number", base.get("customer_number")))))
        diagnosis = self._clean_str(raw.get("diagnosis", base.get("diagnosis")))
        diagnoses_raw = raw.get("diagnoses", base.get("diagnoses"))
        diagnoses = [str(d).strip() for d in diagnoses_raw if str(d).strip()] if isinstance(diagnoses_raw, list) else ([p.strip() for p in diagnosis.split(";") if p.strip()] if diagnosis else [])
        positions = raw.get("positions", base.get("positions"))
        rule_flags = raw.get("rule_flags", base.get("rule_flags"))

        return {
            "format_version": self._clean_str(raw.get("format_version", base.get("format_version"))),
            "invoice_number": self._clean_str(raw.get("invoice_number", base.get("invoice_number"))),
            "patient_number": pat_no, "customer_number": pat_no,
            "invoice_date": self._clean_date(raw.get("invoice_date", base.get("invoice_date")), "invoice_date"),
            "due_date": self._clean_date(raw.get("due_date", base.get("due_date")), "due_date"),
            "treatment_date_from": self._clean_date(raw.get("treatment_date_from", base.get("treatment_date_from")), "treatment_date_from"),
            "treatment_date_to": self._clean_date(raw.get("treatment_date_to", base.get("treatment_date_to")), "treatment_date_to"),
            "amount_total": amount_float,
            "subtotal_honorarium": self._clean_money(raw.get("subtotal_honorarium", base.get("subtotal_honorarium")), "Zwischensumme Honorar"),
            "material_costs": self._clean_money(raw.get("material_costs", base.get("material_costs")), "Materialkosten"),
            "positions_sum": self._clean_money(raw.get("positions_sum", base.get("positions_sum")), "Positionssumme"),
            "currency": currency, "payment_status": pay_status,
            "is_reminder": bool(raw.get("is_reminder", base.get("is_reminder", False))),
            "is_copy": bool(raw.get("is_copy", base.get("is_copy", False))),
            "diagnosis": diagnosis, "diagnoses": diagnoses,
            "ordered_by": self._clean_str(raw.get("ordered_by", base.get("ordered_by"))),
            "positions": positions if isinstance(positions, list) else [],
            "reconciled": raw.get("reconciled", base.get("reconciled")),
            "rule_flags": rule_flags if isinstance(rule_flags, list) else [],
            "transaction_id": self._clean_str(raw.get("transaction_id", base.get("transaction_id"))),
        }

    @staticmethod
    def _clean_money(value: Any, label: str) -> float | None:
        """Validate optional monetary value via Decimal and return rounded float."""
        if value is None or value == "":
            return None
        try:
            return float(Decimal(str(value).replace(",", ".")).quantize(Decimal("0.01")))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"Ungültiger Wert für {label}: {value}") from exc

    @staticmethod
    def _clean_str(value: Any) -> str | None:
        """Strip string values and convert blanks to None."""
        if value is None:
            return None
        text = str(value).strip()
        return text or None

    @staticmethod
    def _clean_date(value: Any, field: str) -> str | None:
        """Validate ISO YYYY-MM-DD date string or None."""
        if value is None or str(value).strip() == "":
            return None
        text = str(value).strip()
        if not ISO_DATE_PATTERN.match(text):
            raise ValueError(f"Ungültiges Datum in '{field}' (erwartet YYYY-MM-DD): {text}")
        return text

    def _write_atomic(self, target: Path, content: str) -> None:
        """Write UTF-8 text atomically using a temporary file and os.replace."""
        self._dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self._dir), prefix=f".{target.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
