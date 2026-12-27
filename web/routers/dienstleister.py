"""FastAPI router for Dienstleister (EVF – Energieversorgung Filstal & SWM – Stadtwerke München)."""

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

ALLOWED_DOC_EXTENSIONS = {".pdf", ".png", ".jpg", ".jpeg", ".tif", ".tiff", ".doc", ".docx", ".txt"}

PROVIDER_DEFAULTS: dict[str, dict[str, Any]] = {
    "evf": {
        "name": "EVF",
        "full_name": "Energieversorgung Filstal GmbH & Co. KG",
        "provider_name": "EVF (Energieversorgung Filstal)",
        "service_types": ["Strom", "Internet / VDSL"],
        "source_root": Path(r"D:\Users\Sachindra\Documents\Dienstleister\EVF"),
    },
    "swm": {
        "name": "SWM",
        "full_name": "SWM Versorgungs GmbH (Stadtwerke München)",
        "provider_name": "SWM (Stadtwerke München)",
        "service_types": ["Strom (M-Strom)"],
        "source_root": Path(r"D:\Users\Sachindra\Documents\Dienstleister\SWM"),
    },
    "telekom": {
        "name": "Telekom",
        "full_name": "Telekom Deutschland GmbH",
        "provider_name": "Telekom (Festnetz & MagentaTV)",
        "service_types": ["Festnetz / Internet", "MagentaTV"],
        "source_root": Path(r"D:\Users\Sachindra\Documents\Dienstleister\Telekom"),
    },
    "handyvertrag": {
        "name": "handyvertrag.de",
        "full_name": "Drillisch Online GmbH (handyvertrag.de)",
        "provider_name": "handyvertrag.de (Drillisch Online GmbH)",
        "service_types": ["Mobilfunk / Allnet Flat"],
        "source_root": Path(r"D:\Users\Sachindra\Documents\Dienstleister\handyvertrag"),
    },
}


class DienstleisterDocPatchRequest(BaseModel):
    """Editable metadata fields for a Dienstleister document (stored only in data/dienstleister/)."""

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


def _resolve_provider_paths(home_dir: Path, provider: str) -> tuple[Path, Path]:
    base = home_dir / "data" / "dienstleister"
    return base / f"{provider}_overview.json", base / f"{provider}_documents.json"


def _load_docs_payload(provider: str, docs_file: Path, overview: dict[str, Any] | None) -> dict[str, Any]:
    data = _read_json(docs_file)
    if data is not None:
        return data
    meta = PROVIDER_DEFAULTS[provider]
    src_root = str((overview or {}).get("source_root") or meta["source_root"])
    return {
        "schema_version": 1,
        "provider": provider,
        "provider_name": meta["provider_name"],
        "source_root": src_root,
        "updated_at": None,
        "documents": [],
    }


def _count_pdf_pages(file_path: Path) -> int | None:
    if file_path.suffix.lower() != ".pdf":
        return None
    try:
        import pymupdf

        with pymupdf.open(file_path) as doc:
            return len(doc)
    except (ImportError, OSError, RuntimeError, ValueError):
        return None


