"""OCR-tolerant text, number, date, IBAN and visual row normalization for medical documents."""

from __future__ import annotations

import logging
import re
from datetime import date
from decimal import Decimal, InvalidOperation
from typing import Any

logger = logging.getLogger(__name__)

_DATE_FULL_RE = re.compile(r"^(\d{1,2})[.\s/](\d{1,2})[.\s/](\d{4})$")
_DATE_SHORT_RE = re.compile(r"^(\d{1,2})[.\s/](\d{1,2})[.\s/](\d{2})$")
_DE_AMOUNT_RE = re.compile(r"^-?\d{1,3}(?:\.\d{3})*,\d{2}$")
_DOT_AMOUNT_RE = re.compile(r"^-?\d+(?:\.\d{2})$")
_FACTOR_RE = re.compile(r"^(\d{1,2})[.,](\d{1,4})$")
_IBAN_CANDIDATE_RE = re.compile(r"\b((?:DE|0E|OE|AT|CH)[ \t]*[0-9A-Za-z]{2}(?:[ \t]*[0-9A-Za-z]{2,20}){1,6})\b")
_OCR_DIGIT_MAP: dict[str, str] = {"O": "0", "Q": "0", "D": "0", "I": "1", "L": "1", "Z": "2", "A": "4", "S": "5", "G": "6", "B": "8"}


