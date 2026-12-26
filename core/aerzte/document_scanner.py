"""Strictly read-only scanner linking original Aerzte documents into data/aerzte/documents.jsonl."""

from __future__ import annotations

import hashlib
import logging
import re
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from core.aerzte.document_classifier import DocumentClassifier
from core.aerzte.document_store import DocumentStore
from core.constants import (
    ALLOWED_DOCUMENT_EXTENSIONS,
    IGNORED_SCAN_DIRS,
    IGNORED_SCAN_FILES,
    SCHEMA_VERSION,
)

logger = logging.getLogger(__name__)

_PDF_DATE_RE = re.compile(r"^(?:D:)?(\d{4})(\d{2})?(\d{2})?")
_MAX_HASH_BYTES = 50 * 1024 * 1024


class DocumentScanner:
    """Scans a source directory strictly read-only and merges records into DocumentStore."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize scanner bound to `<home_dir>`."""
        self._store = DocumentStore(home_dir)
        self._classifier = DocumentClassifier()

    def scan(
        self,
        source_root: str | None = None,
        dry_run: bool = False,
        reparse: bool = False,
    ) -> dict[str, Any]:
        """Scan `source_root` (or configured path) without ever modifying source files."""
        cfg = self._store.load_config()
        root_str = source_root.strip() if isinstance(source_root, str) and source_root.strip() else cfg["source_root"]
        root_path = Path(root_str)
        if not root_path.exists() or not root_path.is_dir():
            raise FileNotFoundError(f"Dokumenten-Ordner nicht gefunden: {root_path}")

        existing_docs = self._store.load()
        by_id: dict[str, dict[str, Any]] = {str(d["doc_id"]): d for d in existing_docs if d.get("doc_id")}
        by_rel: dict[str, dict[str, Any]] = {
            str(d.get("source_relpath", "")).replace("\\", "/").lower(): d
            for d in existing_docs if d.get("source_relpath")
        }

        scanned_files = self._iter_allowed_files(root_path)
        inserted = updated = unchanged = reparsed = 0
        warnings: list[str] = []
        seen_ids: set[str] = set()

        for file_path in scanned_files:
            try:
                candidate = self._build_record(file_path, root_path)
            except OSError as exc:
                warnings.append(f"Datei nicht lesbar ({file_path.name}): {exc}")
                continue
            doc_id = candidate["doc_id"]
            rel_key = candidate["source_relpath"].lower()
            existing = by_id.get(doc_id) or by_rel.get(rel_key)
            if existing is None:
                by_id[doc_id] = by_rel[rel_key] = candidate
                seen_ids.add(doc_id)
                inserted += 1
            else:
                seen_ids.add(str(existing["doc_id"]))
                link_changed = self._refresh_link_fields(existing, candidate)
                reparse_changed = self._refresh_parsed_fields(existing, candidate) if reparse else False
                if reparse_changed:
                    reparsed += 1
                if link_changed or reparse_changed:
                    updated += 1
                else:
                    unchanged += 1

        all_docs = list(by_id.values())
        missing_on_disk = sum(
            1 for doc in all_docs
            if doc.get("doc_id") not in seen_ids and not Path(str(doc.get("source_path") or "")).is_file()
        )
        if not dry_run and (inserted > 0 or updated > 0 or not self._store.documents_path.exists()):
            self._store.save_all(all_docs)

        return {
            "ok": True, "source_root": str(root_path), "dry_run": dry_run, "reparse": reparse,
            "scanned_files": len(scanned_files), "inserted": inserted, "updated": updated,
            "reparsed": reparsed, "unchanged": unchanged, "missing_on_disk": missing_on_disk,
            "total_in_store": len(all_docs), "warnings": warnings,
        }

    def _iter_allowed_files(self, root_path: Path) -> list[Path]:
        """Recursively collect allowed document files while ignoring hidden/system folders."""
        collected: list[Path] = []

        def _walk(current: Path) -> None:
            try:
                entries = sorted(current.iterdir(), key=lambda p: p.name.lower())
            except OSError as exc:
                logger.warning("Verzeichnis nicht lesbar %s: %s", current, exc)
                return
            for item in entries:
                lower_name = item.name.lower()
                if item.is_dir():
                    if (
                        lower_name not in IGNORED_SCAN_DIRS
                        and not item.name.startswith(".")
                        and not lower_name.endswith((".app", ".template"))
                    ):
                        _walk(item)
                elif item.is_file() and lower_name not in IGNORED_SCAN_FILES and item.suffix.lower() in ALLOWED_DOCUMENT_EXTENSIONS:
                    collected.append(item)

        _walk(root_path)
        return collected

    def _build_record(self, file_path: Path, root_path: Path) -> dict[str, Any]:
        """Create an initial read-only metadata record with deterministic classification & invoice parsing."""
        relpath = file_path.relative_to(root_path).as_posix()
        st = file_path.stat()
        created_ts = getattr(st, "st_birthtime", st.st_ctime)
        now_iso = datetime.now(UTC).isoformat()

        pdf_meta = self._read_pdf_header(file_path) if file_path.suffix.lower() == ".pdf" else {}
        fallback_date, fallback_prec = self._resolve_doc_date(pdf_meta, st.st_mtime)
        hints = self._classifier.classify(
            file_path, relpath, fallback_date=fallback_date,
            fallback_title=pdf_meta.get("title") or file_path.stem, fallback_author=pdf_meta.get("author"),
        )
        doc_id = self._compute_doc_id(file_path, relpath, st.st_size, st.st_mtime_ns)
        return {
            "schema_version": SCHEMA_VERSION, "doc_id": doc_id,
            "source_path": str(file_path.resolve()), "source_relpath": relpath, "filename": file_path.name,
            "file_size": st.st_size, "file_extension": file_path.suffix.lower(),
            "file_created_at": datetime.fromtimestamp(created_ts, tz=UTC).isoformat(),
            "file_modified_at": datetime.fromtimestamp(st.st_mtime, tz=UTC).isoformat(),
            "doc_type": hints["doc_type"], "doc_subtype": hints["doc_subtype"],
            "doc_date": hints["doc_date"] or fallback_date,
            "date_precision": hints["date_precision"] if hints["doc_date"] else fallback_prec,
            "title": hints["title"] or file_path.stem, "issuer": hints["issuer"],
            "recipient": hints["recipient"], "needs_review": bool(hints["needs_review"]),
            "notes": hints["notes"], "billing_status": None, "billing_reference": None,
            "invoice": hints["invoice"], "imported_at": now_iso, "updated_at": now_iso,
        }

    @staticmethod
    def _refresh_link_fields(existing: dict[str, Any], candidate: dict[str, Any]) -> bool:
        """Update only read-only link/file fields on an existing record without touching edits."""
        changed = False
        for key in ("source_path", "source_relpath", "filename", "file_size", "file_modified_at"):
            if existing.get(key) != candidate.get(key):
                existing[key] = candidate[key]
                changed = True
        if changed:
            existing["updated_at"] = datetime.now(UTC).isoformat()
        return changed

    @staticmethod
    def _refresh_parsed_fields(existing: dict[str, Any], candidate: dict[str, Any]) -> bool:
        """Refresh deterministic classification & medical invoice fields while keeping user workflow edits."""
        cand_inv = candidate.get("invoice")
        prev_inv = existing.get("invoice") if isinstance(existing.get("invoice"), dict) else {}
        updates: dict[str, Any] = {}
        if isinstance(cand_inv, dict) and cand_inv.get("format_version"):
            merged_inv = dict(cand_inv)
            if prev_inv.get("payment_status") in ("open", "paid"):
                merged_inv["payment_status"] = prev_inv["payment_status"]
            if prev_inv.get("transaction_id"):
                merged_inv["transaction_id"] = prev_inv["transaction_id"]
            updates = {
                "doc_type": candidate["doc_type"], "doc_subtype": candidate["doc_subtype"],
                "doc_date": candidate["doc_date"], "date_precision": candidate["date_precision"],
                "title": candidate["title"], "issuer": candidate["issuer"], "recipient": candidate["recipient"],
                "needs_review": candidate["needs_review"], "invoice": merged_inv,
            }
            if not existing.get("notes") or existing.get("needs_review", True) or prev_inv.get("format_version"):
                updates["notes"] = candidate.get("notes")
        elif existing.get("doc_type") is None and candidate.get("doc_type") is not None:
            updates["doc_type"] = candidate["doc_type"]
            if candidate.get("doc_date"):
                updates["doc_date"] = candidate["doc_date"]
        else:
            return False

        changed = False
        for key, value in updates.items():
            if existing.get(key) != value:
                existing[key] = value
                changed = True
        if changed:
            existing["updated_at"] = datetime.now(UTC).isoformat()
        return changed

    @staticmethod
    def _compute_doc_id(path: Path, relpath: str, file_size: int, mtime_ns: int) -> str:
        """Compute deterministic `doc_<16-hex>` ID from file content (<=50 MB) or stat fallback."""
        if file_size <= _MAX_HASH_BYTES:
            try:
                hasher = hashlib.sha256()
                with path.open("rb") as fh:
                    for chunk in iter(lambda: fh.read(65536), b""):
                        hasher.update(chunk)
                return f"doc_{hasher.hexdigest()[:16]}"
            except OSError:
                pass
        return f"doc_{hashlib.sha256(f'{relpath}|{file_size}|{mtime_ns}'.encode()).hexdigest()[:16]}"

    @staticmethod
    def _read_pdf_header(path: Path) -> dict[str, str | None]:
        """Read lightweight PDF Info dict metadata if pymupdf is installed."""
        try:
            import pymupdf  # type: ignore[import-not-found]
        except ImportError:
            return {}
        try:
            with pymupdf.open(path) as doc:
                meta = doc.metadata or {}
                return {
                    "title": (meta.get("title") or "").strip() or None,
                    "author": (meta.get("author") or "").strip() or None,
                    "creation_date": meta.get("creationDate") or None,
                    "mod_date": meta.get("modDate") or None,
                }
        except (OSError, RuntimeError, ValueError):
            return {}

    @classmethod
    def _resolve_doc_date(cls, pdf_meta: dict[str, str | None], mtime: float) -> tuple[str, str]:
        """Pick document date from PDF metadata or fall back to file mtime."""
        for key in ("creation_date", "mod_date"):
            parsed, precision = cls._parse_pdf_date(pdf_meta.get(key))
            if parsed is not None:
                return parsed.isoformat(), precision
        return datetime.fromtimestamp(mtime, tz=UTC).date().isoformat(), "day"

    @staticmethod
    def _parse_pdf_date(raw: str | None) -> tuple[date | None, str]:
        """Parse a PDF date string such as 'D:20250510123000+02'00''."""
        if not raw or not isinstance(raw, str):
            return None, "unknown"
        match = _PDF_DATE_RE.match(raw.strip())
        if not match:
            return None, "unknown"
        year = int(match.group(1))
        month = int(match.group(2)) if match.group(2) else 1
        day = int(match.group(3)) if match.group(3) else 1
        if not (1950 <= year <= 2100):
            return None, "unknown"
        try:
            parsed = date(year, month, day)
        except ValueError:
            return None, "unknown"
        return parsed, ("day" if match.group(3) else ("month" if match.group(2) else "year"))
