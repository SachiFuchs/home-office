"""Coordinate-based PyMuPDF table reader for uniVersa 2026+ Leistungsabrechnung detail pages."""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

logger = logging.getLogger(__name__)

_AMOUNT_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d{2}$")
_BELEG_RE = re.compile(r"^B/\d{2}/\d+$")
_PERIOD_SINGLE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})$")
_PERIOD_RANGE_RE = re.compile(r"^(\d{2})\.(\d{2})\.-(\d{2})\.(\d{2})\.(\d{4})$")
_PERIOD_FULL_RANGE_RE = re.compile(r"^(\d{2})\.(\d{2})\.(\d{4})-(\d{2})\.(\d{2})\.(\d{4})$")
_NOTE_CODE_RE = re.compile(r"^([A-Z]?\d{2,4}):$")
_INSURED_RE = re.compile(r"^.+,\s*geb\.\s*\d{2}\.\d{2}\.\d{4}$")
_NUMERIC_COLS: tuple[str, ...] = (
    "invoice_amount", "invoice_share", "corrected_amount", "deferred_amount",
    "reimbursable_amount", "tariff_own_share", "deductible_amount", "reimbursed_amount",
)
_HEADER_TO_COL: tuple[tuple[str, str], ...] = (
    ("beleg-", "receipt_number"), ("belegbezeichnung", "description"),
    ("behandlung", "treatment_period"), ("rechnungs-", "invoice_amount"),
    ("tarif", "tariff"), ("rechnungs-", "invoice_share"),
    ("korrigiert", "corrected_amount"), ("zurück-", "deferred_amount"),
    ("erstattungs-", "reimbursable_amount"), ("tariflicher", "tariff_own_share"),
    ("selbstbe-", "deductible_amount"), ("erstattungs-", "reimbursed_amount"),
)


