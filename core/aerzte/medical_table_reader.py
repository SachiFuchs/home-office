"""Coordinate-based PyMuPDF table reader for German medical, dental and lab invoices (GOAE/GOZ)."""

from __future__ import annotations

import logging
import re
from decimal import Decimal
from itertools import pairwise
from typing import Any

from core.aerzte.medical_text_normalizer import MedicalTextNormalizer

logger = logging.getLogger(__name__)

_HEADER_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("date", re.compile(r"^(?:datum|dotu\w*|behandlungsdatum)$", re.IGNORECASE)),
    ("region", re.compile(r"^(?:region|zahn|zähne)$", re.IGNORECASE)),
    ("quantity", re.compile(r"^(?:anz\.?|anzahl)$", re.IGNORECASE)),
    ("code", re.compile(r"^(?:nr\.?|ziffer(?:/leistung)?|position|pos\.?|gop|geb\.?-?nr\.?)$", re.IGNORECASE)),
    ("description", re.compile(r"^(?:leistungsbeschreibung(?:/auslagen)?|bezeichnung|beschreibung|besc\w+bung|leistung|leistungsbezeichnung|leistungstext|text|material)$", re.IGNORECASE)),
    ("reason", re.compile(r"^(?:bgr\.?|begr\.?|bes\.?k\.?)$", re.IGNORECASE)),
    ("base_value", re.compile(r"^(?:wert|einfach|einfachsatz)$", re.IGNORECASE)),
    ("factor", re.compile(r"^(?:faktor|fakt\.?|fa[mki]\w*or|satz)$", re.IGNORECASE)),
    ("amount", re.compile(r"^(?:betrag|eur|euro|summe)$", re.IGNORECASE)),
)
_STOP_PREFIXES: tuple[str, ...] = (
    "zwischensumme", "übertrag", "rechnungsbetrag", "zu zahlender betrag", "gesamtsumme", "nettobetrag",
    "summe material", "betrag material", "unsere bankverbindung", "bankverbindung", "kontoinhaber",
    "bitte überweisen", "bitte begleichen", "bitte beachten", "mit freundlichen", "gemäß §",
    "diese rechnung", "diese liquidation", "der rechnungsbetrag", "bgr.", "weitere ausführung", "seite ", "health coevo",
)
_AUFTRAG_RE = re.compile(r"Auftrag\s+([A-Za-z0-9/-]+)\s+vom\s+(\d{1,2}\.\d{1,2}\.\d{2,4})", re.IGNORECASE)
_BEHANDLUNG_RE = re.compile(r"Behandlungsdatum\s+(\d{1,2}\.\d{1,2}\.\d{2,4})", re.IGNORECASE)
_CODE_FACTOR_GLUE_RE = re.compile(r"^([AÄ]?\d{1,4})(\d[.,]\d{3})$")
_MATERIAL_CODE_RE = re.compile(r"^(?:MAT|VM|999998|§\s*10\s*GOÄ|SEPTAL|AUSL\w*)$", re.IGNORECASE)
_NOISE_RE = re.compile(r"^[\"'`^~*•·.,;:_\\/|=%-]+$")


