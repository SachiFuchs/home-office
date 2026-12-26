"""Deterministic hybrid metadata extractor (specialized parsers + generic invoice/doc parser)."""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core.aerzte.medical_invoice_parser import MedicalInvoiceParser
from core.versicherungen.universa_settlement_parser import UniversaSettlementParser

logger = logging.getLogger(__name__)

_INV_NO_RE = re.compile(
    r"(?:Rechnungs?-?(?:nummer|nr\.?)|Beleg-?(?:nummer|nr\.?)|RG-?Nr\.?|Invoice\s*(?:No\.?|#))"
    r"[ \t]*[:.#]?[ \t]*([A-Z0-9][A-Z0-9./\-]{2,28})",
    re.IGNORECASE,
)
_CUST_NO_RE = re.compile(
    r"(?:Kunden-?(?:nummer|nr\.?)|Vertrags-?(?:nummer|nr\.?)|Patienten-?(?:nummer|nr\.?)|"
    r"Versicherungsnummer|Policen-?Nr\.?|Aktenzeichen|Buchungszeichen|Kassenzeichen)"
    r"[ \t]*[:.#]?[ \t]*([A-Z0-9][A-Z0-9./\-]{2,30})",
    re.IGNORECASE,
)
_TOTAL_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(
        r"(?:Gesamtbetrag|Rechnungsbetrag|Endbetrag|Zu\s+zahlender\s+Betrag|Zahlbetrag|Bruttobetrag|Forderung)"
        r"[^\n\d]{0,24}(?:EUR|€)?\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+,[0-9]{2})",
        re.IGNORECASE,
    ),
    re.compile(
        r"(?:Summe|Gesamt)\s*(?:EUR|€)?\s*[:.]?\s*([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+,[0-9]{2})",
        re.IGNORECASE,
    ),
)
_DUE_RE = re.compile(
    r"(?:Fällig(?:keit)?(?:\s+am|\s+bis)?|Zahlbar\s+bis|Zahlungsziel|bis\s+spätestens)"
    r"[ \t]*[:.]?[ \t]*(\d{1,2}\.\d{1,2}\.\d{2,4})",
    re.IGNORECASE,
)
_IBAN_RE = re.compile(r"\b([A-Z]{2}\d{2}(?:[ \t]?\d{4}){4}[ \t]?\d{2})\b")
_LINE_ITEM_RE = re.compile(
    r"^\s*(?:(\d{1,3})\.?\s+)?([A-Za-zÄÖÜäöüß][^\n]{4,70}?)\s+"
    r"(?:(\d+(?:,\d+)?)\s*(?:x|Stk\.?|St\.?|Std\.?|h)?\s+)?"
    r"([0-9]{1,3}(?:\.[0-9]{3})*,[0-9]{2}|[0-9]+,[0-9]{2})(?:\s*(?:€|EUR|CHF|USD|\d{1,2}%|[·•?*AB]))?\s*$"
)
_SKIP_ITEM_WORDS = (
    "gesamt", "summe", "mwst", "ust", "mehrwertsteuer", "umsatzsteuer",
    "netto", "brutto", "zwischensumme", "endbetrag", "rechnungsbetrag",
    "zahlbetrag", "übertrag", "skonto", "rabatt",
)