class MedicalTextNormalizer:
    """Provides deterministic OCR cleanup, row grouping, and German value parsers."""

    @classmethod
    def extract_page_rows(
        cls, page: Any, *, y_tol: float = 4.5, deskew_slope: float = 0.0
    ) -> list[tuple[float, list[tuple[Any, ...]]]]:
        """Extract deduplicated visual rows with optional skew correction and OCR token merging."""
        deduped = cls._dedupe_words(page.get_text("words"))
        if abs(deskew_slope) > 1e-5:
            deduped = [
                (w[0], float(w[1]) - deskew_slope * float(w[0]), w[2], float(w[3]) - deskew_slope * float(w[0]), w[4], w[5], w[6], w[7])
                for w in deduped
            ]
        ordered = sorted(deduped, key=lambda w: (round(w[1], 1), round(w[0], 1)))
        rows: list[tuple[float, list[tuple[Any, ...]]]] = []
        for w in ordered:
            if not rows or abs(w[1] - rows[-1][0]) > y_tol:
                rows.append((float(w[1]), [w]))
            else:
                rows[-1][1].append(w)
        result: list[tuple[float, list[tuple[Any, ...]]]] = []
        for y, rwords in rows:
            rwords.sort(key=lambda w: w[0])
            merged = cls._merge_spaced_tokens(rwords)
            if merged:
                result.append((y, merged))
        return result

    @staticmethod
    def _dedupe_words(words: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
        """Remove duplicate OCR word boxes located at nearly identical coordinates."""
        seen: set[tuple[int, int, str]] = set()
        out: list[tuple[Any, ...]] = []
        for w in words:
            text = str(w[4]).strip()
            if not text:
                continue
            key = (round(float(w[0]) / 2.0), round(float(w[1]) / 2.0), text)
            if key not in seen:
                seen.add(key)
                out.append(w)
        return out

    @classmethod
    def _merge_spaced_tokens(cls, rwords: list[tuple[Any, ...]]) -> list[tuple[Any, ...]]:
        """Merge OCR-split single characters (e.g. 'D i a g n o s e n :' or '2 6.81')."""
        if len(rwords) < 2:
            return rwords
        merged: list[tuple[Any, ...]] = [rwords[0]]
        for nxt in rwords[1:]:
            cur = merged[-1]
            if cls._should_join_tokens(str(cur[4]), str(nxt[4]), float(nxt[0]) - float(cur[2])):
                merged[-1] = (cur[0], min(cur[1], nxt[1]), nxt[2], max(cur[3], nxt[3]), f"{cur[4]}{nxt[4]}", cur[5], cur[6], cur[7])
            else:
                merged.append(nxt)
        return merged

    @staticmethod
    def _should_join_tokens(left: str, right: str, gap: float) -> bool:
        """Decide whether two adjacent short OCR tokens belong to the same word or number."""
        if gap < -1.0 or gap > 4.2:
            return False
        if len(left) == 1 and len(right) == 1 and gap <= 3.8:
            if left.isalpha() and (right.isalpha() or right in (":", ".", ",", ";")):
                return True
            if (left.isdigit() and (right.isdigit() or right in (".", ","))) or (left in (".", ",") and right.isdigit()):
                return True
        if len(right) == 1 and gap <= 3.6:
            if left.isalpha() and len(left) >= 2 and (right.islower() or right in (":", ".", ",", ";")):
                return True
            if (re.match(r"^\d{2}\.\d{2}\.\d$", left) or re.match(r"^\d+[.,]\d*$", left)) and right.isdigit():
                return True
            if re.match(r"^\d+$", left) and right in (".", ","):
                return True
        if len(left) == 1 and gap <= 4.0:
            if left.isdigit() and (re.match(r"^\d[.,]\d{2}$", right) or (re.match(r"^\d{2}$", right) and gap <= 2.5)):
                return True
            if left == "I" and right.startswith(("ntraorale", "nfi")):
                return True
        return left.endswith((".", ",")) and bool(re.match(r"^\d+[.,]$", left)) and bool(re.match(r"^\d{1,3}$", right)) and gap <= 3.2

    @staticmethod
    def parse_de_date(raw: str | None) -> str | None:
        """Parse DD.MM.YYYY or DD.MM.YY (with OCR spacing tolerance) into ISO YYYY-MM-DD."""
        if not raw:
            return None
        s = re.sub(r"(\d)\s+(\d)", r"\1\2", re.sub(r"\s+", " ", raw.strip()).rstrip(".,;:"))
        if m := _DATE_FULL_RE.match(s):
            d, mo, y = int(m.group(1)), int(m.group(2)), int(m.group(3))
        elif m2 := _DATE_SHORT_RE.match(s):
            d, mo, yy = int(m2.group(1)), int(m2.group(2)), int(m2.group(3))
            y = 2000 + yy if yy <= 69 else 1900 + yy
        else:
            return None
        if not (1950 <= y <= 2100):
            return None
        try:
            return date(y, mo, d).isoformat()
        except ValueError:
            return None

    @staticmethod
    def parse_amount(raw: str | None) -> Decimal | None:
        """Parse German or OCR-dot currency amounts like '1.234,56 €', '148.08', '2 6.81'."""
        if not raw:
            return None
        s = raw.strip().replace("EUR", "").replace("€", "").strip()
        s = re.sub(r"(?<=[.,])\s+(?=\d)", "", re.sub(r"(?<=\d)\s+(?=[\d.,])", "", s))
        if _DE_AMOUNT_RE.match(s):
            norm = s.replace(".", "").replace(",", ".")
        elif _DOT_AMOUNT_RE.match(s):
            norm = s
        else:
            return None
        try:
            return Decimal(norm).quantize(Decimal("0.01"))
        except InvalidOperation:
            return None

    @staticmethod
    def parse_factor(raw: str | None) -> float | None:
        """Parse GOAE/GOZ multiplier like '2,300', '3.50', '1,1500' into float."""
        if not raw:
            return None
        m = _FACTOR_RE.match(re.sub(r"\s+", "", raw.strip()))
        if not m:
            return None
        try:
            val = float(Decimal(f"{m.group(1)}.{m.group(2)}"))
        except InvalidOperation:
            return None
        return round(val, 4) if 0.1 <= val <= 15.0 else None

    @classmethod
    def validate_iban(cls, iban: str | None) -> bool:
        """Validate an IBAN string using the ISO-13616 Mod-97 checksum."""
        if not iban:
            return False
        cleaned = re.sub(r"\s+", "", iban).upper()
        if not re.match(r"^[A-Z]{2}\d{2}[A-Z0-9]{11,30}$", cleaned) or (cleaned.startswith("DE") and len(cleaned) != 22):
            return False
        rearranged = cleaned[4:] + cleaned[:4]
        digits = "".join(str(ord(ch) - 55) if ch.isalpha() else ch for ch in rearranged)
        try:
            return int(digits) % 97 == 1
        except ValueError:
            return False

    @classmethod
    def extract_and_repair_iban(cls, text: str) -> tuple[str | None, bool]:
        """Extract an IBAN from text, applying deterministic OCR repair verified via Mod-97."""
        best_raw: str | None = None
        for m in _IBAN_CANDIDATE_RE.finditer(text):
            compact = re.sub(r"\s+", "", m.group(1)).upper()
            if compact.startswith(("0E", "OE")):
                compact = "DE" + compact[2:]
            if len(compact) < 15 or len(compact) > 34 or not compact.startswith(("DE", "AT", "CH")):
                continue
            if compact.startswith("DE") and len(compact) != 22:
                continue
            if cls.validate_iban(compact):
                return compact, True
            repaired = cls._repair_de_iban(compact)
            if repaired and cls.validate_iban(repaired):
                return repaired, True
            best_raw = best_raw or compact
        return best_raw, False

    @staticmethod
    def _repair_de_iban(compact: str) -> str | None:
        """Deterministically map common OCR letter-to-digit errors in a 22-char DE IBAN."""
        if not compact.startswith("DE") or len(compact) != 22:
            return None
        body = "".join(_OCR_DIGIT_MAP.get(ch, ch) for ch in compact[2:])
        return f"DE{body}" if body.isdigit() else None

    @staticmethod
    def clean_bic(raw: str | None) -> str | None:
        """Normalize and repair common OCR mistakes in a SWIFT/BIC code."""
        if not raw:
            return None
        s = re.sub(r"[^A-Za-z0-9]", "", raw).upper()
        if len(s) not in (8, 11):
            return None
        fixed = s[:6].replace("0", "O").replace("1", "I") + s[6:]
        return fixed if re.match(r"^[A-Z]{6}[A-Z0-9]{2}(?:[A-Z0-9]{3})?$", fixed) else None
