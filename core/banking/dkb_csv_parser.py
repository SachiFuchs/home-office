"""Parser for Deutsche Kreditbank (DKB) online banking CSV exports."""

from __future__ import annotations

import csv
import hashlib
import logging
import re
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.constants import DKB_REQUIRED_COLUMNS

logger = logging.getLogger(__name__)

_IBAN_PATTERN = re.compile(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$")


class DkbCsvParser:
    """Decodes and parses DKB semicolon-delimited CSV files with metadata prologue."""

    def parse_file(self, csv_path: Path) -> tuple[list[dict[str, Any]], str]:
        """Read and parse a DKB CSV export into normalized raw records.

        DKB CSV exports begin with 4 metadata lines (account type + own IBAN,
        date range, balance, empty line) followed by the 12-column header row
        starting with ``Buchungsdatum``.

        Args:
            csv_path: Path to the DKB CSV file.

        Returns:
            Tuple of (parsed_rows, source_sha256).

        Raises:
            FileNotFoundError: If csv_path does not exist.
            ValueError: If metadata IBAN, required columns, or field formats are invalid.
        """
        if not csv_path.exists():
            raise FileNotFoundError(f"DKB-CSV nicht gefunden: {csv_path}")

        raw_bytes = csv_path.read_bytes()
        source_sha256 = hashlib.sha256(raw_bytes).hexdigest()
        text = self._decode_bytes(raw_bytes)

        lines = text.splitlines()
        if not lines:
            raise ValueError("DKB-CSV ist leer")

        header_idx = self._find_header_line_index(lines)
        account_iban = self._extract_account_iban(lines[:header_idx])

        reader = csv.DictReader(lines[header_idx:], delimiter=";")
        headers = [self._collapse_ws(h) for h in (reader.fieldnames or [])]
        reader.fieldnames = headers
        self._validate_headers(headers)

        parsed_rows: list[dict[str, Any]] = []
        for row_index, row in enumerate(reader, start=header_idx + 2):
            if not any((value or "").strip() for value in row.values()):
                continue
            parsed_rows.append(self._parse_row(row, row_index, account_iban))

        logger.debug("Parsed %d DKB rows from %s", len(parsed_rows), csv_path)
        return parsed_rows, source_sha256

    def _decode_bytes(self, raw_bytes: bytes) -> str:
        """Decode CSV bytes trying UTF-8 (with BOM) first, then Windows-1252."""
        for encoding in ("utf-8-sig", "cp1252"):
            try:
                return raw_bytes.decode(encoding)
            except UnicodeDecodeError:
                continue
        raise ValueError("DKB-CSV konnte weder als UTF-8 noch als CP1252 dekodiert werden")

    def _find_header_line_index(self, lines: list[str]) -> int:
        """Locate the 0-based line index of the DKB transaction header row."""
        for idx, line in enumerate(lines[:20]):
            parsed = next(csv.reader([line], delimiter=";"), [])
            cleaned = [self._collapse_ws(col) for col in parsed]
            if cleaned and cleaned[0] == "Buchungsdatum":
                return idx
        raise ValueError(
            "Ungültiges DKB-CSV-Format: Tabellenkopf mit Spalte 'Buchungsdatum' nicht gefunden"
        )

    def _extract_account_iban(self, prologue_lines: list[str]) -> str:
        """Extract the own account IBAN from the DKB CSV metadata prologue."""
        for line in prologue_lines:
            cols = next(csv.reader([line], delimiter=";"), [])
            for col in cols:
                candidate = self._normalize_iban(col)
                if candidate and _IBAN_PATTERN.match(candidate):
                    return candidate
        raise ValueError(
            "Ungültiges DKB-CSV-Format: Eigene Kontonummer/IBAN im Kopfbereich fehlt"
        )

    def _validate_headers(self, headers: list[str]) -> None:
        """Ensure all mandatory DKB CSV columns are present."""
        header_set = set(headers)
        for column in DKB_REQUIRED_COLUMNS:
            if column not in header_set:
                raise ValueError(f"Ungültiges DKB-CSV-Format: Spalte '{column}' fehlt")

    def _parse_row(
        self, row: dict[str, str | None], row_index: int, account_iban: str
    ) -> dict[str, Any]:
        """Transform a single DKB CSV dict row into typed intermediate values."""
        booking_date = self._parse_german_date(row.get("Buchungsdatum"), row_index, required=True)
        value_date = self._parse_german_date(row.get("Wertstellung"), row_index, required=False)
        amount = self._parse_german_amount(row.get("Betrag (€)"), row_index)

        status_text = self._collapse_ws(row.get("Status")).lower()
        status = "booked" if status_text == "gebucht" else "pending"

        booking_type = self._collapse_ws(row.get("Umsatztyp"))
        payer = self._collapse_ws(row.get("Zahlungspflichtige*r"))
        payee = self._collapse_ws(row.get("Zahlungsempfänger*in"))
        if booking_type.lower() == "eingang":
            counterparty_name = payer or payee
        else:
            counterparty_name = payee or payer

        raw_clean = {str(k): (v if v is not None else "") for k, v in row.items() if k is not None}
        return {
            "account_iban": account_iban,
            "booking_date": booking_date,
            "value_date": value_date,
            "amount": amount,
            "currency": "EUR",
            "status": status,
            "booking_type": booking_type,
            "counterparty_name": counterparty_name,
            "counterparty_iban": self._normalize_iban(row.get("IBAN")),
            "counterparty_bic": None,
            "purpose": self._collapse_ws(row.get("Verwendungszweck")),
            "end_to_end": self._optional_text(row.get("Kundenreferenz")),
            "mandate_id": self._optional_text(row.get("Mandatsreferenz")),
            "creditor_id": self._optional_text(row.get("Gläubiger-ID")),
            "batch_ref": None,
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
        """Parse a German decimal string (e.g. '-1.234,5', '-3', '1.000') into quantized Decimal."""
        text = self._collapse_ws(value).replace("€", "").strip()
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
