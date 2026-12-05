"""Filename parser and canonical naming formatter."""

import re
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from core.naming.normalizer import ISSUER_ALIASES, normalize_issuer, replace_umlauts, slugify
from core.spec.document_types import DOC_TYPE_LABELS, FILENAME_TYPE_KEYWORDS, DocType
from core.spec.models import Issuer

_ISO_PREFIX_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})[\s_-]*(.*)$")
_CAM_PREFIX_RE = re.compile(r"^(\d{4})(\d{2})(\d{2})_\d{6}$")
_EMBEDDED_ISO_RE = re.compile(r"(20\d{2}-\d{2}-\d{2})")

# Words that add no extra meaning beyond the DocType itself
_REDUNDANT_TITLE_TOKENS = {
    "arzt",
    "aerzte",
    "arzt-rechnung",
    "arztrechnung",
    "rechnung",
    "rechung",
    "honorar",
    "honorare",
    "rezept",
    "befund",
    "sachindra",
    "andreas",
    "suri",
    "dr",
}


@dataclass
class ParsedFilename:
    """Intermediate result from parsing an existing filename."""

    doc_date: date | None
    date_precision: str
    doc_type: DocType
    doc_subtype: str | None
    issuer: Issuer | None
    title: str | None
    extension: str
    review_reasons: list[str]


def _try_parse_date(year: int, month: int, day: int) -> date | None:
    if not (1950 <= year <= 2027):
        return None
    try:
        return date(year, month, day)
    except ValueError:
        return None


def _extract_date(stem: str) -> tuple[date | None, str, str, list[str]]:
    reasons: list[str] = []
    if match := _ISO_PREFIX_RE.match(stem):
        y, m, d, rest = int(match.group(1)), int(match.group(2)), int(match.group(3)), match.group(4)
        parsed = _try_parse_date(y, m, d)
        if parsed is not None:
            return parsed, "day", rest, reasons
        reasons.append(f"invalid_date_prefix:{y:04d}-{m:02d}-{d:02d}")
        return None, "unknown", rest, reasons

    if match := _CAM_PREFIX_RE.match(stem):
        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
        parsed = _try_parse_date(y, m, d)
        if parsed is not None:
            reasons.append("camera_filename_needs_classification")
            return parsed, "day", "", reasons

    if match := _EMBEDDED_ISO_RE.search(stem):
        y, m, d = (int(p) for p in match.group(1).split("-"))
        parsed = _try_parse_date(y, m, d)
        if parsed is not None:
            rest = stem.replace(match.group(1), "").strip(" _-")
            return parsed, "day", rest, reasons

    reasons.append("missing_date")
    return None, "unknown", stem, reasons


def _classify_from_text(text: str, folder_hint: str | None = None) -> tuple[DocType, str | None]:
    lowered = replace_umlauts(text).lower()
    for doc_type, subtype, keywords in FILENAME_TYPE_KEYWORDS:
        if any(kw in lowered for kw in keywords):
            return doc_type, subtype
    if folder_hint and "rezepte" in folder_hint.lower():
        return DocType.REZEPT, None
    return DocType.SONSTIGES, None


def _clean_title(rest: str, issuer: Issuer | None, doc_type: DocType) -> str | None:
    if not rest:
        return None
    cleaned = replace_umlauts(rest)
    # Remove issuer name fragments and known aliases if already captured
    if issuer is not None:
        aliases_for_issuer = [
            replace_umlauts(alias)
            for alias, (_, slug, _) in ISSUER_ALIASES.items()
            if slug == issuer.slug
        ]
        for alias in sorted(aliases_for_issuer, key=len, reverse=True):
            cleaned = re.sub(
                rf"(?<![A-Za-z0-9]){re.escape(alias)}(?![A-Za-z0-9])",
                " ",
                cleaned,
                flags=re.IGNORECASE,
            )
        for part in re.split(r"[\s-]+", issuer.slug):
            if len(part) >= 3:
                cleaned = re.sub(
                    rf"(?<![A-Za-z0-9])(?:dr\.?)?{re.escape(part)}(?![A-Za-z0-9])",
                    " ",
                    cleaned,
                    flags=re.IGNORECASE,
                )

    tokens = [t for t in re.split(r"[^A-Za-z0-9]+", cleaned) if t]
    kept = [t for t in tokens if t.lower() not in _REDUNDANT_TITLE_TOKENS]
    if not kept:
        return None
    # Avoid repeating the type label (e.g. "Rechnung", "Befund")
    type_label = DOC_TYPE_LABELS[doc_type].lower()
    kept = [t for t in kept if t.lower() != type_label]
    if not kept:
        return None
    return slugify(" ".join(kept))


def parse_existing_filename(path: Path, folder_hint: str | None = None) -> ParsedFilename:
    """Parse an existing health document filename into structured preliminary metadata."""
    is_dir = path.is_dir()
    stem = path.name if is_dir else path.stem
    ext = "" if is_dir else path.suffix.lower()

    doc_date, precision, rest, reasons = _extract_date(stem)
    doc_type, doc_subtype = _classify_from_text(stem, folder_hint=folder_hint)
    issuer = normalize_issuer(stem)
    title = _clean_title(rest, issuer, doc_type)

    if doc_type == DocType.SONSTIGES:
        reasons.append("unknown_doc_type")
    if issuer is None and doc_type in {DocType.RECHNUNG, DocType.REZEPT}:
        reasons.append("missing_issuer")

    return ParsedFilename(
        doc_date=doc_date,
        date_precision=precision,
        doc_type=doc_type,
        doc_subtype=doc_subtype,
        issuer=issuer,
        title=title,
        extension=ext,
        review_reasons=reasons,
    )


def format_canonical_filename(
    doc_date: date | None,
    doc_type: DocType,
    issuer: Issuer | None,
    title: str | None,
    extension: str,
) -> str:
    """Build canonical filename: YYYY-MM-DD__Typ__Aussteller-Slug[__Kurzbeschreibung].ext."""
    date_part = doc_date.isoformat() if doc_date else "0000-00-00"
    type_part = DOC_TYPE_LABELS[doc_type]
    issuer_part = issuer.slug if issuer else "Unbekannt"

    parts = [date_part, type_part, issuer_part]
    if title:
        title_slug = slugify(title)
        if title_slug and title_slug.lower() not in _REDUNDANT_TITLE_TOKENS and title_slug.lower() != type_part.lower():
            parts.append(title_slug)

    base = "__".join(parts)
    ext = extension.lower() if extension.startswith(".") or not extension else f".{extension.lower()}"
    return f"{base}{ext}"
