"""Deterministic PyMuPDF parser for German medical, dental and lab invoices (Arztrechnungen)."""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.aerzte.medical_issuer_extractor import MedicalIssuerExtractor
from core.aerzte.medical_table_reader import MedicalTableReader
from core.aerzte.medical_text_normalizer import MedicalTextNormalizer

logger = logging.getLogger(__name__)

_INV_NO_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"Rechnungs?-?(?:nummer|nr\.?)[ \t]*[:.]?[ \t]*([A-Z0-9][A-Z0-9.\-]*(?:[ \t]*/[ \t]*[A-Z0-9.\-]+)*)(?=[ \t]+(?:Rechnungsdatum|Datum|vom|BKZ|Steuer|Seite|\(Bei|$|\n))", re.IGNORECASE),
    re.compile(r"Rechnungs?-?(?:nummer|nr\.?)[ \t]*[:.]?[ \t]*([A-Z0-9][A-Z0-9.\-]*(?:[ \t]*/[ \t]*[A-Z0-9.\-]+)*)", re.IGNORECASE),
    re.compile(r"Rechnung[ \t]+Nr\.?[ \t]*([A-Z0-9][A-Z0-9.\-]*(?:[ \t]*/[ \t]*[A-Z0-9.\-]+)*)", re.IGNORECASE),
    re.compile(r"Liquidation[ \t]+([A-Z0-9][A-Z0-9./\-]{3,20})[ \t]+vom\b", re.IGNORECASE),
)
_PAT_NO_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:Patienten-?nummer|Patienten-?nr\.?|Pat\.?-?Nr\.?)[ \t]*[:.]?[ \t]*([A-Z0-9][A-Z0-9./\-]{1,24})", re.IGNORECASE),
    re.compile(r"(?:Kundennummer|Kunden-?Nr\.?)[ \t]*[:.]?[ \t]*([A-Z0-9][A-Z0-9./\-]{2,24})", re.IGNORECASE),
    re.compile(r"\bBKZ[ \t]*[:.]?[ \t]*([0-9.\-]{4,24})", re.IGNORECASE),
)
_INV_DATE_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:Rechnungsdatum|Rechnung\s+vom|Belegdatum)[ \t]*[:.]?[ \t]*(\d{1,2}[.\s]\d{1,2}[.\s]\d{2,4})", re.IGNORECASE),
    re.compile(r"(?:Datum|oLm)[ \t]*[:.][ \t]*(\d{1,2}[.\s]\d{1,2}[.\s]\d{2,4})", re.IGNORECASE),
    re.compile(r"(?:München|Göppingen|Eislingen|Nürnberg|Bayreuth|Augsburg|Stuttgart),\s*den\s+(\d{1,2}[.\s]\d{1,2}[.\s]\d{2,4})", re.IGNORECASE),
)
_DUE_DATE_RE = re.compile(r"(?:bis\s+(?:spätestens|zum)|Fällig(?:keit)?\s*[:.]?)\s*(\d{1,2}\.\d{1,2}\.\d{2,4})", re.IGNORECASE)
_TERM_DAYS_RE = re.compile(r"innerhalb\s+(?:von\s+|der\s+nächsten\s+)?(\d{1,2})\s+Tage", re.IGNORECASE)
_HEADER_TREATMENT_RE = re.compile(r"(?:Bemühungen\s+am|Untersuchung\s+vom|Behandlung\s+vom)\s+(\d{1,2}[.\s]\d{1,2}[.\s]\d{2,4})", re.IGNORECASE)
_TOTAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"(?:Rechnungsbetrag|Zu\s+zahlender\s+Betrag|Gesamtbetrag|Gesamtsumme)\s*[:.]?\s*(?:EUR|€)?\s*([0-9., ]{3,14})", re.IGNORECASE),
    re.compile(r"Betrag\s+(?:offen\s+in\s+Höhe\s+von|von)\s*[:.]?\s*(?:EUR|€)?\s*([0-9., ]{3,14})", re.IGNORECASE),
    re.compile(r"er(?:laube|iaube)\s+(?:ich|wir)\s+(?:mir|uns)\s+([0-9.,]{3,12})\s*(?:€|EUR)?\s*zu\s+berechnen", re.IGNORECASE),
)
_DIAG_HEADER_RE = re.compile(r"^(?:Haupt)?[D>]?(?:iagnose|lagnose)n?(?:\(n\))?\s*[:.]?\s*(.*)$", re.IGNORECASE)
_DIAG_STOP_RE = re.compile(r"^(?:Sehr\s+geehrte|Für\s+(?:meine|ärztliche)|Datum\b|Ziffer\b|GOP\b|Pos|Leistung|Anz\.?|Behandlung|\d{2}\.\d{2}\.)", re.IGNORECASE)
_PATIENT_RE = re.compile(
    r"(?:Behandelte\s+Person|Behandelt\s+wurde|Patient(?:\(in\))?|Behandlung\s+von|Für)\s*[:.]\s*(?:Herrn?\s+|Frau\s+)?([A-ZÄÖÜ][A-Za-zÄÖÜäöüß,\- ]{3,45}?)(?=\s*(?:\*|geb\.?|\(\d{2}\.|\d{2}\.\d{2}\.|$))",
    re.IGNORECASE,
)


