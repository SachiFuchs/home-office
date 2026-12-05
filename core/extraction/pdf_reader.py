"""PDF text extraction and lightweight regex-based invoice field hints."""

import re
from decimal import Decimal, InvalidOperation
from pathlib import Path

import pymupdf

_INVOICE_NO_RE = re.compile(
    r"(?:Rechnungs-?(?:Nr\.?|Nummer)|Beleg-?(?:Nr\.?|Nummer)|Invoice\s*No\.?)\s*[:#]?\s*([A-Za-z0-9./-]{3,30})",
    re.IGNORECASE,
)
_CUSTOMER_NO_RE = re.compile(
    r"(?:Kunden-?(?:Nr\.?|Nummer)|Patienten-?(?:Nr\.?|Nummer)|Kd\.?-?Nr\.?)\s*[:#]?\s*([A-Za-z0-9./-]{3,30})",
    re.IGNORECASE,
)
_AMOUNT_RE = re.compile(
    r"(?:Gesamtbetrag|Rechnungsbetrag|Endbetrag|Zu\s+zahlender\s+Betrag|Summe)\s*[:#]?\s*(?:EUR|€)?\s*([\d.]{1,10},\d{2})",
    re.IGNORECASE,
)


def extract_pdf_text(path: Path, max_pages: int = 5) -> str:
    """Extract plain text from up to `max_pages` of a PDF file."""
    if path.suffix.lower() != ".pdf" or not path.is_file():
        return ""
    try:
        with pymupdf.open(path) as doc:
            pages = [doc[i].get_text("text") for i in range(min(len(doc), max_pages))]
            return "\n".join(pages).strip()
    except (pymupdf.FileDataError, OSError, RuntimeError):
        return ""


def _parse_german_decimal(raw: str) -> Decimal | None:
    normalized = raw.replace(".", "").replace(",", ".")
    try:
        return Decimal(normalized)
    except InvalidOperation:
        return None


def extract_invoice_hints(text: str) -> dict[str, str | Decimal | None]:
    """Extract basic invoice_number, customer_number, and amount_total from PDF text."""
    if not text:
        return {"invoice_number": None, "customer_number": None, "amount_total": None}

    inv_match = _INVOICE_NO_RE.search(text)
    cust_match = _CUSTOMER_NO_RE.search(text)
    amt_match = _AMOUNT_RE.search(text)

    return {
        "invoice_number": inv_match.group(1).strip() if inv_match else None,
        "customer_number": cust_match.group(1).strip() if cust_match else None,
        "amount_total": _parse_german_decimal(amt_match.group(1)) if amt_match else None,
    }
