"""FastAPI router for Arbeit · BMW AG (overview, Altersteilzeit, contracts & payroll documents)."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import re
import tempfile
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from web.core_bridge import CoreBridge

DEFAULT_BMW_SOURCE_ROOT = Path(r"D:\Users\Sachindra\Documents\Arbeit\14 - BMW")
ALLOWED_DOC_EXTENSIONS = {".pdf"}
SCAN_SUBDIRS = ("", "Personal")

_DATE_PREFIX_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})\b")
_SWAPPED_DATE_RE = re.compile(r"^(\d{4})-(\d{2})-(\d{2})")
_YEAR_RE = re.compile(r"\b(20\d{2})\b")


class BmwDocPatchRequest(BaseModel):
    """Editable metadata fields for a BMW document (stored only in data/arbeit/)."""

    important: bool | None = None
    title: str | None = None
    category: str | None = None
    doc_type: str | None = None
    notes: str | None = None


def _atomic_write_json(path: Path, payload: dict[str, Any]) -> None:
    """Atomically write UTF-8 JSON to disk."""
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(prefix=f".{path.name}.", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            json.dump(payload, fh, ensure_ascii=False, indent=2)
            fh.write("\n")
        os.replace(tmp_name, path)
    except Exception:
        try:
            os.unlink(tmp_name)
        except OSError:
            pass
        raise


def _read_json(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else None
    except (OSError, json.JSONDecodeError):
        return None


def _resolve_bmw_paths(home_dir: Path) -> tuple[Path, Path]:
    base = home_dir / "data" / "arbeit"
    return base / "bmw_overview.json", base / "bmw_documents.json"


def _load_bmw_docs_payload(docs_file: Path, overview: dict[str, Any] | None) -> dict[str, Any]:
    data = _read_json(docs_file)
    if data is not None:
        return data
    src_root = str((overview or {}).get("source_root") or DEFAULT_BMW_SOURCE_ROOT)
    return {
        "schema_version": 1,
        "employer_id": "bmw",
        "employer_name": "BMW AG",
        "source_root": src_root,
        "updated_at": None,
        "documents": [],
    }


def _inspect_pdf(file_path: Path) -> tuple[int | None, bool]:
    """Return (page_count, is_encrypted) for a PDF without modifying it."""
    if file_path.suffix.lower() != ".pdf":
        return None, False
    try:
        import pymupdf

        with pymupdf.open(file_path) as doc:
            encrypted = bool(doc.needs_pass)
            pages = len(doc) if not encrypted else None
            return pages, encrypted
    except (ImportError, OSError, RuntimeError, ValueError):
        return None, True


def classify_bmw_document(filename: str) -> tuple[str, str, bool] | None:
    """Classify a BMW filename into (category, doc_type, important) or None to ignore non-important files."""
    if Path(filename).suffix.lower() not in ALLOWED_DOC_EXTENSIONS:
        return None
    nl = filename.lower()
    if "ticket" in nl or "boarding" in nl:
        return None

    # 1. Altersteilzeit (highest priority)
    if "altersteilzeit" in nl or "alterteilzeit" in nl or "atz" in nl:
        if "vertrag" in nl:
            return ("altersteilzeit", "atz_vertrag", True)
        if "informationsblatt" in nl:
            return ("altersteilzeit", "atz_infoblatt", True)
        if "rueckmeldung" in nl:
            return ("altersteilzeit", "atz_rueckmeldung", True)
        return ("altersteilzeit", "atz_info", True)

    # 2. Verträge & wesentliche Vertragsänderungen
    if "arbeitsvertrag" in nl or "vertragsangebot" in nl:
        return ("vertrag", "arbeitsvertrag", True)
    if any(k in nl for k in ("aenderung-35h", "arbeitszeitaenderung", "aenderungen-arbeitszeit")):
        return ("vertrag", "arbeitszeitaenderung", True)
    if "versetzung" in nl:
        return ("vertrag", "versetzung", True)
    if "ueberlassungsvertrag" in nl:
        return ("vertrag", "jobrad_vertrag", True)
    if "kuendigungsschutzbewertung" in nl:
        return ("vertrag", "kuendigungsschutz", True)
    if any(k in nl for k in ("ig metal", "ig metall", "igm-beitritt")) and any(
        k in nl for k in ("beitritt", "kuendigung")
    ):
        return ("vertrag", "ig_metall", "kuendigung" in nl)

    # 3. Entgeltzusammensetzung, Beurteilungen & bAV/AVWL
    if "entgeltzusammenset" in nl:
        return ("entgelt", "entgeltzusammensetzung", True)
    if "altersvorsorge-avwl" in nl or "vorsorgeschein" in nl:
        return ("entgelt", "bav_avwl", True)
    if any(k in nl for k in ("leistungsbeurteilung", "zwischenbeurteilung")):
        return ("entgelt", "beurteilung", False)
    if any(k in nl for k in ("jubilaeums", "gewinnbeteiligung", "erfolgsbeteiligung")):
        return ("entgelt", "sonderzahlung", False)

    # 4. Gehaltsabrechnungen / Verdienstnachweise
    if any(k in nl for k in ("verdienstnachweis", "verdienstbescheinigung", "gehalt bmw", "gehaltsuri")):
        is_recent = any(
            tok in nl
            for tok in ("2026", "2025", "2024", "2023", "jul25", "okt25", "aug24", "feb 23", "jul23", "okt 23", "november")
        )
        return ("gehaltsabrechnung", "verdienstnachweis", is_recent)

    # 5. Lohnsteuer- & Sozialversicherungsbescheinigungen
    if "lohnsteuerbescheinigung" in nl:
        return ("steuer_sv", "lohnsteuerbescheinigung", True)
    if "meldebeschein" in nl or "sozialversicherung" in nl:
        return ("steuer_sv", "sv_meldebescheinigung", "2023" in nl)

    return None


def _extract_doc_date(file_path: Path) -> str:
    """Extract ISO date from filename prefix or fall back to mtime."""
    match = _DATE_PREFIX_RE.match(file_path.name)
    if match:
        y, m, d = int(match.group(1)), int(match.group(2)), int(match.group(3))
        if 1990 <= y <= 2035:
            if 1 <= m <= 12 and 1 <= d <= 31:
                return f"{y:04d}-{m:02d}-{d:02d}"
            if 1 <= d <= 12 and 1 <= m <= 31:
                # Handle swapped YYYY-DD-MM like 2023-25-10
                return f"{y:04d}-{d:02d}-{m:02d}"
    return datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC).date().isoformat()


def _encode_relpath(relpath: str) -> str:
    """URL-encode each segment of a forward-slash relative path."""
    parts = [urllib.parse.quote(seg, safe="") for seg in relpath.replace("\\", "/").split("/") if seg]
    return "/".join(parts)


def create_arbeit_router(bridge: CoreBridge) -> APIRouter:
    """Create the FastAPI APIRouter for Arbeit · BMW AG endpoints."""
    router = APIRouter(tags=["arbeit"])

    def _get_bmw_bundle() -> tuple[dict[str, Any], dict[str, Any], Path]:
        overview_file, docs_file = _resolve_bmw_paths(bridge.home_dir)
        overview = _read_json(overview_file) or {
            "schema_version": 1,
            "employer_id": "bmw",
            "name": "BMW AG",
            "full_name": "Bayerische Motoren Werke Aktiengesellschaft",
            "status": "Aktiv (Altersteilzeit – Arbeitsphase)",
            "source_root": str(DEFAULT_BMW_SOURCE_ROOT),
            "employee": {},
            "employment": {},
            "altersteilzeit": {},
            "latest_payslip": {},
            "salary_history": [],
            "milestones": [],
            "contact": {},
        }
        docs_payload = _load_bmw_docs_payload(docs_file, overview)
        return overview, docs_payload, docs_file

    @router.get("/api/arbeit/bmw")
    def get_bmw_overview() -> dict[str, Any]:
        overview, docs_payload, _ = _get_bmw_bundle()
        docs = docs_payload.get("documents", [])
        src_root = Path(str(overview.get("source_root") or DEFAULT_BMW_SOURCE_ROOT))
        by_category: dict[str, int] = {}
        for d in docs:
            cat = str(d.get("category") or "sonstiges")
            by_category[cat] = by_category.get(cat, 0) + 1
        return {
            **overview,
            "source_root": str(src_root),
            "source_exists": src_root.is_dir(),
            "total_documents": len(docs),
            "important_documents": sum(1 for d in docs if d.get("important")),
            "by_category": by_category,
            "documents_updated_at": docs_payload.get("updated_at"),
        }

    @router.get("/api/arbeit/bmw/documents")
    def list_bmw_documents(
        important_only: Annotated[bool, Query()] = False,
        category: Annotated[str | None, Query()] = None,
        doc_type: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        overview, docs_payload, _ = _get_bmw_bundle()
        src_root = Path(
            str(docs_payload.get("source_root") or overview.get("source_root") or DEFAULT_BMW_SOURCE_ROOT)
        )
        all_docs = docs_payload.get("documents", [])

        by_category: dict[str, int] = {}
        enriched: list[dict[str, Any]] = []
        for doc in all_docs:
            cat = str(doc.get("category") or "sonstiges")
            by_category[cat] = by_category.get(cat, 0) + 1
            relpath = str(doc.get("relpath") or doc.get("filename") or "").replace("\\", "/")
            file_path = src_root / Path(relpath) if relpath else None
            exists = bool(file_path and file_path.is_file())
            enriched.append(
                {
                    **doc,
                    "relpath": relpath,
                    "exists": exists,
                    "api_url": f"/api/arbeit/bmw/file/{_encode_relpath(relpath)}" if relpath else None,
                }
            )

        filtered = enriched
        if important_only:
            filtered = [d for d in filtered if d.get("important")]
        if category and category.strip() and category.strip().lower() != "all":
            cat_l = category.strip().lower()
            filtered = [d for d in filtered if str(d.get("category") or "").lower() == cat_l]
        if doc_type and doc_type.strip() and doc_type.strip().lower() != "all":
            dt_l = doc_type.strip().lower()
            filtered = [d for d in filtered if str(d.get("doc_type") or "").lower() == dt_l]
        if q and q.strip():
            ql = q.strip().lower()
            filtered = [
                d
                for d in filtered
                if ql in str(d.get("title") or "").lower()
                or ql in str(d.get("filename") or "").lower()
                or ql in str(d.get("relpath") or "").lower()
                or ql in str(d.get("summary") or "").lower()
                or ql in str(d.get("notes") or "").lower()
                or ql in str(d.get("category") or "").lower()
                or ql in str(d.get("doc_type") or "").lower()
            ]

        return {
            "employer_id": "bmw",
            "employer_name": docs_payload.get("employer_name") or "BMW AG",
            "source_root": str(src_root),
            "source_exists": src_root.is_dir(),
            "updated_at": docs_payload.get("updated_at"),
            "total_count": len(all_docs),
            "important_count": sum(1 for d in all_docs if d.get("important")),
            "filtered_count": len(filtered),
            "by_category": by_category,
            "documents": filtered,
        }

    @router.patch("/api/arbeit/bmw/documents/{doc_id}")
    def patch_bmw_document(doc_id: str, payload: BmwDocPatchRequest) -> dict[str, Any]:
        _, docs_payload, docs_file = _get_bmw_bundle()
        docs = docs_payload.get("documents", [])
        target = next((d for d in docs if d.get("doc_id") == doc_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Dokument {doc_id!r} nicht gefunden")

        updates = payload.model_dump(exclude_none=True)
        for key, value in updates.items():
            target[key] = value.strip() if isinstance(value, str) else value

        docs_payload["updated_at"] = datetime.now(UTC).replace(microsecond=0).isoformat()
        _atomic_write_json(docs_file, docs_payload)
        return {
            "ok": True,
            "document": target,
            "important_count": sum(1 for d in docs if d.get("important")),
            "total_count": len(docs),
        }

    @router.post("/api/arbeit/bmw/documents/rescan")
    def rescan_bmw_documents() -> dict[str, Any]:
        """Read-only scan of the BMW folder (root + Personal/); only imports important categories."""
        overview, docs_payload, docs_file = _get_bmw_bundle()
        src_root = Path(
            str(docs_payload.get("source_root") or overview.get("source_root") or DEFAULT_BMW_SOURCE_ROOT)
        )
        if not src_root.is_dir():
            raise HTTPException(
                status_code=404,
                detail=f"Dokumentenordner nicht gefunden: {src_root}",
            )

        existing_docs: list[dict[str, Any]] = list(docs_payload.get("documents", []))
        by_relpath = {
            str(d.get("relpath") or d.get("filename") or "").replace("\\", "/"): d for d in existing_docs
        }

        added = 0
        updated = 0
        skipped = 0
        seen_relpaths: set[str] = set()

        for sub in SCAN_SUBDIRS:
            scan_dir = src_root / sub if sub else src_root
            if not scan_dir.is_dir():
                continue
            for file_path in sorted(scan_dir.iterdir(), key=lambda p: p.name.lower()):
                if not file_path.is_file():
                    continue
                relpath = f"{sub}/{file_path.name}" if sub else file_path.name
                classification = classify_bmw_document(file_path.name)
                if classification is None:
                    skipped += 1
                    continue

                seen_relpaths.add(relpath)
                raw = file_path.read_bytes()
                sha = hashlib.sha256(raw).hexdigest()
                size = len(raw)

                if relpath in by_relpath:
                    entry = by_relpath[relpath]
                    if entry.get("sha256") != sha or entry.get("file_size") != size:
                        entry["sha256"] = sha
                        entry["file_size"] = size
                        pages, encrypted = _inspect_pdf(file_path)
                        entry["pages"] = pages
                        entry["encrypted"] = encrypted
                        updated += 1
                    continue

                cat, doc_type, important = classification
                pages, encrypted = _inspect_pdf(file_path)
                doc_id = f"bmw_{sha[:12]}"
                new_doc = {
                    "doc_id": doc_id,
                    "filename": file_path.name,
                    "relpath": relpath,
                    "source_path": str(file_path),
                    "file_uri": file_path.as_uri(),
                    "api_url": f"/api/arbeit/bmw/file/{_encode_relpath(relpath)}",
                    "sha256": sha,
                    "file_size": size,
                    "pages": pages,
                    "encrypted": encrypted,
                    "doc_date": _extract_doc_date(file_path),
                    "category": cat,
                    "doc_type": doc_type,
                    "important": important,
                    "title": file_path.stem,
                    "summary": "Automatisch erkanntes wichtiges BMW-Dokument.",
                    "notes": "",
                }
                existing_docs.append(new_doc)
                added += 1

        missing_count = sum(
            1
            for d in existing_docs
            if str(d.get("relpath") or d.get("filename") or "").replace("\\", "/") not in seen_relpaths
        )
        existing_docs.sort(key=lambda d: (str(d.get("doc_date") or ""), str(d.get("filename") or "")), reverse=True)
        docs_payload["documents"] = existing_docs
        docs_payload["updated_at"] = datetime.now(UTC).replace(microsecond=0).isoformat()
        _atomic_write_json(docs_file, docs_payload)

        return {
            "ok": True,
            "source_root": str(src_root),
            "added": added,
            "updated": updated,
            "skipped": skipped,
            "missing": missing_count,
            "total_count": len(existing_docs),
            "important_count": sum(1 for d in existing_docs if d.get("important")),
            "updated_at": docs_payload["updated_at"],
        }

    @router.get("/api/arbeit/bmw/file/{relpath:path}")
    def get_bmw_file(relpath: str) -> FileResponse:
        """Stream an original BMW document strictly read-only."""
        clean_rel = relpath.replace("\\", "/").lstrip("/")
        if not clean_rel or ".." in clean_rel.split("/"):
            raise HTTPException(status_code=400, detail="Ungültiger Dateipfad")
        overview, docs_payload, _ = _get_bmw_bundle()
        src_root = Path(
            str(docs_payload.get("source_root") or overview.get("source_root") or DEFAULT_BMW_SOURCE_ROOT)
        ).resolve()
        target = (src_root / Path(clean_rel)).resolve()
        if not target.is_relative_to(src_root) or not target.is_file():
            raise HTTPException(status_code=404, detail=f"Datei nicht gefunden: {relpath}")

        media_type, _ = mimetypes.guess_type(target.name)
        disposition = "inline" if target.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg", ".txt"} else "attachment"
        return FileResponse(
            target,
            media_type=media_type or "application/octet-stream",
            headers={
                "Content-Disposition": f'{disposition}; filename="{target.name}"',
                "Cache-Control": "no-cache",
            },
        )

    return router
