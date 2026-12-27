"""FastAPI router for Volksbank Göppingen eG (multi-account overview, read-only documents & metadata)."""

from __future__ import annotations

import hashlib
import json
import mimetypes
import os
import tempfile
import urllib.parse
from datetime import UTC, datetime
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from web.core_bridge import CoreBridge

DEFAULT_VOLKSBANK_SOURCE_ROOT = Path(r"D:\Users\Sachindra\Documents\Banken\Volksbank-Goeppingen")
ALLOWED_DOC_EXTENSIONS = {
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".doc",
    ".docx",
    ".txt",
    ".csv",
}


class VolksbankDocPatchRequest(BaseModel):
    """Editable metadata fields for a Volksbank document (stored only in data/banken/)."""

    important: bool | None = None
    title: str | None = None
    category: str | None = None
    doc_type: str | None = None
    account_id: str | None = None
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


def _resolve_volksbank_paths(home_dir: Path) -> tuple[Path, Path]:
    base = home_dir / "data" / "banken"
    return base / "volksbank_overview.json", base / "volksbank_documents.json"


def _load_volksbank_docs_payload(docs_file: Path, overview: dict[str, Any] | None) -> dict[str, Any]:
    data = _read_json(docs_file)
    if data is not None:
        return data
    src_root = str((overview or {}).get("source_root") or DEFAULT_VOLKSBANK_SOURCE_ROOT)
    return {
        "schema_version": 1,
        "bank_id": "volksbank",
        "bank_name": "Volksbank Göppingen eG",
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


def _detect_account_from_filename(
    filename: str, accounts: list[dict[str, Any]]
) -> tuple[str, str, str | None]:
    """Match a filename to one of the configured Volksbank accounts via IBAN/account number."""
    upper = filename.upper().replace(" ", "")
    for acc in accounts:
        iban_compact = str(acc.get("iban_compact") or acc.get("iban") or "").upper().replace(" ", "")
        acc_num = str(acc.get("account_number") or "").strip()
        if (iban_compact and iban_compact in upper) or (acc_num and len(acc_num) >= 6 and acc_num in upper):
            return (
                str(acc.get("id") or "all"),
                str(acc.get("short_name") or acc.get("name") or "Konto"),
                str(acc.get("iban") or "") or None,
            )
    return "all", "Alle Konten", None


def _guess_category_and_type(file_path: Path) -> tuple[str, str]:
    name_l = file_path.name.lower()
    ext = file_path.suffix.lower()
    if "wunschkredit" in name_l or "darlehen" in name_l or "kredit" in name_l or "0473927209" in name_l:
        if ext == ".csv":
            return "darlehen", "umsatz_csv"
        return "darlehen", "darlehensunterlage"
    if "karte" in name_l or "girocard" in name_l or "visa" in name_l:
        return "karten", "kartenunterlage"
    if "umsaetze" in name_l or "umsatz" in name_l:
        return "umsaetze", "umsatz_csv" if ext == ".csv" else "umsatzanzeige_pdf"
    if "uebersicht" in name_l or "finanzstatus" in name_l:
        return "uebersicht", "kontenuebersicht"
    if ext == ".csv":
        return "umsaetze", "umsatz_csv"
    return "sonstiges", "sonstiges"


def create_volksbank_router(bridge: CoreBridge) -> APIRouter:
    """Create the FastAPI APIRouter for Volksbank Göppingen eG endpoints."""
    router = APIRouter(tags=["volksbank"])

    def _get_bundle() -> tuple[dict[str, Any], dict[str, Any], Path]:
        overview_file, docs_file = _resolve_volksbank_paths(bridge.home_dir)
        overview = _read_json(overview_file) or {
            "schema_version": 1,
            "bank_id": "volksbank",
            "name": "Volksbank",
            "full_name": "Volksbank Göppingen eG",
            "bic": "GENODES1VGP",
            "status": "Aktiv",
            "source_root": str(DEFAULT_VOLKSBANK_SOURCE_ROOT),
            "summary": {},
            "contact": {},
            "accounts": [],
            "planned_updates": [],
        }
        docs_payload = _load_volksbank_docs_payload(docs_file, overview)
        return overview, docs_payload, docs_file

    @router.get("/api/banks/volksbank")
    def get_volksbank_overview() -> dict[str, Any]:
        overview, docs_payload, _ = _get_bundle()
        docs = docs_payload.get("documents", [])
        src_root = Path(str(overview.get("source_root") or DEFAULT_VOLKSBANK_SOURCE_ROOT))
        return {
            **overview,
            "source_root": str(src_root),
            "source_exists": src_root.is_dir(),
            "total_documents": len(docs),
            "important_documents": sum(1 for d in docs if d.get("important")),
            "documents_updated_at": docs_payload.get("updated_at"),
        }

    @router.get("/api/banks/volksbank/documents")
    def list_volksbank_documents(
        important_only: Annotated[bool, Query()] = False,
        category: Annotated[str | None, Query()] = None,
        doc_type: Annotated[str | None, Query()] = None,
        account_id: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        overview, docs_payload, _ = _get_bundle()
        src_root = Path(
            str(
                docs_payload.get("source_root")
                or overview.get("source_root")
                or DEFAULT_VOLKSBANK_SOURCE_ROOT
            )
        )
        all_docs = docs_payload.get("documents", [])

        by_category: dict[str, int] = {}
        by_account: dict[str, int] = {}
        enriched: list[dict[str, Any]] = []
        for doc in all_docs:
            cat = str(doc.get("category") or "sonstiges")
            by_category[cat] = by_category.get(cat, 0) + 1
            acc_id = str(doc.get("account_id") or "all")
            by_account[acc_id] = by_account.get(acc_id, 0) + 1
            filename = str(doc.get("filename") or "")
            file_path = src_root / filename if filename else None
            exists = bool(file_path and file_path.is_file())
            enriched.append(
                {
                    **doc,
                    "exists": exists,
                    "api_url": f"/api/banks/volksbank/file/{urllib.parse.quote(filename, safe='')}"
                    if filename
                    else None,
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
        if account_id and account_id.strip() and account_id.strip().lower() != "all":
            acc_l = account_id.strip().lower()
            filtered = [
                d
                for d in filtered
                if str(d.get("account_id") or "").lower() in (acc_l, "all")
            ]
        if q and q.strip():
            ql = q.strip().lower()
            filtered = [
                d
                for d in filtered
                if ql in str(d.get("title") or "").lower()
                or ql in str(d.get("filename") or "").lower()
                or ql in str(d.get("summary") or "").lower()
                or ql in str(d.get("notes") or "").lower()
                or ql in str(d.get("category") or "").lower()
                or ql in str(d.get("doc_type") or "").lower()
                or ql in str(d.get("account_label") or "").lower()
                or ql in str(d.get("iban") or "").lower()
            ]

        return {
            "bank_id": "volksbank",
            "bank_name": docs_payload.get("bank_name") or "Volksbank Göppingen eG",
            "source_root": str(src_root),
            "source_exists": src_root.is_dir(),
            "updated_at": docs_payload.get("updated_at"),
            "total_count": len(all_docs),
            "important_count": sum(1 for d in all_docs if d.get("important")),
            "filtered_count": len(filtered),
            "by_category": by_category,
            "by_account": by_account,
            "accounts": [
                {
                    "id": a.get("id"),
                    "name": a.get("short_name") or a.get("name"),
                    "iban": a.get("iban"),
                }
                for a in (overview.get("accounts") or [])
            ],
            "documents": filtered,
        }

    @router.patch("/api/banks/volksbank/documents/{doc_id}")
    def patch_volksbank_document(doc_id: str, payload: VolksbankDocPatchRequest) -> dict[str, Any]:
        overview, docs_payload, docs_file = _get_bundle()
        docs = docs_payload.get("documents", [])
        target = next((d for d in docs if d.get("doc_id") == doc_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"Dokument {doc_id!r} nicht gefunden")

        updates = payload.model_dump(exclude_none=True)
        for key, value in updates.items():
            target[key] = value.strip() if isinstance(value, str) else value

        if "account_id" in updates:
            acc = next(
                (a for a in (overview.get("accounts") or []) if a.get("id") == target.get("account_id")),
                None,
            )
            if acc:
                target["account_label"] = acc.get("short_name") or acc.get("name")
                target["iban"] = acc.get("iban")
            elif target.get("account_id") == "all":
                target["account_label"] = "Alle Konten"

        docs_payload["updated_at"] = datetime.now(UTC).replace(microsecond=0).isoformat()
        _atomic_write_json(docs_file, docs_payload)
        return {
            "ok": True,
            "document": target,
            "important_count": sum(1 for d in docs if d.get("important")),
            "total_count": len(docs),
        }

    @router.post("/api/banks/volksbank/documents/rescan")
    def rescan_volksbank_documents() -> dict[str, Any]:
        """Read-only scan of the Volksbank document folder; adds new files without altering originals."""
        overview, docs_payload, docs_file = _get_bundle()
        src_root = Path(
            str(
                docs_payload.get("source_root")
                or overview.get("source_root")
                or DEFAULT_VOLKSBANK_SOURCE_ROOT
            )
        )
        if not src_root.is_dir():
            raise HTTPException(
                status_code=404,
                detail=f"Dokumentenordner nicht gefunden: {src_root}",
            )

        accounts = overview.get("accounts") or []
        existing_docs: list[dict[str, Any]] = list(docs_payload.get("documents", []))
        by_filename = {str(d.get("filename")): d for d in existing_docs}

        added = 0
        updated = 0
        seen_names: set[str] = set()

        for file_path in sorted(src_root.iterdir(), key=lambda p: p.name.lower()):
            if not file_path.is_file():
                continue
            if file_path.suffix.lower() not in ALLOWED_DOC_EXTENSIONS:
                continue
            seen_names.add(file_path.name)
            raw = file_path.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            size = len(raw)

            if file_path.name in by_filename:
                entry = by_filename[file_path.name]
                if entry.get("sha256") != sha or entry.get("file_size") != size:
                    entry["sha256"] = sha
                    entry["file_size"] = size
                    pages, encrypted = _inspect_pdf(file_path)
                    entry["pages"] = pages
                    entry["encrypted"] = encrypted
                    updated += 1
                continue

            pages, encrypted = _inspect_pdf(file_path)
            acc_id, acc_label, iban = _detect_account_from_filename(file_path.name, accounts)
            category, doc_type = _guess_category_and_type(file_path)
            doc_id = f"voba_{sha[:12]}"
            new_doc = {
                "doc_id": doc_id,
                "filename": file_path.name,
                "source_path": str(file_path),
                "file_uri": file_path.as_uri(),
                "api_url": f"/api/banks/volksbank/file/{urllib.parse.quote(file_path.name, safe='')}",
                "sha256": sha,
                "file_size": size,
                "pages": pages,
                "encrypted": encrypted,
                "doc_date": datetime.fromtimestamp(file_path.stat().st_mtime, tz=UTC).date().isoformat(),
                "category": category,
                "doc_type": doc_type,
                "account_id": acc_id,
                "account_label": acc_label,
                "iban": iban,
                "important": False,
                "title": file_path.stem,
                "summary": "Neu erkannte Datei aus dem Volksbank-Dokumentenordner.",
                "notes": "",
            }
            existing_docs.append(new_doc)
            added += 1

        missing_count = sum(1 for d in existing_docs if str(d.get("filename")) not in seen_names)
        existing_docs.sort(
            key=lambda d: (str(d.get("doc_date") or ""), str(d.get("filename") or "")),
            reverse=True,
        )
        docs_payload["documents"] = existing_docs
        docs_payload["updated_at"] = datetime.now(UTC).replace(microsecond=0).isoformat()
        _atomic_write_json(docs_file, docs_payload)

        return {
            "ok": True,
            "source_root": str(src_root),
            "added": added,
            "updated": updated,
            "missing": missing_count,
            "total_count": len(existing_docs),
            "important_count": sum(1 for d in existing_docs if d.get("important")),
            "updated_at": docs_payload["updated_at"],
        }

    @router.get("/api/banks/volksbank/file/{filename}")
    def get_volksbank_file(filename: str) -> FileResponse:
        """Stream an original Volksbank document strictly read-only."""
        if "/" in filename or "\\" in filename or ".." in filename:
            raise HTTPException(status_code=400, detail="Ungültiger Dateiname")
        overview, docs_payload, _ = _get_bundle()
        src_root = Path(
            str(
                docs_payload.get("source_root")
                or overview.get("source_root")
                or DEFAULT_VOLKSBANK_SOURCE_ROOT
            )
        ).resolve()
        target = (src_root / filename).resolve()
        if not target.is_relative_to(src_root) or not target.is_file():
            raise HTTPException(status_code=404, detail=f"Datei nicht gefunden: {filename}")

        media_type, _ = mimetypes.guess_type(target.name)
        disposition = (
            "inline"
            if target.suffix.lower() in {".pdf", ".png", ".jpg", ".jpeg", ".txt", ".csv"}
            else "attachment"
        )
        return FileResponse(
            target,
            media_type=media_type or "application/octet-stream",
            headers={
                "Content-Disposition": f'{disposition}; filename="{target.name}"',
                "Cache-Control": "no-cache",
            },
        )

    return router