class MedicalInvoiceParser:
    """Parses German medical/dental/lab invoice PDFs into structured dictionaries."""

    def __init__(self) -> None:
        """Initialize component extractors."""
        self._issuer = MedicalIssuerExtractor()
        self._table = MedicalTableReader()

    def parse_file(self, path: Path) -> dict[str, Any]:
        """Parse a PDF file read-only and return structured invoice fields."""
        try:
            import pymupdf  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError("PyMuPDF (pymupdf) ist nicht installiert") from exc

        with pymupdf.open(path) as doc:
            pages = list(doc)
            row_lines = [
                line for page in pages for _, rw in MedicalTextNormalizer.extract_page_rows(page)
                if (line := " ".join(str(w[4]) for w in rw).strip())
            ]
            full_text = "\n".join(row_lines)
            if len(full_text.strip()) < 25:
                return {"format_version": "medical_invoice_v1", "text_char_count": len(full_text.strip()), "empty_text": True}

            m_tr = _HEADER_TREATMENT_RE.search(full_text)
            table_data = self._table.read_pages(pages, default_date=MedicalTextNormalizer.parse_de_date(m_tr.group(1)) if m_tr else None)
            issuer = self._issuer.extract(row_lines, full_text)
            is_reminder = self._is_reminder(full_text)
            inv_date, reminder_date = self._extract_dates(row_lines, full_text, is_reminder=is_reminder)
            amount_total = self._extract_amount_total(row_lines, full_text, table_data.get("table_total"), is_reminder=is_reminder)
            diagnoses = self._extract_diagnoses(row_lines)
            m_due, m_term = _DUE_DATE_RE.search(full_text), _TERM_DAYS_RE.search(full_text)

            return {
                "format_version": "medical_invoice_v1", "text_char_count": len(full_text.strip()), "empty_text": False,
                "issuer": issuer, "recipient": self._extract_recipient(row_lines, full_text),
                "patient_number": self._extract_patient_number(row_lines, full_text, table_data.get("order_number")),
                "invoice_number": self._extract_invoice_number(row_lines, full_text, is_reminder=is_reminder),
                "invoice_date": inv_date, "document_date": reminder_date or inv_date,
                "due_date": MedicalTextNormalizer.parse_de_date(m_due.group(1)) if m_due else None,
                "payment_term_days": int(m_term.group(1)) if m_term else None,
                "amount_total": float(amount_total) if amount_total is not None else None,
                "subtotal_honorarium": float(table_data["subtotal_honorarium"]) if table_data.get("subtotal_honorarium") is not None else None,
                "material_costs": float(table_data["material_costs"]) if table_data.get("material_costs") is not None else None,
                "currency": "EUR", "diagnoses": diagnoses, "diagnosis": "; ".join(diagnoses) if diagnoses else None,
                "positions": table_data["positions"], "is_reminder": is_reminder,
                "is_copy": bool(re.search(r"(?m)^\s*Kopie\s*$", full_text)), "ordered_by": issuer.get("ordered_by"),
            }

    @staticmethod
    def _is_reminder(full_text: str) -> bool:
        """Detect Mahnung / Zahlungserinnerung wording while ignoring 'ohne Mahnung' clauses."""
        cleaned = re.sub(r"ohne\s+Mahnung|entstehen\s+Mahnkosten", "", full_text, flags=re.IGNORECASE)
        return bool(re.search(
            r"\b(?:1\.\s*Mahnung|2\.\s*Mahnung|Mahnung|Zahlungserinnerung|noch\s+nicht\s+ausgeglichen|"
            r"keinen\s+Zahlungseingang|inzwischen\s+zur\s+Zahlung\s+fällig)\b", cleaned, re.IGNORECASE,
        ))

    @staticmethod
    def _extract_invoice_number(row_lines: list[str], full_text: str, *, is_reminder: bool) -> str | None:
        """Extract invoice number from inline labels first, then tabular header/value pairs."""
        for pat in _INV_NO_PATTERNS:
            for m in pat.finditer(full_text):
                val = re.sub(r"\s+", "", m.group(1)).strip(".,;:")
                if val and len(val) >= 3 and any(c.isdigit() for c in val) and not val.lower().startswith(("datum", "betrag", "nummer")):
                    return val
        for idx, line in enumerate(row_lines[:-1]):
            low = line.lower()
            if ("rechnungs-nr" in low or "rechnungsnummer" in low) and ("rechnungsdatum" in low or "offener betrag" in low):
                for tok in row_lines[idx + 1].split():
                    cleaned = (re.split(r"[|]", tok)[0].rstrip("iI") if "|" in tok else tok).strip(".,;:")
                    if not MedicalTextNormalizer.parse_de_date(cleaned) and not MedicalTextNormalizer.parse_amount(cleaned) and len(cleaned) >= 4 and any(c.isdigit() for c in cleaned):
                        return cleaned
            if is_reminder and low.startswith("rechnung "):
                parts = line.split()
                if len(parts) >= 2 and re.match(r"^[A-Z0-9][A-Z0-9./\-]{3,}$", parts[1], re.IGNORECASE) and any(c.isdigit() for c in parts[1]):
                    return parts[1]
        return None

    @staticmethod
    def _extract_patient_number(row_lines: list[str], full_text: str, order_number: str | None) -> str | None:
        """Extract patient/customer/order reference number."""
        for pat in _PAT_NO_PATTERNS:
            if m := pat.search(full_text):
                val = m.group(1).strip(".,;:")
                if val and val.lower() not in ("datum", "seite"):
                    return val
        if order_number:
            return order_number
        for line in row_lines:
            if "abschlagnummer" in line.lower() and ":" in line:
                after = line.split(":", 1)[1].split("Steuernummer")[0].strip()
                if after and re.match(r"^[A-Z0-9\-/]{3,}$", after, re.IGNORECASE):
                    return after
        return None

    @staticmethod
    def _extract_dates(row_lines: list[str], full_text: str, *, is_reminder: bool) -> tuple[str | None, str | None]:
        """Extract (invoice_date, reminder_date) in ISO format."""
        inv_date: str | None = None
        reminder_date: str | None = None
        for idx, line in enumerate(row_lines[:-1]):
            low = line.lower()
            if "rechnungsdatum" in low and ("rechnungs-nr" in low or "rechnungsnummer" in low):
                inv_date = next((d for tok in row_lines[idx + 1].split() if (d := MedicalTextNormalizer.parse_de_date(tok))), inv_date)
            if is_reminder and low.startswith("rechnung "):
                inv_date = inv_date or next((d for tok in line.split()[1:] if (d := MedicalTextNormalizer.parse_de_date(tok))), None)
        for pat in _INV_DATE_PATTERNS:
            if (m := pat.search(full_text)) and (parsed := MedicalTextNormalizer.parse_de_date(m.group(1))):
                if is_reminder and any(k in pat.pattern.lower() for k in ("belegdatum", "datum", "den")):
                    reminder_date = reminder_date or parsed
                else:
                    inv_date = inv_date or parsed
        if is_reminder:
            if m_orig := re.search(r"(?:Rechnung(?:\s+Nr\.?\s*[A-Z0-9./\-]+)?\s+vom|vom\s*:)\s*(\d{1,2}\.\d{1,2}\.\d{2,4})", full_text, re.IGNORECASE):
                inv_date = MedicalTextNormalizer.parse_de_date(m_orig.group(1)) or inv_date
            inv_date = inv_date or reminder_date
        if inv_date is None:
            for line in row_lines[:20]:
                if re.match(r"^\d{2}\.\d{2}\.\d{4}$", line.strip()) and (d := MedicalTextNormalizer.parse_de_date(line)):
                    inv_date = d
                    break
        return inv_date, reminder_date

    @staticmethod
    def _extract_amount_total(row_lines: list[str], full_text: str, table_total: Decimal | None, *, is_reminder: bool) -> Decimal | None:
        """Extract invoice total using table summary first, then labeled total patterns."""
        if table_total is not None and not is_reminder:
            return table_total
        for pat in _TOTAL_PATTERNS:
            for m in reversed(list(pat.finditer(full_text))):
                if amt := MedicalTextNormalizer.parse_amount(m.group(1)):
                    return amt
        if is_reminder:
            for idx, line in enumerate(row_lines[:-1]):
                if "offener betrag" in line.lower():
                    for tok in reversed(row_lines[idx + 1].split()):
                        if amt := MedicalTextNormalizer.parse_amount(tok):
                            return amt
        return table_total

    @staticmethod
    def _extract_diagnoses(row_lines: list[str]) -> list[str]:
        """Extract one or more diagnoses from Diagnose(n) / Hauptdiagnose sections."""
        collected: list[str] = []
        capturing = False
        for line in row_lines:
            clean = line.strip()
            if not capturing:
                if m := _DIAG_HEADER_RE.match(clean):
                    capturing = True
                    if rest := m.group(1).strip():
                        collected.append(rest)
                continue
            if _DIAG_STOP_RE.match(clean) or len(collected) >= 5 or re.match(r"^\d{1,2}$", clean):
                break
            collected.append(clean)
        if not collected:
            return []
        joined = re.sub(r"\s+", " ", re.sub(r"\s*([,;:])\s*", r"\1 ", " ".join(collected))).strip(" ;,")
        if ";" in joined:
            return [p.strip(" ,;") for p in joined.split(";") if p.strip(" ,;")]
        parts = [c.strip(" ,;") for c in collected if c.strip(" ,;")]
        if len(parts) > 1 and any(parts[i].endswith(",") or parts[i + 1][0].islower() for i in range(len(parts) - 1)):
            return [joined]
        return parts

    @staticmethod
    def _extract_recipient(row_lines: list[str], full_text: str) -> str | None:
        """Extract patient / recipient name."""
        if m := _PATIENT_RE.search(full_text):
            raw = re.sub(r"\s+", " ", m.group(1)).strip(" ,;:")
            if "," in raw:
                p0, p1 = [p.strip() for p in raw.split(",", 1)]
                if p0 and p1:
                    raw = f"{p1} {p0}"
            return raw.title() if raw.isupper() else raw
        for idx, line in enumerate(row_lines[:20]):
            if line.strip().lower() in ("herrn", "herr", "frau", "hen'n") and idx + 1 < len(row_lines):
                cand = re.split(r"\b(?:Telefon|Fax|Rechnung|Datum|Bitte|Bankverbindung)\b", row_lines[idx + 1])[0].strip()
                if 4 <= len(cand) <= 40:
                    return cand.replace("Sur!", "Suri").replace("Sure", "Suri")
        return None
