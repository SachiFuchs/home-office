"""Parser for PayPal CSV transaction exports (German & English column headers)."""

from __future__ import annotations

import csv
import hashlib
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

logger = logging.getLogger(__name__)

_WHITESPACE_RE = re.compile(r"\s+")

# Canonical field -> accepted German & English PayPal CSV column names (case-insensitive)
_COLUMN_ALIASES: dict[str, tuple[str, ...]] = {
    "date": ("datum", "date"),
    "time": ("uhrzeit", "time"),
    "name": ("name",),
    "type": ("typ", "type"),
    "status": ("status",),
    "currency": ("währung", "currency"),
    "gross": ("brutto", "gross"),
    "fee": ("gebühr", "fee"),
    "net": ("netto", "net"),
    "from_email": ("von e-mail-adresse", "absender e-mail-adresse", "from email address"),
    "to_email": ("an e-mail-adresse", "empfänger e-mail-adresse", "to email address"),
    "transaction_id": ("transaktionscode", "transaction id"),
    "item_title": ("artikelbezeichnung", "item title"),
    "subject": ("betreff", "subject"),
    "note": ("hinweis", "note"),
    "invoice_number": ("rechnungsnummer", "invoice number"),
    "reference_txn_id": ("zugehöriger transaktionscode", "reference txn id"),
}

_PENDING_STATUSES = {"ausstehend", "offen", "pending", "uncleared", "vorgemerkt"}
_SKIP_STATUSES = {"storniert", "abgelehnt", "canceled", "cancelled", "denied", "failed", "removed"}


def _collapse_ws(value: Any) -> str:
    if value is None:
        return ""
    return _WHITESPACE_RE.sub(" ", str(value)).strip()


class PaypalCsvParser:
    """Parses PayPal CSV exports (comma or semicolon delimited, DE or EN headers)."""

    def parse_file(self, csv_path: Path) -> tuple[list[dict[str, Any]], str]:
        """Read and parse a PayPal CSV export into normalized transaction rows."""
        if not csv_path.exists():
            raise FileNotFoundError(f"PayPal-CSV nicht gefunden: {csv_path}")

        raw_bytes = csv_path.read_bytes()
        source_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        text = self._decode_bytes(raw_bytes)
        lines = [line for line in text.splitlines() if line.strip()]
        if not lines:
            raise ValueError("PayPal-CSV ist leer")

        delimiter = self._detect_delimiter(lines[0])
        reader = csv.DictReader(lines, delimiter=delimiter)
        raw_headers = [_collapse_ws(h).lstrip("\ufeff") for h in (reader.fieldnames or [])]
        reader.fieldnames = raw_headers
        col_map = self._map_columns(raw_headers)

        if "date" not in col_map or ("gross" not in col_map and "net" not in col_map):
            raise ValueError(
                "Ungültige PayPal-CSV: Erwartet Spalten wie 'Datum'/'Date' und 'Brutto'/'Gross'."
            )

        parsed_rows: list[dict[str, Any]] = []
        for row_idx, row in enumerate(reader, start=2):
            if not any((v or "").strip() for v in row.values()):
                continue
            parsed = self._parse_row(row, row_idx, col_map)
            if parsed is not None:
                parsed_rows.append(parsed)
        return parsed_rows, source_sha256

    @staticmethod
    def _decode_bytes(raw_bytes: bytes) -> str:
        for encoding in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        return raw_bytes.decode("utf-8", errors="replace")

    @staticmethod
    def _detect_delimiter(header_line: str) -> str:
        if header_line.count(";") > header_line.count(","):
            return ";"
        return ","

    @staticmethod
    def _map_columns(headers: list[str]) -> dict[str, str]:
        lower_to_actual = {h.lower(): h for h in headers if h}
        mapped: dict[str, str] = {}
        for canonical, aliases in _COLUMN_ALIASES.items():
            for alias in aliases:
                if alias in lower_to_actual:
                    mapped[canonical] = lower_to_actual[alias]
                    break
        return mapped

    def _parse_row(
        self,
        row: dict[str, Any],
        row_idx: int,
        col_map: dict[str, str],
    ) -> dict[str, Any] | None:
        def get(key: str) -> str:
            col = col_map.get(key)
            return _collapse_ws(row.get(col)) if col else ""

        raw_status = get("status")
        status_lower = raw_status.lower()
        if status_lower in _SKIP_STATUSES:
            return None
        status = "pending" if status_lower in _PENDING_STATUSES else "booked"

        booking_date = self._parse_date(get("date"), row_idx)
        amount_raw = get("net") or get("gross")
        if not amount_raw:
            return None
        amount = self._parse_amount(amount_raw, row_idx)
        currency = (get("currency") or "EUR").upper()

        txn_type = get("type") or ("Eingang" if amount >= 0 else "Ausgang")
        counterparty_name = get("name") or (
            get("from_email") if amount >= 0 else get("to_email")
        ) or "PayPal"

        purpose_parts = [
            part
            for part in (
                get("item_title"),
                get("subject"),
                get("note"),
                get("type"),
            )
            if part
        ]
        # Deduplicate adjacent identical parts
        unique_parts: list[str] = []
        for part in purpose_parts:
            if part not in unique_parts:
                unique_parts.append(part)
        purpose = " · ".join(unique_parts)

        external_id = get("transaction_id") or None
        end_to_end = external_id or get("invoice_number") or get("reference_txn_id") or None

        return {
            "account_number": f"paypal-{currency.lower()}",
            "booking_date": booking_date,
            "value_date": booking_date,
            "amount": amount,
            "currency": currency,
            "status": status,
            "booking_type": txn_type,
            "counterparty_name": counterparty_name,
            "counterparty_iban": None,
            "counterparty_bic": None,
            "purpose": purpose,
            "end_to_end": end_to_end,
            "mandate_id": None,
            "creditor_id": None,
            "batch_ref": get("invoice_number") or None,
            "external_id": external_id,
            "raw": {k: _collapse_ws(v) for k, v in row.items() if k},
        }

    @staticmethod
    def _parse_date(value: str, row_idx: int) -> str:
        text = value.strip()
        for fmt in ("%d.%m.%Y", "%Y-%m-%d", "%m/%d/%Y", "%d/%m/%Y"):
            try:
                return datetime.strptime(text, fmt).strftime("%Y-%m-%d")
            except ValueError:
                continue
        raise ValueError(f"Zeile {row_idx}: Ungültiges PayPal-Datum '{value}'")

    @staticmethod
    def _parse_amount(value: str, row_idx: int) -> Decimal:
        cleaned = value.replace("\u00a0", "").replace(" ", "").replace("€", "").strip()
        if "," in cleaned and "." in cleaned:
            if cleaned.rfind(",") > cleaned.rfind("."):
                # German 1.234,56
                cleaned = cleaned.replace(".", "").replace(",", ".")
            else:
                # English 1,234.56
                cleaned = cleaned.replace(",", "")
        elif "," in cleaned:
            cleaned = cleaned.replace(",", ".")
        try:
            return Decimal(cleaned).quantize(Decimal("0.01"))
        except InvalidOperation as exc:
            raise ValueError(f"Zeile {row_idx}: Ungültiger PayPal-Betrag '{value}'") from exc
