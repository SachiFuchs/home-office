"""Parser for Stadtsparkasse München (SSKM) CAMT V8 CSV exports."""

from __future__ import annotations

import csv
import hashlib
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.constants import SSKM_REQUIRED_COLUMNS

logger = logging.getLogger(__name__)


class SskmCsvParser:
    """Decodes and parses SSKM CAMT V8 semicolon-delimited CSV files."""

    _TWO_DIGIT_YEAR_CENTURY = 2000

    def parse_file(self, csv_path: Path) -> tuple[list[dict[str, Any]], str]:
        """Read and parse an SSKM CAMT V8 CSV file into normalized raw records.

        Args:
            csv_path: Path to the SSKM CSV file.

        Returns:
            Tuple of (parsed_rows, source_sha256).

        Raises:
            FileNotFoundError: If csv_path does not exist.
            ValueError: If required columns or field formats are invalid.
        """
        if not csv_path.exists():
            raise FileNotFoundError(f"SSKM-CSV nicht gefunden: {csv_path}")

        raw_bytes = csv_path.read_bytes()
        source_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        text = self._decode_bytes(raw_bytes)

        reader = csv.DictReader(text.splitlines(), delimiter=";")
        headers = reader.fieldnames or []
        self._validate_headers(headers)

        parsed_rows: list[dict[str, Any]] = []
        for row_index, row in enumerate(reader, start=2):
            if not any((value or "").strip() for value in row.values()):
                continue
            parsed_rows.append(self._parse_row(row, row_index))

        logger.debug("Parsed %d rows from %s", len(parsed_rows), csv_path)
        return parsed_rows, source_sha256

    def _decode_bytes(self, raw_bytes: bytes) -> str:
        """Decode CSV bytes trying UTF-8 (with BOM) first, then Windows-1252."""
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("SSKM-CSV konnte weder als UTF-8 noch als CP1252 dekodiert werden")

    def _validate_headers(self, headers: list[str]) -> None:
        """Ensure all mandatory SSKM CAMT V8 columns are present."""
        header_set = set(headers)
        for column in SSKM_REQUIRED_COLUMNS:
            if column not in header_set:
                raise ValueError(f"Ungültiges SSKM-CSV-Format: Spalte '{column}' fehlt")

    def _parse_row(self, row: dict[str, str | None], row_index: int) -> dict[str, Any]:
        """Transform a single CSV dict row into typed intermediate values."""
        account_iban = self._normalize_iban(row.get("Auftragskonto"))
        if not account_iban:
            raise ValueError(f"Zeile {row_index}: Auftragskonto fehlt")

        booking_date = self._parse_german_date(row.get("Buchungstag"), row_index, required=True)
        value_date = self._parse_german_date(row.get("Valutadatum"), row_index, required=False)
        amount = self._parse_german_amount(row.get("Betrag"), row_index)
        currency = self._collapse_ws(row.get("Waehrung")).upper() or "EUR"

        info_text = self._collapse_ws(row.get("Info"))
        status = "pending" if info_text.lower() == "umsatz vorgemerkt" else "booked"

        raw_clean = {str(k): (v if v is not None else "") for k, v in row.items() if k is not None}
        return {
            "account_iban": account_iban,
            "booking_date": booking_date,
            "value_date": value_date,
            "amount": amount,
            "currency": currency,
            "status": status,
            "booking_type": self._collapse_ws(row.get("Buchungstext")),
            "counterparty_name": self._collapse_ws(row.get("Beguenstigter/Zahlungspflichtiger")),
            "counterparty_iban": self._normalize_iban(row.get("Kontonummer/IBAN")),
            "counterparty_bic": self._optional_text(row.get("BIC (SWIFT-Code)")),
            "purpose": self._collapse_ws(row.get("Verwendungszweck")),
            "end_to_end": self._optional_text(row.get("Kundenreferenz (End-to-End)")),
            "mandate_id": self._optional_text(row.get("Mandatsreferenz")),
            "creditor_id": self._optional_text(row.get("Glaeubiger ID")),
            "batch_ref": self._optional_text(row.get("Sammlerreferenz")),
            "raw": raw_clean,
        }

    def _parse_german_date(
        self, value: str | None, row_index: int, *, required: bool
    ) -> str | None:
        """Convert German DD.MM.YY or DD.MM.YYYY date to ISO YYYY-MM-DD."""
        text = self._collapse_ws(value)
        if not text:
            if required:
                raise ValueError(f"Zeile {row_index}: Pflichtdatum fehlt")
            return None
        for fmt in ("%d.%m.%Y", "%d.%m.%y"):
            try:
                parsed = datetime.strptime(text, fmt)
                return parsed.strftime("%Y-%m-%d")
            except ValueError:
                continue
        raise ValueError(f"Zeile {row_index}: Ungültiges Datum {text!r}")

    def _parse_german_amount(self, value: str | None, row_index: int) -> Decimal:
        """Parse a German decimal string (e.g. '-1.234,56') into quantized Decimal."""
        text = self._collapse_ws(value)
        if not text:
            raise ValueError(f"Zeile {row_index}: Betrag fehlt")
        normalized = text.replace(".", "").replace(",", ".")
        try:
            return Decimal(normalized).quantize(Decimal("0.01"))
        except InvalidOperation as exc:
            raise ValueError(f"Zeile {row_index}: Ungültiger Betrag {text!r}") from exc

    @staticmethod
    def _collapse_ws(value: str | None) -> str:
        """Collapse runs of whitespace to single spaces and strip ends."""
        if not value:
            return ""
        return re.sub(r"\s+", " ", value).strip()

    @classmethod
    def _optional_text(cls, value: str | None) -> str | None:
        """Return collapsed string or None when empty."""
        cleaned = cls._collapse_ws(value)
        return cleaned or None

    @staticmethod
    def _normalize_iban(value: str | None) -> str | None:
        """Remove whitespace and uppercase an IBAN string."""
        if not value:
            return None
        cleaned = re.sub(r"\s+", "", value).upper()
        return cleaned or None
