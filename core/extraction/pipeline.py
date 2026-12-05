"""Directory scanner and non-destructive metadata extraction pipeline."""

import hashlib
from collections import Counter
from datetime import UTC, datetime
from pathlib import Path

from core.extraction.pdf_reader import extract_invoice_hints, extract_pdf_text
from core.naming.convention import format_canonical_filename, parse_existing_filename
from core.spec.document_types import DocType
from core.spec.models import HealthDocumentMeta, InvoiceDetails

_IGNORED_EXTENSIONS = {".zip", ".7z", ".rar"}
_IGNORED_DIR_NAMES = {".json", ".git", "__pycache__"}
_DICOM_DIR_MARKERS = ("mrt", "ct ")


def _is_dicom_unit(directory: Path) -> bool:
    name_lower = directory.name.lower()
    if any(marker in name_lower for marker in _DICOM_DIR_MARKERS):
        return True
    return (directory / "DICOMDIR").exists() or (directory / "viewer").is_dir()


def _compute_doc_id(path: Path) -> str:
    if path.is_dir():
        return hashlib.sha256(path.name.encode("utf-8")).hexdigest()[:16]
    hasher = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            hasher.update(chunk)
    return hasher.hexdigest()[:16]


def iter_source_entries(root: Path) -> list[Path]:
    """Collect document files and DICOM directory units, skipping .zip and .json dirs."""
    entries: list[Path] = []

    def _walk(current: Path) -> None:
        for item in sorted(current.iterdir(), key=lambda p: p.name.lower()):
            if item.is_dir():
                if item.name.lower() in _IGNORED_DIR_NAMES or item.name.startswith("."):
                    continue
                if _is_dicom_unit(item):
                    entries.append(item)
                else:
                    _walk(item)
            elif item.is_file():
                if item.suffix.lower() in _IGNORED_EXTENSIONS:
                    continue
                entries.append(item)

    _walk(root)
    return entries


def _build_document_meta(entry: Path, root: Path, extract_text: bool = True) -> HealthDocumentMeta:
    relpath = entry.relative_to(root).as_posix()
    folder_hint = entry.parent.name if entry.parent != root else None
    parsed = parse_existing_filename(entry, folder_hint=folder_hint)

    invoice_details: InvoiceDetails | None = None
    has_text = False
    if extract_text and entry.is_file() and entry.suffix.lower() == ".pdf":
        text = extract_pdf_text(entry, max_pages=3)
        has_text = bool(text)
        if parsed.doc_type == DocType.RECHNUNG:
            hints = extract_invoice_hints(text)
            invoice_details = InvoiceDetails(
                invoice_number=hints["invoice_number"],  # type: ignore[arg-type]
                customer_number=hints["customer_number"],  # type: ignore[arg-type]
                amount_total=hints["amount_total"],  # type: ignore[arg-type]
                is_reminder=(parsed.doc_subtype == "mahnung"),
            )

    if parsed.doc_type == DocType.RECHNUNG and invoice_details is None:
        invoice_details = InvoiceDetails(is_reminder=(parsed.doc_subtype == "mahnung"))

    canonical = format_canonical_filename(
        doc_date=parsed.doc_date,
        doc_type=parsed.doc_type,
        issuer=parsed.issuer,
        title=parsed.title,
        extension=parsed.extension,
    )

    confidence = 0.9 if not parsed.review_reasons else max(0.3, 0.85 - 0.2 * len(parsed.review_reasons))
    if has_text and invoice_details and invoice_details.amount_total is not None:
        confidence = min(1.0, confidence + 0.05)

    return HealthDocumentMeta(
        doc_id=_compute_doc_id(entry),
        doc_type=parsed.doc_type,
        doc_subtype=parsed.doc_subtype,
        doc_date=parsed.doc_date,
        date_precision=parsed.date_precision,  # type: ignore[arg-type]
        issuer=parsed.issuer,
        title=parsed.title,
        source_relpath=relpath,
        canonical_filename=canonical,
        is_directory_unit=entry.is_dir(),
        confidence=round(confidence, 2),
        needs_review=bool(parsed.review_reasons),
        review_reasons=parsed.review_reasons,
        extracted_at=datetime.now(UTC),
        invoice=invoice_details,
    )


def _deduplicate_canonical_names(metas: list[HealthDocumentMeta]) -> None:
    """Ensure canonical_filename is unique across all documents by appending __2, __3, etc."""
    counts: Counter[str] = Counter()
    for meta in metas:
        name = meta.canonical_filename
        counts[name] += 1
        if counts[name] > 1:
            p = Path(name)
            meta.canonical_filename = f"{p.stem}__{counts[name]}{p.suffix}"


def process_directory(
    root: Path,
    *,
    extract_text: bool = True,
    write_json_dir: Path | None = None,
    limit: int | None = None,
) -> list[HealthDocumentMeta]:
    """Scan `root`, build HealthDocumentMeta objects, and optionally write .json sidecars."""
    entries = iter_source_entries(root)
    if limit is not None:
        entries = entries[:limit]

    metas = [_build_document_meta(entry, root, extract_text=extract_text) for entry in entries]
    _deduplicate_canonical_names(metas)

    if write_json_dir is not None:
        write_json_dir.mkdir(parents=True, exist_ok=True)
        for meta in metas:
            stem = Path(meta.canonical_filename).stem
            target = write_json_dir / f"{stem}.json"
            target.write_text(meta.model_dump_json(indent=2), encoding="utf-8")

    return metas
