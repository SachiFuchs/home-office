"""PDF text, date, token, and keyword extraction for the Index Client via PyMuPDF."""

from __future__ import annotations

import hashlib
import logging
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Any

import pymupdf

logger = logging.getLogger(__name__)

_DMY_RE = re.compile(r"\b(\d{1,2})\.(\d{1,2})\.(\d{2,4})\b")
_ISO_RE = re.compile(r"\b(20\d{2}|19\d{2})-(\d{2})-(\d{2})\b")
_DE_MONTH_MAP: dict[str, int] = {
    "januar": 1, "jan": 1, "februar": 2, "feb": 2, "märz": 3, "maerz": 3, "mrz": 3,
    "april": 4, "apr": 4, "mai": 5, "juni": 6, "jun": 6, "juli": 7, "jul": 7,
    "august": 8, "aug": 8, "september": 9, "sep": 9, "sept": 9,
    "oktober": 10, "okt": 10, "november": 11, "nov": 11, "dezember": 12, "dez": 12,
}
_WRITTEN_DE_RE = re.compile(
    r"\b(\d{1,2})\.?\s+(" + "|".join(_DE_MONTH_MAP.keys()) + r")\.?\s+(19\d{2}|20\d{2})\b",
    re.IGNORECASE,
)
_TOKEN_RE = re.compile(r"[a-zäöüß][a-zäöüß0-9-]{2,}", re.IGNORECASE)
_STOPWORDS: frozenset[str] = frozenset({
    "der", "die", "das", "und", "oder", "für", "fuer", "mit", "von", "vom", "zum", "zur",
    "den", "dem", "des", "ein", "eine", "einen", "einem", "einer", "ist", "sind", "war",
    "wird", "werden", "haben", "hat", "auf", "aus", "bei", "nach", "über", "ueber", "unter",
    "bitte", "sehr", "geehrte", "geehrter", "herr", "frau", "datum", "seite", "eur", "euro",
    "betrag", "summe", "gesamt", "iban", "bic", "tel", "fax", "www", "http", "https", "com",
    "gmbh", "mbh", "ag", "kg", "str", "straße", "strasse", "plz", "ort", "deutschland",
    "münchen", "muenchen", "sachindra", "suri", "ihre", "ihren", "ihrer", "unser", "unsere",
    "dieser", "diese", "dieses", "nicht", "auch", "noch", "nur", "wenn", "aber", "sowie",
})


class PdfTextExtractor:
    """Extracts text, metadata, date candidates, and learning tokens from a PDF."""

    def extract(self, pdf_path: Path, *, ignored_dates: list[str] | None = None) -> dict[str, Any]:
        """Read a PDF file and return text, SHA-256, dates, tokens, and suggested keywords."""
        raw_bytes = pdf_path.read_bytes()
        sha256 = hashlib.sha256(raw_bytes).hexdigest()
        pages_text: list[str] = []
        with pymupdf.open(stream=raw_bytes, filetype="pdf") as doc:
            page_count = len(doc)
            for page in doc:
                pages_text.append(page.get_text("text") or "")

        full_text = "\n".join(pages_text).strip()
        dates = self.extract_dates(full_text, ignored_dates=ignored_dates or [])
        tokens = self.extract_tokens(full_text)
        keywords = self.extract_keyword_suggestions(full_text)

        return {
            "sha256": sha256,
            "file_size": len(raw_bytes),
            "page_count": page_count,
            "has_text_layer": len(full_text) >= 15,
            "text": full_text,
            "text_excerpt": full_text[:1200],
            "dates": dates,
            "default_date": dates[0]["iso"] if dates else None,
            "learning_tokens": tokens[:80],
            "keyword_suggestions": keywords,
        }

    def extract_dates(self, text: str, *, ignored_dates: list[str] | None = None) -> list[dict[str, str]]:
        """Extract unique valid date candidates ordered by first appearance in text."""
        ignored = {d.strip() for d in (ignored_dates or []) if d.strip()}
        hits: list[tuple[int, str, str]] = []

        for m in _DMY_RE.finditer(text):
            iso = self._to_iso(int(m.group(3)), int(m.group(2)), int(m.group(1)))
            if iso:
                hits.append((m.start(), iso, m.group(0)))

        for m in _ISO_RE.finditer(text):
            iso = self._to_iso(int(m.group(1)), int(m.group(2)), int(m.group(3)))
            if iso:
                hits.append((m.start(), iso, m.group(0)))

        for m in _WRITTEN_DE_RE.finditer(text):
            month = _DE_MONTH_MAP.get(m.group(2).lower())
            if month:
                iso = self._to_iso(int(m.group(3)), month, int(m.group(1)))
                if iso:
                    hits.append((m.start(), iso, m.group(0)))

        hits.sort(key=lambda item: item[0])
        seen: set[str] = set()
        result: list[dict[str, str]] = []
        for _pos, iso, display in hits:
            if iso in seen or iso in ignored or display in ignored:
                continue
            seen.add(iso)
            result.append({"iso": iso, "display": display})
        return result[:12]

    def extract_tokens(self, text: str) -> list[str]:
        """Extract normalized frequency-ranked tokens for local TF-IDF similarity."""
        counts: Counter[str] = Counter()
        for match in _TOKEN_RE.finditer(text):
            tok = match.group(0).lower().strip("-")
            if len(tok) < 3 or tok in _STOPWORDS or tok.isdigit():
                continue
            counts[tok] += 1
        return [tok for tok, _ in counts.most_common(80)]

    def extract_keyword_suggestions(self, text: str) -> list[str]:
        """Suggest characteristic header/body phrases for 1-click rule learning."""
        suggestions: list[str] = []
        seen: set[str] = set()
        header_lines = [ln.strip() for ln in text.splitlines()[:18] if 3 <= len(ln.strip()) <= 64]
        for ln in header_lines:
            cleaned = re.sub(r"\s+", " ", ln).strip(" ·•|-:;,")
            if not cleaned or cleaned.lower() in seen:
                continue
            if sum(ch.isalpha() for ch in cleaned) < 4:
                continue
            seen.add(cleaned.lower())
            suggestions.append(cleaned)
            if len(suggestions) >= 6:
                break

        for tok in self.extract_tokens(text)[:10]:
            if tok not in seen and len(tok) >= 4:
                seen.add(tok)
                suggestions.append(tok)
            if len(suggestions) >= 12:
                break
        return suggestions

    @staticmethod
    def _to_iso(year: int, month: int, day: int) -> str | None:
        """Convert (year, month, day) into validated ISO YYYY-MM-DD or None."""
        if year < 100:
            year += 2000 if year <= 69 else 1900
        if year < 1950 or year > 2099:
            return None
        try:
            return date(year, month, day).isoformat()
        except ValueError:
            return None
