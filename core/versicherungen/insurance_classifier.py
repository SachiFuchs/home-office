"""Heuristic classifier and deterministic uniVersa 2026+ settlement extractor."""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.versicherungen.universa_rules import UniversaRules
from core.versicherungen.universa_settlement_parser import UniversaSettlementParser

logger = logging.getLogger(__name__)

_ABRECHNUNG_KEYWORDS = (
    "abrechnung", "leistungsabrechnung", "erstattung", "erstattungsbetrag",
    "leistungsbescheid", "rechnungsbetrag", "eigenanteil",
)
_CONTRACT_KEYWORDS = (
    "vertragsdokument", "vertrag", "beitrag", "beitragsanpassung", "beitragsbescheinigung",
    "versicherungsschein", "police", "nachtrag", "steuerbescheinigung", "tarif",
)
_POLICY_RE = re.compile(
    r"(?:versicherungs(?:schein)?(?:-?nr\.?|nummer)|vertrags(?:-?nr\.?|nummer))\s*[:#]?\s*([A-Z0-9][A-Z0-9./-]{4,24})",
    re.IGNORECASE,
)
_SETTLEMENT_RE = re.compile(
    r"(?:abrechnungs(?:-?nr\.?|nummer)|beleg(?:-?nr\.?|nummer)|leistungsabrechnung)\s*[:#]?\s*(R/\d{2}/\d+|[A-Z0-9][A-Z0-9./-]{3,24})",
    re.IGNORECASE,
)
_CONTRIBUTION_RE = re.compile(
    r"(?:monatsbeitrag|gesamtbeitrag|neuer\s+beitrag|zu\s+zahlender\s+beitrag)\s*[:.]?\s*([0-9]{1,4}(?:\.[0-9]{3})*,[0-9]{2})\s*(?:€|eur)?",
    re.IGNORECASE,
)
_REIMBURSED_RE = re.compile(
    r"(?:erstattungsbetrag|erstattung|auszahlungsbetrag|wir\s+überweisen(?:\s+heute)?)\s*[:.]?\s*([0-9]{1,5}(?:\.[0-9]{3})*,[0-9]{2})\s*(?:€|eur)?",
    re.IGNORECASE,
)
_GERMAN_DATE_RE = re.compile(r"\b(\d{2})\.(\d{2})\.(20\d{2}|19\d{2})\b")


