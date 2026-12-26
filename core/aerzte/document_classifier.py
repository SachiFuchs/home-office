"""Deterministic classifier for Aerzte documents (Dokumenttyp + Arztrechnung parsing & rules)."""

from __future__ import annotations

import logging
import re
from datetime import date
from pathlib import Path
from typing import Any

from core.aerzte.medical_invoice_parser import MedicalInvoiceParser
from core.aerzte.medical_invoice_rules import MedicalInvoiceRules

logger = logging.getLogger(__name__)

_FILENAME_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\b")
_INVOICE_TEXT_RE = re.compile(
    r"(?:rechnungs?-?(?:nummer|nr\.?|betrag|datum)|ärztliche\s+liquidation|gebührenrechnung|"
    r"zu\s+zahlender\s+betrag|zahlungserinnerung|\b[12]\.\s*mahnung\b|er(?:laube|iaube)\s+(?:ich|wir)\s+(?:mir|uns).*?zu\s+(?:berechnen|liquidieren))",
    re.IGNORECASE | re.DOTALL,
)
_INVOICE_NAME_RE = re.compile(
    r"(?:honorar|rechnung|rechung|mahnung|zahlungserinnerung|liquidation|ca[il]?cume[dt]|"
    r"(?:dr\.?\s*|dt\.?\s*|labor[\s\-]*)?stabl?er[\s\-]*labor|labor[\s\-]*(?:dr\.?\s*)?stabl?er|"
    r"labor[\s\-]*stadler|lmu[\s\-]*labor)",
    re.IGNORECASE,
)
_INSURANCE_NAME_RE = re.compile(r"(?:universa|leistungsinformation|leistungsabrechnung|krankenversicherung)", re.IGNORECASE)
_CERT_NAME_RE = re.compile(r"(?:krankschreibung|arbeitsunf[äa]higkeit|\bau\b|au-|\battest\b|impf?ausweis|implausweis|bescheinigung)", re.IGNORECASE)
_PRESCRIPTION_NAME_RE = re.compile(r"(?:rezept|tannacomp|cortiment|picoprep|shingrix|tremfya)", re.IGNORECASE)
_LAB_RESULT_NAME_RE = re.compile(r"(?:labordaten|laborbefund|labor\s+stuhl|hundegger\s*-\s*labor|labor-hundegger)", re.IGNORECASE)
_REPORT_NAME_RE = re.compile(
    r"(?:arztbrief|op[\s\-]*ber(?:ei|ie)cht|befund|stellungnahme|karteikarte|doku\s|dokumentation|"
    r"kernspin|langzeitblutdruck|h[öo]rtest|mrt|koloskopie-?bericht)",
    re.IGNORECASE,
)
_OTHER_NAME_RE = re.compile(r"(?:patienteninformation|patientenfragebogen|anleitung|zbfs|beiblatt)", re.IGNORECASE)


class DocumentClassifier:
    """Deterministically determines Dokumenttyp (doc_type) and parses medical invoices."""

    def __init__(self) -> None:
        """Initialize medical invoice parser and deterministic rules engine."""
        self._invoice_parser = MedicalInvoiceParser()
        self._invoice_rules = MedicalInvoiceRules()

    def classify(
        self,
        file_path: Path,
        relpath: str,
        *,
        fallback_date: str | None = None,
        fallback_title: str | None = None,
        fallback_author: str | None = None,
    ) -> dict[str, Any]:
        """Classify a medical document read-only and run invoice extraction+rules when applicable."""
        fname_date = self._parse_filename_date(file_path.name)
        eff_date = fname_date or fallback_date
        is_pdf = file_path.suffix.lower() == ".pdf"
        sample_text = self._read_sample_text(file_path) if is_pdf else ""

        doc_type = self._detect_doc_type(relpath, file_path.name, sample_text)
        if doc_type == "invoice" and is_pdf:
            try:
                parsed = self._invoice_parser.parse_file(file_path)
                return self._invoice_rules.apply(parsed, fallback_stem=file_path.stem, fallback_date=eff_date)
            except (OSError, RuntimeError, ValueError) as exc:
                logger.warning("Arztrechnung-Parser fehlgeschlagen (%s): %s", file_path.name, exc)

        issuer = {"name": fallback_author, "specialty": None, "iban": None} if fallback_author else None
        return {
            "doc_type": doc_type,
            "doc_subtype": None,
            "doc_date": eff_date,
            "date_precision": "day" if eff_date else "unknown",
            "title": fallback_title or file_path.stem,
            "issuer": issuer,
            "recipient": None,
            "needs_review": doc_type is None or (doc_type == "invoice"),
            "notes": None,
            "invoice": None,
        }

    def _detect_doc_type(self, relpath: str, filename: str, sample_text: str) -> str | None:
        """Determine doc_type using PDF text signals first, then filename and folder rules."""
        rel_low = relpath.replace("\\", "/").lower()
        name_low = filename.lower()
        text_low = sample_text.lower()

        if _INSURANCE_NAME_RE.search(name_low) or "leistungsabrechnung" in text_low:
            return "insurance_letter"
        if sample_text and _INVOICE_TEXT_RE.search(sample_text):
            return "invoice"
        if _CERT_NAME_RE.search(name_low) or "arbeitsunfähigkeitsbescheinigung" in text_low:
            return "certificate"
        if _LAB_RESULT_NAME_RE.search(name_low):
            return "lab_result"
        if _INVOICE_NAME_RE.search(name_low):
            return "invoice"
        if _PRESCRIPTION_NAME_RE.search(name_low) or "/rezepte/" in f"/{rel_low}":
            return "prescription"
        if "labor" in name_low and not sample_text:
            return "lab_result"
        if "labor" in name_low:
            return "lab_result"
        if _REPORT_NAME_RE.search(name_low):
            return "report"
        if _OTHER_NAME_RE.search(name_low):
            return "other"
        return None

    @staticmethod
    def _parse_filename_date(filename: str) -> str | None:
        """Extract valid leading YYYY-MM-DD date from filename (ignoring invalid placeholders)."""
        m = _FILENAME_DATE_RE.match(filename.strip())
        if not m:
            return None
        y, mo, d = int(m.group(1)), int(m.group(2)), int(m.group(3))
        if not (1950 <= y <= 2100):
            return None
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None

    @staticmethod
    def _read_sample_text(path: Path) -> str:
        """Read text from the first two PDF pages read-only for fast classification."""
        try:
            import pymupdf  # type: ignore[import-not-found]
        except ImportError:
            return ""
        try:
            with pymupdf.open(path) as doc:
                return "\n".join(doc[i].get_text("text") for i in range(min(2, len(doc))))
        except (OSError, RuntimeError, ValueError):
            return ""
