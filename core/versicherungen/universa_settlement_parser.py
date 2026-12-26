"""Deterministic PDF parser for uniVersa Leistungsabrechnungen (2026+ format, zero AI)."""

from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path
from typing import Any

from core.versicherungen.universa_table_reader import UniversaTableReader

logger = logging.getLogger(__name__)

FORMAT_VERSION = "universa_2026"

_MONTHS_DE: dict[str, int] = {
    "januar": 1, "februar": 2, "märz": 3, "maerz": 3, "april": 4,
    "mai": 5, "juni": 6, "juli": 7, "august": 8, "september": 9,
    "oktober": 10, "november": 11, "dezember": 12,
}
_SETTLEMENT_NO_RE = re.compile(r"\b(R/\d{2}/\d+)\b")
_POLICY_NO_RE = re.compile(r"(?:Versicherungsnummer|Krankenversicherung:)\s*([0-9-]+)")
_IBAN_LINE_RE = re.compile(r"^\s*IBAN:\s*([A-Z]{2}[A-Z0-9X]+)\s*(.*)$")
_OFFSET_P1_RE = re.compile(r"Wir haben einen offenen Betrag in Höhe von ([0-9.]+,[0-9]{2}) EUR verrechnet\.")
_LONG_DATE_RE = re.compile(
    r"\b(\d{1,2})\.\s*(Januar|Februar|März|Maerz|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)\s+(20\d{2})\b",
    re.IGNORECASE,
)


class UniversaSettlementParser:
    """Parses uniVersa 2026+ Leistungsabrechnung PDFs into structured positions and notes."""

    def __init__(self) -> None:
        """Initialize the landscape table reader."""
        self._table_reader = UniversaTableReader()

    def parse_file(self, path: Path, *, min_year: int | None = None) -> dict[str, Any] | None:
        """Parse a uniVersa Leistungsabrechnung PDF; return None if unsupported or older than min_year."""
        if path.suffix.lower() != ".pdf":
            return None
        try:
            import pymupdf  # type: ignore[import-not-found]
        except ImportError:
            return None
        try:
            with pymupdf.open(path) as pdf:
                if not self.is_supported_pdf(pdf):
                    return None
                p0_text = pdf[0].get_text("text") or ""
                p1_text = pdf[1].get_text("text") or ""
                meta = self._parse_page1_meta(p0_text, p1_text)
                if min_year is not None and meta["doc_date"] and int(meta["doc_date"][:4]) < min_year:
                    return None
                landscape_pages = [pdf[i] for i in range(1, len(pdf)) if pdf[i].rect.width >= 700]
                portrait_texts = [pdf[i].get_text("text") or "" for i in range(1, len(pdf)) if pdf[i].rect.width < 700]
                positions, summary = self._table_reader.read_pages(landscape_pages)
                bre_notes = [note for text in portrait_texts if (note := self._parse_bre_page(text))]
                return {
                    "format_version": FORMAT_VERSION,
                    "settlement_number": meta["settlement_number"],
                    "doc_date": meta["doc_date"],
                    "policy_number": meta["policy_number"],
                    "payout_recipients": meta["payout_recipients"],
                    "summary": {k: (float(v) if v is not None else None) for k, v in summary.items()},
                    "positions": positions,
                    "annotations": [*meta["annotations"], *bre_notes],
                }
        except (OSError, RuntimeError, ValueError) as exc:
            logger.debug("uniVersa Parser übersprungen für %s: %s", path.name, exc)
            return None

    @staticmethod
    def is_supported_pdf(pdf: Any) -> bool:
        """Return True when the PDF matches the uniVersa 2026+ landscape settlement table layout."""
        if len(pdf) < 2:
            return False
        p1_text = pdf[1].get_text("text") or ""
        return "Detaillierte Erläuterung zur Leistungsabrechnung" in p1_text and "Belegbezeichnung" in p1_text

    @classmethod
    def parse_long_de_date(cls, text: str) -> str | None:
        """Parse a German long date like '14. Dezember 2026' into ISO YYYY-MM-DD."""
        match = _LONG_DATE_RE.search(text)
        if not match:
            return None
        try:
            return date(int(match.group(3)), _MONTHS_DE[match.group(2).lower()], int(match.group(1))).isoformat()
        except (KeyError, ValueError):
            return None

    @classmethod
    def _parse_page1_meta(cls, p0_text: str, p1_text: str) -> dict[str, Any]:
        """Extract settlement number, letter date, policy number, payout IBANs and offset notice."""
        m_no = _SETTLEMENT_NO_RE.search(p0_text) or _SETTLEMENT_NO_RE.search(p1_text)
        doc_date = next(
            (d for ln in p0_text.splitlines() if "Nürnberg" in ln and (d := cls.parse_long_de_date(ln))),
            None,
        ) or cls.parse_long_de_date(p1_text)
        m_pol = _POLICY_NO_RE.search(f"{p0_text}\n{p1_text}")
        p0_body = p0_text.split("Freundliche Grüße")[0]
        recipients = [
            {"iban": m.group(1), "recipient": m.group(2).strip() or None}
            for ln in p0_body.splitlines()
            if (m := _IBAN_LINE_RE.match(ln.strip()))
        ]
        annotations: list[dict[str, Any]] = []
        if m_off := _OFFSET_P1_RE.search(p0_body):
            amt = UniversaTableReader.parse_de_decimal(m_off.group(1))
            annotations.append({
                "type": "verrechnung",
                "text": f"Offener Betrag in Höhe von {m_off.group(1)} EUR verrechnet.",
                "amount": float(amt) if amt is not None else None,
            })
        return {
            "settlement_number": m_no.group(1) if m_no else None,
            "doc_date": doc_date,
            "policy_number": m_pol.group(1) if m_pol else None,
            "payout_recipients": recipients,
            "annotations": annotations,
        }

    @staticmethod
    def _parse_bre_page(page_text: str) -> dict[str, Any] | None:
        """Extract Beitragsrückerstattung (BRE) comparison figures from an attached page."""
        if "Beitragsrückerstattung (BRE)" not in page_text:
            return None
        bre: dict[str, Any] = {"type": "bre", "text": "Beitragsrückerstattung (BRE) günstiger"}
        m_me = re.search(r"Mögliche Erstattung\s+(\d{4}):\s*([0-9.]+,[0-9]{2})\s*EUR", page_text)
        m_bre = re.search(r"Voraussichtliche BRE\s+(\d{4}):\s*([0-9.]+,[0-9]{2})\s*EUR", page_text)
        if m_me and (amt := UniversaTableReader.parse_de_decimal(m_me.group(2))) is not None:
            bre["year"], bre["possible_reimbursement"] = int(m_me.group(1)), float(amt)
        if m_bre and (amt := UniversaTableReader.parse_de_decimal(m_bre.group(2))) is not None:
            bre["expected_bre"] = float(amt)
        return bre