class InsuranceClassifier:
    """Pre-classifies insurance PDFs using deterministic uniVersa 2026+ rules and fallback heuristics."""

    def __init__(self) -> None:
        """Initialize deterministic uniVersa 2026+ parser and rule engine."""
        self._universa_parser = UniversaSettlementParser()
        self._universa_rules = UniversaRules()

    def classify(self, file_path: Path, relpath: str) -> dict[str, Any]:
        """Return classification hints, deterministic uniVersa positions/rules, or fallback hints."""
        if file_path.suffix.lower() == ".pdf":
            parsed = self._universa_parser.parse_file(file_path)
            if parsed is not None:
                return self._universa_rules.apply(parsed)

        rel_lower = relpath.lower()
        name_lower = file_path.name.lower()
        text = self._extract_pdf_text(file_path) if file_path.suffix.lower() == ".pdf" else ""
        text_lower = text.lower()

        category = self._detect_category(rel_lower, name_lower, text_lower)
        doc_subtype = self._detect_subtype(rel_lower, name_lower, text_lower) if category == "vertragsdokument" else None
        doc_date = self._extract_first_date(text) if text else None

        settlement: dict[str, Any] | None = None
        contract: dict[str, Any] | None = None
        if category == "abrechnung":
            settlement = {
                "settlement_number": self._match_first(_SETTLEMENT_RE, text),
                "submitted_amount": None,
                "reimbursed_amount": self._parse_de_amount(self._match_first(_REIMBURSED_RE, text)),
                "own_share": None,
                "currency": "EUR",
                "status": "unknown",
                "aerzte_doc_id": None,
                "transaction_id": None,
            }
        elif category == "vertragsdokument":
            contract = {
                "policy_number": self._match_first(_POLICY_RE, text),
                "tariff": None,
                "effective_from": None,
                "monthly_contribution": self._parse_de_amount(self._match_first(_CONTRIBUTION_RE, text)),
                "employer_subsidy": None,
                "currency": "EUR",
            }

        return {
            "category": category,
            "doc_subtype": doc_subtype,
            "doc_date": doc_date,
            "title": None,
            "needs_review": True,
            "notes": None,
            "settlement": settlement,
            "contract": contract,
        }

    @staticmethod
    def _detect_category(rel_lower: str, name_lower: str, text_lower: str) -> str | None:
        """Infer 'abrechnung' or 'vertragsdokument' from path, filename, and optional text."""
        if "/abrechnung" in f"/{rel_lower}" or "abrechnung" in name_lower or "erstattung" in name_lower:
            return "abrechnung"
        if "/vertrag" in f"/{rel_lower}" or "beitrag" in name_lower or "police" in name_lower or "vertrag" in name_lower:
            return "vertragsdokument"
        if not text_lower:
            return None
        abr_score = sum(1 for kw in _ABRECHNUNG_KEYWORDS if kw in text_lower)
        con_score = sum(1 for kw in _CONTRACT_KEYWORDS if kw in text_lower)
        if abr_score > con_score and abr_score > 0:
            return "abrechnung"
        if con_score > abr_score and con_score > 0:
            return "vertragsdokument"
        return None

    @staticmethod
    def _detect_subtype(rel_lower: str, name_lower: str, text_lower: str) -> str | None:
        """Infer contract document subtype when category is 'vertragsdokument'."""
        haystack = f"{rel_lower} {name_lower} {text_lower}"
        if "beitragsanpassung" in haystack or "beitragsänderung" in haystack or "beitragsaenderung" in haystack:
            return "beitragsanpassung"
        if "steuerbescheinigung" in haystack or "§ 10" in haystack or "10 estg" in haystack:
            return "steuerbescheinigung"
        if "nachtrag" in haystack:
            return "nachtrag"
        if "versicherungsschein" in haystack or "police" in haystack:
            return "police"
        return "sonstiges"

    @staticmethod
    def _extract_pdf_text(path: Path) -> str:
        """Read text from the first 2 PDF pages if pymupdf is installed."""
        try:
            import pymupdf  # type: ignore[import-not-found]
        except ImportError:
            return ""
        try:
            chunks: list[str] = []
            with pymupdf.open(path) as doc:
                for idx in range(min(2, len(doc))):
                    chunks.append(doc[idx].get_text("text") or "")
            return "\n".join(chunks).strip()
        except (OSError, RuntimeError, ValueError):
            return ""

    @staticmethod
    def _match_first(pattern: re.Pattern[str], text: str) -> str | None:
        """Return first captured group or None."""
        if not text:
            return None
        match = pattern.search(text)
        return match.group(1).strip() if match else None

    @staticmethod
    def _parse_de_amount(raw: str | None) -> float | None:
        """Parse a German formatted amount like '1.234,56' into float."""
        if not raw:
            return None
        cleaned = raw.replace(".", "").replace(",", ".")
        try:
            return float(Decimal(cleaned).quantize(Decimal("0.01")))
        except (InvalidOperation, ValueError):
            return None

    @staticmethod
    def _extract_first_date(text: str) -> str | None:
        """Extract letter date (German long date or DD.MM.YYYY) from PDF text as ISO YYYY-MM-DD."""
        long_iso = UniversaSettlementParser.parse_long_de_date(text)
        if long_iso:
            return long_iso
        for day_s, month_s, year_s in _GERMAN_DATE_RE.findall(text):
            try:
                parsed = date(int(year_s), int(month_s), int(day_s))
            except ValueError:
                continue
            if 1990 <= parsed.year <= 2100:
                return parsed.isoformat()
        return None