class DocumentMetadataExtractor:
    """Extracts structured document metadata via specialized parsers or generic local heuristics."""

    def __init__(self) -> None:
        """Initialize reusable specialized domain parsers."""
        self._medical = MedicalInvoiceParser()
        self._universa = UniversaSettlementParser()

    def extract(
        self,
        pdf_path: Path,
        text: str,
        *,
        target_relpath: str = "",
    ) -> dict[str, Any]:
        """Extract structured metadata (`sender`, `invoice_number`, `customer_number`, `line_items`, ...)."""
        rel_lower = target_relpath.strip().lower()

        if rel_lower.startswith("versicherungen/universa") or "detaillierte erläuterung zur leistungsabrechnung" in text.lower():
            parsed_uni = self._try_universa(pdf_path)
            if parsed_uni is not None:
                return parsed_uni

        if rel_lower.startswith("aerzte") and self._looks_like_invoice(text):
            parsed_med = self._try_medical(pdf_path)
            if parsed_med is not None:
                return parsed_med

        return self._extract_generic(text)

    def _try_universa(self, pdf_path: Path) -> dict[str, Any] | None:
        """Delegate to UniversaSettlementParser for uniVersa Leistungsabrechnungen."""
        parsed = self._universa.parse_file(pdf_path)
        if not parsed:
            return None
        summary = parsed.get("summary") or {}
        items = [
            {
                "description": str(p.get("description") or "").strip(),
                "quantity": 1,
                "unit_price": p.get("invoice_amount"),
                "total": p.get("reimbursed_amount") if p.get("reimbursed_amount") is not None else p.get("invoice_amount"),
            }
            for p in (parsed.get("positions") or [])
            if p.get("description")
        ]
        return {
            "parser_used": "universa_settlement_parser",
            "doc_category": "insurance",
            "sender": "uniVersa Krankenversicherung",
            "invoice_number": parsed.get("settlement_number"),
            "customer_number": parsed.get("policy_number"),
            "amount_total": summary.get("reimbursed_amount") or summary.get("submitted_amount"),
            "currency": "EUR",
            "due_date": None,
            "iban": None,
            "line_items": items[:50],
        }

    def _try_medical(self, pdf_path: Path) -> dict[str, Any] | None:
        """Delegate to MedicalInvoiceParser for medical/dental/lab invoices."""
        try:
            parsed = self._medical.parse_file(pdf_path)
        except (OSError, RuntimeError, ValueError) as exc:
            logger.debug("MedicalInvoiceParser übersprungen: %s", exc)
            return None
        if not parsed or parsed.get("empty_text"):
            return None
        issuer = parsed.get("issuer") or {}
        items = [
            {
                "description": " ".join(
                    p for p in [str(pos.get("code") or ""), str(pos.get("description") or "")] if p
                ).strip(),
                "quantity": pos.get("quantity") or 1,
                "unit_price": pos.get("single_amount"),
                "total": pos.get("amount"),
            }
            for pos in (parsed.get("positions") or [])
            if pos.get("description") or pos.get("code")
        ]
        return {
            "parser_used": "medical_invoice_parser",
            "doc_category": "medical",
            "sender": issuer.get("name"),
            "invoice_number": parsed.get("invoice_number"),
            "customer_number": parsed.get("patient_number") or parsed.get("customer_number"),
            "amount_total": parsed.get("amount_total"),
            "currency": "EUR",
            "due_date": parsed.get("due_date"),
            "iban": issuer.get("iban"),
            "line_items": items[:50],
        }

    def _extract_generic(self, text: str) -> dict[str, Any]:
        """Deterministically extract common fields and simple line items from general documents."""
        inv_m = _INV_NO_RE.search(text)
        cust_m = _CUST_NO_RE.search(text)
        iban_m = _IBAN_RE.search(text)
        due_m = _DUE_RE.search(text)

        amount_total = self._extract_amount(text)
        category = self._classify_category(text, bool(inv_m or amount_total is not None))
        line_items = self._extract_line_items(text) if category in ("invoice", "receipt") else []

        return {
            "parser_used": "generic_local",
            "doc_category": category,
            "sender": self._extract_sender(text),
            "invoice_number": inv_m.group(1).strip() if inv_m else None,
            "customer_number": cust_m.group(1).strip() if cust_m else None,
            "amount_total": amount_total,
            "currency": "EUR",
            "due_date": self._parse_de_date(due_m.group(1)) if due_m else None,
            "iban": re.sub(r"\s+", "", iban_m.group(1)).upper() if iban_m else None,
            "line_items": line_items,
        }

    @staticmethod
    def _looks_like_invoice(text: str) -> bool:
        """Quick check whether text resembles a medical/general invoice."""
        low = text.lower()
        return any(k in low for k in ("rechnung", "privatliquidation", "honorar", "goä", "goz"))

    @staticmethod
    def _classify_category(text: str, has_invoice_signal: bool) -> str:
        """Classify generic document category from German keywords."""
        low = text.lower()
        for cat, keys in (
            ("payslip", ("verdienstnachweis", "entgeltabrechnung", "lohnabrechnung")),
            ("notice", ("bescheid", "finanzamt", "landratsamt")),
            ("contract", ("vertrag", "nachtrag", "police")),
            ("statement", ("kontoauszug", "jahresinformation", "depotauszug")),
            ("receipt", ("quittung", "kassenbon")),
        ):
            if any(k in low for k in keys):
                return cat
        return "invoice" if ("rechnung" in low or has_invoice_signal) else "other"

    @staticmethod
    def _extract_sender(text: str) -> str | None:
        """Pick the first plausible company/institution header line as sender."""
        skip = ("seite ", "datum", "rechnungsnummer", "kundennummer")
        for line in text.splitlines()[:12]:
            cleaned = re.sub(r"\s+", " ", line).strip(" ·•|-:;,>")
            if 4 <= len(cleaned) <= 75 and sum(ch.isalpha() for ch in cleaned) >= 4 and not cleaned.lower().startswith(skip):
                return cleaned
        return None

    @staticmethod
    def _extract_amount(text: str) -> float | None:
        """Extract German-formatted total monetary amount as float."""
        for pattern in _TOTAL_PATTERNS:
            matches = list(pattern.finditer(text))
            if matches:
                raw = matches[-1].group(1).replace(".", "").replace(",", ".")
                try:
                    return float(Decimal(raw).quantize(Decimal("0.01")))
                except InvalidOperation:
                    continue
        return None

    @staticmethod
    def _parse_de_date(raw: str) -> str | None:
        """Parse `DD.MM.YYYY` or `DD.MM.YY` into ISO `YYYY-MM-DD`."""
        parts = raw.split(".")
        if len(parts) != 3:
            return None
        try:
            d, m, y = int(parts[0]), int(parts[1]), int(parts[2])
            if y < 100:
                y += 2000 if y <= 69 else 1900
            return date(y, m, d).isoformat()
        except ValueError:
            return None

    @staticmethod
    def _extract_line_items(text: str) -> list[dict[str, Any]]:
        """Extract simple table-like invoice line items ending with a German price."""
        items: list[dict[str, Any]] = []
        for line in text.splitlines():
            m = _LINE_ITEM_RE.match(line)
            if not m:
                continue
            desc = re.sub(r"\s+", " ", m.group(2)).strip(" -|")
            low_desc = desc.lower()
            if len(desc) < 4 or any(w in low_desc for w in _SKIP_ITEM_WORDS):
                continue
            raw_amt = m.group(4).replace(".", "").replace(",", ".")
            try:
                total = float(Decimal(raw_amt).quantize(Decimal("0.01")))
            except InvalidOperation:
                continue
            qty = float(m.group(3).replace(",", ".")) if m.group(3) else 1.0
            unit = round(total / qty, 2) if qty > 0 else total
            items.append({"description": desc, "quantity": qty, "unit_price": unit, "total": total})
            if len(items) >= 30:
                break
        return items