def create_dienstleister_router(bridge: CoreBridge) -> APIRouter:
    """Create the FastAPI APIRouter for Dienstleister endpoints (EVF, SWM)."""
    router = APIRouter(tags=["dienstleister"])

    def _validate_provider(provider: str) -> str:
        key = provider.strip().lower()
        if key not in PROVIDER_DEFAULTS:
            raise HTTPException(status_code=404, detail=f"Unbekannter Dienstleister: {provider}")
        return key

    def _get_provider_bundle(provider: str) -> tuple[dict[str, Any], dict[str, Any], Path]:
        key = _validate_provider(provider)
        meta = PROVIDER_DEFAULTS[key]
        overview_file, docs_file = _resolve_provider_paths(bridge.home_dir, key)
        overview = _read_json(overview_file) or {
            "schema_version": 1,
            "provider": key,
            "name": meta["name"],
            "full_name": meta["full_name"],
            "service_types": list(meta["service_types"]),
            "source_root": str(meta["source_root"]),
            "contracts": [],
            "planned_updates": [],
        }
        docs_payload = _load_docs_payload(key, docs_file, overview)
        return overview, docs_payload, docs_file

    @router.get("/api/dienstleister")
    def list_dienstleister() -> dict[str, Any]:
        providers: list[dict[str, Any]] = []
        total_monthly = 0.0
        total_docs = 0
        total_important = 0

        for key, meta in PROVIDER_DEFAULTS.items():
            overview, docs_payload, _ = _get_provider_bundle(key)
            docs = docs_payload.get("documents", [])
            contracts = overview.get("contracts", [])
            monthly = round(sum(float(c.get("monthly_cost_eur") or 0.0) for c in contracts), 2)
            imp_docs = sum(1 for d in docs if d.get("important"))
            src_root = Path(str(overview.get("source_root") or meta["source_root"]))

            total_monthly = round(total_monthly + monthly, 2)
            total_docs += len(docs)
            total_important += imp_docs

            providers.append(
                {
                    "id": key,
                    "name": overview.get("name", meta["name"]),
                    "full_name": overview.get("full_name", meta["full_name"]),
                    "service_types": overview.get("service_types", meta["service_types"]),
                    "delivery_address": overview.get("delivery_address", ""),
                    "implemented": True,
                    "status_label": "Aktiv",
                    "contract_count": len(contracts),
                    "monthly_total_eur": monthly,
                    "total_documents": len(docs),
                    "important_documents": imp_docs,
                    "source_root": str(src_root),
                    "source_exists": src_root.is_dir(),
                    "as_of_date": overview.get("as_of_date"),
                    "updated_at": overview.get("updated_at"),
                }
            )

        return {
            "count": len(providers),
            "monthly_total_eur": total_monthly,
            "total_documents": total_docs,
            "important_documents": total_important,
            "providers": providers,
        }

    @router.get("/api/dienstleister/{provider}")
    def get_provider_overview(provider: str) -> dict[str, Any]:
        key = _validate_provider(provider)
        overview, docs_payload, _ = _get_provider_bundle(key)
        docs = docs_payload.get("documents", [])
        src_root = Path(str(overview.get("source_root") or PROVIDER_DEFAULTS[key]["source_root"]))
        contracts = overview.get("contracts", [])
        monthly_total = round(sum(float(c.get("monthly_cost_eur") or 0.0) for c in contracts), 2)
        return {
            **overview,
            "provider": key,
            "source_root": str(src_root),
            "source_exists": src_root.is_dir(),
            "monthly_total_eur": monthly_total,
            "total_documents": len(docs),
            "important_documents": sum(1 for d in docs if d.get("important")),
            "documents_updated_at": docs_payload.get("updated_at"),
        }

    @router.get("/api/dienstleister/{provider}/documents")
    def list_provider_documents(
        provider: str,
        important_only: Annotated[bool, Query()] = False,
        category: Annotated[str | None, Query()] = None,
        doc_type: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        key = _validate_provider(provider)
        overview, docs_payload, _ = _get_provider_bundle(key)
        src_root = Path(
            str(docs_payload.get("source_root") or overview.get("source_root") or PROVIDER_DEFAULTS[key]["source_root"])
        )
        all_docs = docs_payload.get("documents", [])

        by_category: dict[str, int] = {}
        enriched: list[dict[str, Any]] = []
        for doc in all_docs:
            cat = str(doc.get("category") or "sonstiges")
            by_category[cat] = by_category.get(cat, 0) + 1
            src_path = Path(str(doc.get("source_path") or (src_root / str(doc.get("filename") or ""))))
            enriched.append({**doc, "file_exists": src_path.is_file()})

        filtered = enriched
        if important_only:
            filtered = [d for d in filtered if d.get("important")]
        if category and category.strip() and category.strip().lower() != "all":
            cat_norm = category.strip().lower()
            filtered = [d for d in filtered if str(d.get("category") or "").lower() == cat_norm]
        if doc_type and doc_type.strip() and doc_type.strip().lower() != "all":
            dt_norm = doc_type.strip().lower()
            filtered = [d for d in filtered if str(d.get("doc_type") or "").lower() == dt_norm]
        if q and q.strip():
            needle = q.strip().lower()
            filtered = [
                d
                for d in filtered
                if needle
                in " ".join(
                    str(d.get(k) or "")
                    for k in ("title", "filename", "summary", "notes", "customer_number", "reference", "doc_date")
                ).lower()
            ]

        return {
            "provider": key,
            "source_root": str(src_root),
            "source_exists": src_root.is_dir(),
            "updated_at": docs_payload.get("updated_at"),
            "total_count": len(enriched),
            "important_count": sum(1 for d in enriched if d.get("important")),
            "filtered_count": len(filtered),
            "by_category": by_category,
            "documents": filtered,
        }

    @router.patch("/api/dienstleister/{provider}/documents/{doc_id}")
    def patch_provider_document(
        provider: str,
        doc_id: str,
        payload: DienstleisterDocPatchRequest,
    ) -> dict[str, Any]:
        key = _validate_provider(provider)
        _, docs_payload, docs_file = _get_provider_bundle(key)
        docs = docs_payload.get("documents", [])
        target = next((d for d in docs if d.get("doc_id") == doc_id), None)
        if target is None:
            raise HTTPException(status_code=404, detail=f"{key.upper()}-Dokument nicht gefunden: {doc_id}")

        updates = payload.model_dump(exclude_unset=True)
        for field in ("important", "title", "category", "doc_type", "notes"):
            if field in updates and updates[field] is not None:
                target[field] = updates[field]

        docs_payload["updated_at"] = datetime.now(UTC).isoformat()
        _atomic_write_json(docs_file, docs_payload)
        src_path = Path(str(target.get("source_path") or ""))
        return {"ok": True, "document": {**target, "file_exists": src_path.is_file()}}

    @router.post("/api/dienstleister/{provider}/documents/rescan")
    def rescan_provider_documents(provider: str) -> dict[str, Any]:
        """Read-only scan of the provider documents folder; preserves all curated metadata and flags."""
        key = _validate_provider(provider)
        overview, docs_payload, docs_file = _get_provider_bundle(key)
        src_root = Path(
            str(docs_payload.get("source_root") or overview.get("source_root") or PROVIDER_DEFAULTS[key]["source_root"])
        )
        if not src_root.is_dir():
            raise HTTPException(status_code=400, detail=f"Dokumentenordner nicht gefunden: {src_root}")

        existing_docs = docs_payload.get("documents", [])
        by_filename = {str(d.get("filename")): d for d in existing_docs if d.get("filename")}

        inserted = 0
        updated = 0
        seen_names: set[str] = set()

        for entry in sorted(src_root.iterdir()):
            if not entry.is_file() or entry.suffix.lower() not in ALLOWED_DOC_EXTENSIONS:
                continue
            seen_names.add(entry.name)
            stat = entry.stat()
            mod_iso = datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat()
            if entry.name in by_filename:
                rec = by_filename[entry.name]
                if rec.get("file_size") != stat.st_size or rec.get("file_modified_at") != mod_iso:
                    rec["file_size"] = stat.st_size
                    rec["file_modified_at"] = mod_iso
                    updated += 1
                rec["source_path"] = str(entry)
                rec["file_uri"] = entry.as_uri()
                rec["api_url"] = f"/api/dienstleister/{key}/file/{urllib.parse.quote(entry.name)}"
                continue

            raw = entry.read_bytes()
            sha = hashlib.sha256(raw).hexdigest()
            existing_docs.append(
                {
                    "doc_id": f"dl_{key}_{sha[:12]}",
                    "filename": entry.name,
                    "source_path": str(entry),
                    "file_uri": entry.as_uri(),
                    "api_url": f"/api/dienstleister/{key}/file/{urllib.parse.quote(entry.name)}",
                    "sha256": sha,
                    "file_size": stat.st_size,
                    "pages": _count_pdf_pages(entry),
                    "file_modified_at": mod_iso,
                    "doc_date": None,
                    "category": "sonstiges",
                    "doc_type": "info",
                    "important": False,
                    "title": entry.stem,
                    "summary": "",
                    "customer_number": None,
                    "reference": None,
                    "amount_eur": None,
                    "notes": "",
                }
            )
            inserted += 1

        missing_on_disk = sum(1 for d in existing_docs if str(d.get("filename")) not in seen_names)
        existing_docs.sort(key=lambda d: (str(d.get("doc_date") or ""), str(d.get("filename") or "")), reverse=True)
        docs_payload["documents"] = existing_docs
        docs_payload["updated_at"] = datetime.now(UTC).isoformat()
        _atomic_write_json(docs_file, docs_payload)

        return {
            "ok": True,
            "provider": key,
            "source_root": str(src_root),
            "scanned_files": len(seen_names),
            "inserted": inserted,
            "updated": updated,
            "missing_on_disk": missing_on_disk,
            "total_count": len(existing_docs),
            "important_count": sum(1 for d in existing_docs if d.get("important")),
        }

    @router.get("/api/dienstleister/{provider}/file/{filename}")
    def serve_provider_file(provider: str, filename: str) -> FileResponse:
        """Stream an original read-only Dienstleister document directly from its folder."""
        key = _validate_provider(provider)
        overview, docs_payload, _ = _get_provider_bundle(key)
        root = Path(
            str(docs_payload.get("source_root") or overview.get("source_root") or PROVIDER_DEFAULTS[key]["source_root"])
        ).resolve()
        candidate = (root / Path(filename).name).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"{key.upper()}-Dokument nicht gefunden: {filename}")
        media_type, _ = mimetypes.guess_type(str(candidate))
        return FileResponse(
            path=candidate,
            media_type=media_type or "application/pdf",
            headers={"Content-Disposition": f'inline; filename="{candidate.name}"'},
        )

    return router