class MedicalTableReader:
    """Extracts line-item positions and summary subtotals from medical invoice PDF pages."""

    def read_pages(self, pages: list[Any], *, default_date: str | None = None) -> dict[str, Any]:
        """Parse all invoice position tables across pages into normalized positions & totals."""
        state: dict[str, Any] = {
            "positions": [], "current": None, "active_date": default_date, "order_number": None,
            "subtotal_honorarium": None, "material_costs": None, "table_total": None, "in_material_appendix": False,
        }
        for page in pages:
            rows = MedicalTextNormalizer.extract_page_rows(page)
            if len(rows) < 3:
                continue
            if self._is_done_and_not_material(rows, state):
                break
            if abs(slope := self._estimate_header_skew(rows)) > 0.008:
                rows = MedicalTextNormalizer.extract_page_rows(page, deskew_slope=slope)
            self._read_single_page(rows, state)
        if known_dates := [p["date"] for p in state["positions"] if p.get("date")]:
            for pos in state["positions"]:
                pos["date"] = pos.get("date") or known_dates[0]
        return {k: state[k] for k in ("positions", "order_number", "subtotal_honorarium", "material_costs", "table_total")}

    def _read_single_page(self, rows: list[tuple[float, list[tuple[Any, ...]]]], state: dict[str, Any]) -> None:
        """Scan visual rows on one PDF page, detecting table headers and consuming items."""
        bounds: dict[str, tuple[float, float]] | None = None
        is_material, idx = False, 0
        while idx < len(rows):
            y, rwords = rows[idx]
            line_text = " ".join(str(w[4]) for w in rwords).strip()
            low = line_text.lower()
            if "anlage material" in low:
                state["in_material_appendix"] = True
            if self._consume_summary_or_order(line_text, low, state):
                if bounds is not None and any(low.startswith(p) for p in _STOP_PREFIXES):
                    bounds = None
            elif detected := self._detect_header(rows, idx):
                bounds, skip_extra, is_mat = detected
                is_material = is_mat or state["in_material_appendix"]
                idx += skip_extra
            elif bounds is not None:
                if (y > 760 and any(k in low for k in ("bankverbindung", "kontoinhaber", "seite ", "iban", "health coevo"))) or any(low.startswith(p) for p in _STOP_PREFIXES):
                    bounds = None
                else:
                    self._consume_table_row(rwords, line_text, bounds, state, is_material)
            idx += 1

    def _detect_header(self, rows: list[tuple[float, list[tuple[Any, ...]]]], idx: int) -> tuple[dict[str, tuple[float, float]], int, bool] | None:
        """Detect a medical invoice table header row and derive horizontal column bounds."""
        y0, rwords = rows[idx]
        combined, skip_extra = list(rwords), 0
        if idx + 1 < len(rows) and (rows[idx + 1][0] - y0) <= 13.0:
            nxt = rows[idx + 1][1]
            if any(any(p.match(str(w[4]).strip()) for _, p in _HEADER_PATTERNS) for w in nxt) and not any(
                MedicalTextNormalizer.parse_de_date(str(w[4])) or MedicalTextNormalizer.parse_amount(str(w[4])) for w in nxt
            ):
                combined, skip_extra = sorted([*rwords, *nxt], key=lambda w: w[0]), 1
        matched: list[tuple[str, float, float]] = []
        seen: set[str] = set()
        is_mat = False
        for w in combined:
            tok = str(w[4]).strip()
            for col, pat in _HEADER_PATTERNS:
                if col not in seen and pat.match(tok):
                    matched.append((col, float(w[0]), float(w[2])))
                    seen.add(col)
                    is_mat = is_mat or (tok.lower() == "material")
                    break
        if "amount" not in seen or len(matched) < 3 or not (seen & {"description", "code"}):
            return None
        matched.sort(key=lambda item: item[1])
        bounds = {
            col: (0.0 if i == 0 else (matched[i - 1][2] + x0) / 2.0, 900.0 if i == len(matched) - 1 else (x1 + matched[i + 1][1]) / 2.0)
            for i, (col, x0, x1) in enumerate(matched)
        }
        return bounds, skip_extra, is_mat

    def _consume_summary_or_order(self, line_text: str, low: str, state: dict[str, Any]) -> bool:
        """Handle Auftrag headers, subtotals and total rows; return True if consumed."""
        if m := _AUFTRAG_RE.search(line_text):
            state["order_number"] = m.group(1)
            state["active_date"] = MedicalTextNormalizer.parse_de_date(m.group(2)) or state["active_date"]
            return True
        if m := _BEHANDLUNG_RE.search(line_text):
            state["active_date"] = MedicalTextNormalizer.parse_de_date(m.group(1)) or state["active_date"]
            return True
        if "material- und laborkosten" in low and "summe" not in low:
            state["in_material_appendix"] = True
            return True
        if (amt := self._extract_trailing_amount(line_text)) is None:
            return False
        if "zwischensumme honorar" in low:
            state["subtotal_honorarium"] = amt
            return True
        if any(k in low for k in ("kosten für auslagen", "betrag material", "summe material")):
            state["material_costs"] = amt
            return True
        if any(k in low for k in ("rechnungsbetrag", "zu zahlender betrag", "gesamtsumme", "summe auftrag")) or low.startswith("summe "):
            if state["table_total"] is None or any(k in low for k in ("rechnungsbetrag", "zu zahlender", "gesamtsumme")):
                state["table_total"] = amt
            return True
        return low.startswith(("zwischensumme", "übertrag", "nettobetrag"))

    def _consume_table_row(
        self, rwords: list[tuple[Any, ...]], line_text: str,
        bounds: dict[str, tuple[float, float]], state: dict[str, Any], is_material: bool,
    ) -> None:
        """Route a table row to a new position or a description continuation."""
        if line_text.startswith("*") and self._extract_trailing_amount(line_text) is None:
            return
        cells = self._bucket_row_words(rwords, bounds)
        amount = MedicalTextNormalizer.parse_amount(cells.get("amount")) or self._fallback_amount(rwords, bounds)
        row_date = MedicalTextNormalizer.parse_de_date(cells.get("date")) or MedicalTextNormalizer.parse_de_date(cells.get("code"))
        if row_date:
            state["active_date"] = row_date
        if amount is not None:
            code, factor = self._extract_code_and_factor(cells)
            desc = " ".join(t for t in (cells.get("description") or "").split() if not _NOISE_RE.match(t))
            if not desc and not code:
                return
            pos: dict[str, Any] = {
                "date": row_date or state["active_date"], "code": code, "name": desc or (code or "Position"),
                "factor": factor, "quantity": self._parse_quantity(cells.get("quantity")), "amount": float(amount),
                "region": (cells.get("region") or "").strip() or None,
                "is_material": is_material or state["in_material_appendix"] or bool(code and _MATERIAL_CODE_RE.match(code)),
            }
            state["positions"].append(pos)
            state["current"] = pos
            return
        cur = state["current"]
        if cur is None:
            return
        if row_date and not cur.get("date"):
            cur["date"] = row_date
        if extra := " ".join(t for t in (cells.get("description") or "").split() if not _NOISE_RE.match(t)):
            base = str(cur["name"])
            cur["name"] = f"{base[:-1]}{extra}" if base.endswith("-") and extra[0].islower() else f"{base} {extra}".strip()

    @staticmethod
    def _bucket_row_words(rwords: list[tuple[Any, ...]], bounds: dict[str, tuple[float, float]]) -> dict[str, str]:
        """Assign each word box in a row to its nearest column using horizontal intervals."""
        cols, buckets = list(bounds.items()), {}
        for w in rwords:
            tok = str(w[4]).strip()
            if tok and tok != "€" and not _NOISE_RE.match(tok):
                mid = (float(w[0]) + float(w[2])) / 2.0
                buckets.setdefault(next((c for c, (lo, hi) in cols if lo <= mid < hi), cols[-1][0]), []).append(tok)
        return {k: " ".join(v).strip() for k, v in buckets.items()}

    @staticmethod
    def _fallback_amount(rwords: list[tuple[Any, ...]], bounds: dict[str, tuple[float, float]]) -> Decimal | None:
        """Check amount-column-adjacent tokens when OCR slightly shifted x coordinates."""
        lo, hi = bounds["amount"]
        return next((amt for w in reversed(rwords) if float(w[2]) >= lo - 25.0 and float(w[0]) <= hi + 25.0 and (amt := MedicalTextNormalizer.parse_amount(str(w[4])))), None)

    @staticmethod
    def _extract_code_and_factor(cells: dict[str, str]) -> tuple[str | None, float | None]:
        """Extract GOAE/GOZ code and factor, splitting OCR-glued '4202.300' tokens if present."""
        raw_code = re.sub(r"\s+", " ", re.sub(r"\.\s*H\s*[lI1]\b", ".H1", (cells.get("code") or "").strip())).strip()
        raw_factor = (cells.get("factor") or "").strip()
        factor = MedicalTextNormalizer.parse_factor(raw_factor)
        if factor is None and raw_code:
            for tok in raw_code.split():
                if m := _CODE_FACTOR_GLUE_RE.match(tok):
                    raw_code, factor = m.group(1), MedicalTextNormalizer.parse_factor(m.group(2))
                    break
        if factor is None and raw_factor:
            for part in reversed(raw_factor.split()):
                if m := _CODE_FACTOR_GLUE_RE.match(part):
                    raw_code, factor = raw_code or m.group(1), MedicalTextNormalizer.parse_factor(m.group(2))
                    break
                if (f := MedicalTextNormalizer.parse_factor(part)) is not None:
                    factor = f
                    break
        if raw_code and MedicalTextNormalizer.parse_de_date(raw_code):
            raw_code = ""
        return (raw_code or None), factor

    @staticmethod
    def _parse_quantity(raw: str | None) -> int | float:
        """Parse quantity cell (e.g. '1', '28', '1,00') with default 1."""
        if not raw:
            return 1
        cleaned = raw.strip().replace(",", ".")
        if re.match(r"^\d+(?:\.0+)?$", cleaned):
            return max(1, int(float(cleaned)))
        try:
            return val if 0 < (val := float(cleaned)) <= 999 else 1
        except ValueError:
            return 1

    @staticmethod
    def _estimate_header_skew(rows: list[tuple[float, list[tuple[Any, ...]]]]) -> float:
        """Estimate page scan tilt dy/dx when a table header splits vertically across two rows."""
        for (y0, r0), (y1, r1) in pairwise(rows):
            if not (4.5 < (y1 - y0) <= 18.0):
                continue
            lx = [float(w[0]) for w in r0 if any(p.match(str(w[4]).strip()) for _, p in _HEADER_PATTERNS)]
            rx = [float(w[0]) for w in r1 if any(p.match(str(w[4]).strip()) for _, p in _HEADER_PATTERNS)]
            if len(lx) >= 2 and len(rx) >= 2 and abs(dx := (sum(rx) / len(rx)) - (sum(lx) / len(lx))) >= 150.0:
                return (y1 - y0) / dx
        return 0.0

    @staticmethod
    def _is_done_and_not_material(rows: list[tuple[float, list[tuple[Any, ...]]]], state: dict[str, Any]) -> bool:
        """Stop before a duplicate-copy page once positions already reconcile with table_total."""
        total, positions = state.get("table_total"), state.get("positions") or []
        if total is None or not positions or "anlage material" in " ".join(" ".join(str(w[4]) for w in rw) for _, rw in rows[:10]).lower():
            return False
        return sum((Decimal(str(p["amount"])) for p in positions if p.get("amount") is not None), Decimal("0.00")).quantize(Decimal("0.01")) == total

    @staticmethod
    def _extract_trailing_amount(line_text: str) -> Decimal | None:
        """Return the last currency-like decimal amount on a summary line."""
        return next((amt for tok in reversed(line_text.replace("€", " ").replace("EUR", " ").split()) if (amt := MedicalTextNormalizer.parse_amount(tok))), None)