class UniversaTableReader:
    """Reads the 12-column landscape settlement table from uniVersa 2026+ PDF pages."""

    def read_pages(self, pages: list[Any]) -> tuple[list[dict[str, Any]], dict[str, Decimal | None]]:
        """Extract all positions (with annotations) and summary totals from landscape pages."""
        state: dict[str, Any] = {
            "positions": [], "person": None, "pos": None, "note": None, "pending_title": None,
            "summary": {
                "submitted_amount": None, "tariff_benefit_amount": None,
                "offset_amount": None, "payout_amount": None, "deductible_total": None,
            },
        }
        for page in pages:
            bounds: dict[str, tuple[float, float]] | None = None
            in_table = False
            for y, rwords in self._group_page_rows(page):
                line_text = " ".join(w[4] for w in rwords).strip()
                if y > 520 or line_text.startswith(("Detaillierte Erläuterung", "Krankenversicherung:")):
                    continue
                if "Belegbezeichnung" in line_text:
                    bounds, in_table = self._detect_column_bounds(rwords), False
                    continue
                if bounds is None:
                    continue
                if not in_table:
                    in_table = True
                    if rwords[0][4].lower() == "nummer":
                        continue
                self._consume_row(rwords, line_text, bounds, state)
        self._flush_note(state)
        return state["positions"], state["summary"]

    @staticmethod
    def parse_de_decimal(raw: str | None) -> Decimal | None:
        """Parse a German formatted amount like '2.428,87' or '-474,85' into Decimal."""
        if not raw:
            return None
        cleaned = raw.strip().replace(" ", "")
        if not _AMOUNT_RE.match(cleaned):
            return None
        try:
            return Decimal(cleaned.replace(".", "").replace(",", ".")).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

    @staticmethod
    def parse_period(raw: str | None) -> tuple[str | None, str | None]:
        """Parse a treatment date or range ('23.12.2025' or '13.11.-05.12.2025') into ISO dates."""
        if not raw:
            return None, None
        s = raw.strip()
        if m := _PERIOD_SINGLE_RE.match(s):
            iso = date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
            return iso, iso
        if m := _PERIOD_RANGE_RE.match(s):
            y2, m1, d1, m2, d2 = int(m.group(5)), int(m.group(2)), int(m.group(1)), int(m.group(4)), int(m.group(3))
            return date(y2 - 1 if m1 > m2 else y2, m1, d1).isoformat(), date(y2, m2, d2).isoformat()
        if m := _PERIOD_FULL_RANGE_RE.match(s):
            return (
                date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat(),
                date(int(m.group(6)), int(m.group(5)), int(m.group(4))).isoformat(),
            )
        return None, None

    def _consume_row(
        self, rwords: list[tuple[Any, ...]], line_text: str, bounds: dict[str, tuple[float, float]], state: dict[str, Any]
    ) -> None:
        """Route a single visual table row to summary, person header, position, or annotation."""
        if self._consume_summary_row(rwords, line_text, bounds, state):
            return
        if rwords[0][0] < 70 and _INSURED_RE.match(line_text):
            self._flush_note(state)
            state["person"] = line_text
            return

        col_cells: dict[str, list[str]] = {}
        for w in rwords:
            col_cells.setdefault(self._assign_word_to_col(w, bounds), []).append(w[4])
        col_text = {k: " ".join(v).strip() for k, v in col_cells.items()}

        is_beleg = bool(col_text.get("receipt_number") and _BELEG_RE.match(col_text["receipt_number"]))
        is_cont = (
            not is_beleg and state["pos"] is not None
            and bool(col_text.get("treatment_period")) and self.parse_period(col_text["treatment_period"])[0] is not None
            and bool(col_text.get("tariff"))
        )
        if is_beleg or is_cont:
            self._flush_note(state)
            d_from, d_to = self.parse_period(col_text.get("treatment_period"))
            pos: dict[str, Any] = {
                "receipt_number": col_text["receipt_number"] if is_beleg else state["pos"]["receipt_number"],
                "insured_person": state["person"],
                "description": col_text.get("description") or (state["pos"]["description"] if is_cont else None),
                "treatment_period": col_text.get("treatment_period"),
                "treatment_date_from": d_from, "treatment_date_to": d_to,
                "tariff": col_text.get("tariff"), "is_continuation": is_cont,
                "annotations": [],
            }
            for nc in _NUMERIC_COLS:
                val = self.parse_de_decimal(col_text.get(nc))
                pos[nc] = float(val) if val is not None else None
            pos["is_cancellation"] = bool(
                (pos["invoice_amount"] is not None and pos["invoice_amount"] < 0)
                or (pos["invoice_share"] is not None and pos["invoice_share"] < 0)
            )
            state["positions"].append(pos)
            state["pos"] = pos
            return

        if state["pos"] is not None:
            self._consume_annotation_row(rwords, line_text, state)

    def _consume_summary_row(
        self, rwords: list[tuple[Any, ...]], line_text: str, bounds: dict[str, tuple[float, float]], state: dict[str, Any]
    ) -> bool:
        """Consume footer/summary rows and return True if handled."""
        summary = state["summary"]
        if line_text.startswith("Gesamtsumme für "):
            self._flush_note(state)
            for w in rwords:
                if self._assign_word_to_col(w, bounds) == "deductible_amount" and _AMOUNT_RE.match(w[4]):
                    summary["deductible_total"] = self.parse_de_decimal(w[4])
            return True
        if line_text.startswith("Gesamtsumme:"):
            self._flush_note(state)
            for w in rwords:
                col = self._assign_word_to_col(w, bounds)
                if col == "invoice_amount" and _AMOUNT_RE.match(w[4]):
                    summary["submitted_amount"] = self.parse_de_decimal(w[4])
                elif col == "reimbursed_amount" and _AMOUNT_RE.match(w[4]):
                    summary["tariff_benefit_amount"] = self.parse_de_decimal(w[4])
            return True
        if line_text.startswith("Offene Forderung"):
            self._flush_note(state)
            if m_off := re.search(r"-\s*([0-9.]+,[0-9]{2})", line_text):
                summary["offset_amount"] = self.parse_de_decimal(m_off.group(1))
            return True
        if line_text.startswith("Auszahlungsbetrag"):
            self._flush_note(state)
            m_pay = re.search(r"(-?\d{1,3}(?:\.\d{3})*,\d{2})", line_text)
            summary["payout_amount"] = self.parse_de_decimal(m_pay.group(1)) if m_pay else Decimal("0.00")
            return True
        return False

    def _consume_annotation_row(self, rwords: list[tuple[Any, ...]], line_text: str, state: dict[str, Any]) -> None:
        """Attach an explanation/annotation row onto the active position."""
        if rwords[0][0] < 115:
            self._flush_note(state)
            if m_code := _NOTE_CODE_RE.match(rwords[0][4]):
                rest = " ".join(w[4] for w in rwords[1:]).strip()
                state["note"] = {"code": m_code.group(1), "title": state["pending_title"], "lines": [rest] if rest else []}
                state["pending_title"] = None
            elif line_text.startswith(("Information zur Position ", "Information zu den Positionen ")):
                state["pending_title"] = line_text
            else:
                state["pending_title"] = None
                state["note"] = {"code": None, "title": line_text, "lines": []}
        elif state["note"] is None:
            state["note"], state["pending_title"] = {"code": None, "title": state["pending_title"], "lines": [line_text]}, None
        else:
            state["note"]["lines"].append(line_text)

    @staticmethod
    def _flush_note(state: dict[str, Any]) -> None:
        """Finalize any in-progress position annotation."""
        note = state["note"]
        if note is not None and state["pos"] is not None:
            raw_text = " ".join(note["lines"])
            text = re.sub(r"\u00ad\s+", "", raw_text).replace("\u00ad", "")
            text = re.sub(r"([A-Za-zÄÖÜäöüß])-\s+([a-zäöüß])", r"\1\2", text)
            text = re.sub(r"\s+", " ", text).strip()
            if text or note["title"]:
                state["pos"]["annotations"].append({"code": note["code"], "title": note["title"], "text": text})
        state["note"] = None

    @staticmethod
    def _group_page_rows(page: Any) -> list[tuple[float, list[tuple[Any, ...]]]]:
        """Group PyMuPDF words into horizontal rows sorted top-to-bottom, left-to-right."""
        words = sorted(page.get_text("words"), key=lambda w: (round(w[1], 1), round(w[0], 1)))
        rows: list[tuple[float, list[tuple[Any, ...]]]] = []
        for w in words:
            if not rows or abs(w[1] - rows[-1][0]) > 3.2:
                rows.append((w[1], [w]))
            else:
                rows[-1][1].append(w)
        for _, rwords in rows:
            rwords.sort(key=lambda w: w[0])
        return rows

    @staticmethod
    def _detect_column_bounds(header_words: list[tuple[Any, ...]]) -> dict[str, tuple[float, float]] | None:
        """Derive horizontal column intervals dynamically from the 12-column table header row."""
        ordered = sorted(header_words, key=lambda w: w[0])
        matched: list[tuple[str, float, float]] = []
        idx = 0
        for prefix, col_name in _HEADER_TO_COL:
            found = None
            while idx < len(ordered):
                if ordered[idx][4].lower().startswith(prefix):
                    found = (col_name, float(ordered[idx][0]), float(ordered[idx][2]))
                    idx += 1
                    break
                idx += 1
            if found is None:
                return None
            matched.append(found)
        return {
            col_name: (
                0.0 if i == 0 else (matched[i - 1][2] + x0) / 2.0,
                900.0 if i == len(matched) - 1 else (x1 + matched[i + 1][1]) / 2.0,
            )
            for i, (col_name, x0, x1) in enumerate(matched)
        }

    @staticmethod
    def _assign_word_to_col(word: tuple[Any, ...], bounds: dict[str, tuple[float, float]]) -> str:
        """Map a word box to its column name using right-weighted anchor for numeric cells."""
        anchor = (word[0] + 2.0 * word[2]) / 3.0 if _AMOUNT_RE.match(word[4]) else (word[0] + word[2]) / 2.0
        for col, (lo, hi) in bounds.items():
            if lo <= anchor < hi:
                return col
        return "reimbursed_amount"
