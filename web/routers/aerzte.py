"""FastAPI router for Aerzte/medical documents (metadata in data/aerzte/, read-only original links)."""

from __future__ import annotations

import json
import mimetypes
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core.aerzte.lab_analytics import build_lab_matrix
from core.aerzte.medication_analytics import build_medication_matrix
from web.core_bridge import CoreBridge, CoreBridgeError


class AerzteConfigRequest(BaseModel):
    """Payload to update the read-only source_root folder."""

    source_root: str


class AerzteScanRequest(BaseModel):
    """Optional parameters for triggering a read-only folder scan."""

    source_root: str | None = None
    dry_run: bool = False
    reparse: bool = False


class AerzteDocUpdateRequest(BaseModel):
    """Editable metadata fields saved to data/aerzte/documents.jsonl."""

    doc_type: str | None = None
    doc_subtype: str | None = None
    doc_date: str | None = None
    date_precision: str | None = None
    title: str | None = None
    issuer: dict[str, Any] | str | None = None
    recipient: str | None = None
    needs_review: bool | None = None
    notes: str | None = None
    billing_status: str | None = None
    billing_reference: str | None = None
    invoice: dict[str, Any] | None = None


def _load_lab_values(
    *,
    doc_id: str | None = None,
    q: str | None = None,
    flag: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Read and filter indexed lab values from data/aerzte/lab_values.jsonl."""
    lab_path = Path(__file__).resolve().parent.parent.parent / "data" / "aerzte" / "lab_values.jsonl"
    if not lab_path.is_file():
        return []
    needle = q.strip().lower() if isinstance(q, str) and q.strip() else None
    flag_clean = flag.strip().lower() if isinstance(flag, str) and flag.strip() else None
    rows: list[dict[str, Any]] = []
    with lab_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            item = json.loads(s)
            if doc_id and item.get("doc_id") != doc_id:
                continue
            if flag_clean and str(item.get("flag") or "").lower() != flag_clean:
                continue
            d = str(item.get("date") or "")
            if date_from and (not d or d < date_from):
                continue
            if date_to and (not d or d > date_to):
                continue
            if needle:
                hay = f"{item.get('parameter') or ''} {item.get('category') or ''} {item.get('value') or ''} {item.get('doc_filename') or ''}".lower()
                if needle not in hay:
                    continue
            rows.append(item)
    rows.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("parameter") or "").lower()), reverse=True)
    return rows if limit <= 0 else rows[:limit]


def _load_prescriptions(
    *,
    doc_id: str | None = None,
    q: str | None = None,
    category: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    limit: int = 500,
) -> list[dict[str, Any]]:
    """Read and filter indexed prescriptions from data/aerzte/prescriptions.jsonl."""
    rx_path = Path(__file__).resolve().parent.parent.parent / "data" / "aerzte" / "prescriptions.jsonl"
    if not rx_path.is_file():
        return []
    needle = q.strip().lower() if isinstance(q, str) and q.strip() else None
    cat_clean = category.strip().lower() if isinstance(category, str) and category.strip() else None
    rows: list[dict[str, Any]] = []
    with rx_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            item = json.loads(s)
            if doc_id and item.get("doc_id") != doc_id:
                continue
            if cat_clean and str(item.get("category") or "").lower() != cat_clean:
                continue
            d = str(item.get("date") or "")
            if date_from and (not d or d < date_from):
                continue
            if date_to and (not d or d > date_to):
                continue
            if needle:
                hay = (
                    f"{item.get('medication') or ''} {item.get('pack_size') or ''} "
                    f"{item.get('display') or ''} {item.get('pzn') or ''} "
                    f"{item.get('issuer') or ''} {item.get('doc_filename') or ''}"
                ).lower()
                if needle not in hay:
                    continue
            rows.append(item)
    rows.sort(key=lambda x: (str(x.get("date") or ""), str(x.get("medication") or "").lower()), reverse=True)
    return rows if limit <= 0 else rows[:limit]


def create_aerzte_router(bridge: CoreBridge) -> APIRouter:
    """Create the FastAPI APIRouter for Aerzte/Documents endpoints."""
    router = APIRouter(prefix="/api/aerzte", tags=["aerzte"])

    @router.get("/config")
    def get_config() -> dict[str, Any]:
        try:
            return bridge.get_docs_config()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/config")
    def save_config(payload: AerzteConfigRequest) -> dict[str, Any]:
        try:
            return bridge.save_docs_config(payload.source_root)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/scan")
    def scan_documents(payload: AerzteScanRequest | None = None) -> dict[str, Any]:
        req = payload or AerzteScanRequest()
        try:
            return bridge.scan_docs(source_root=req.source_root, dry_run=req.dry_run, reparse=req.reparse)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/stats")
    def get_stats() -> dict[str, Any]:
        try:
            return bridge.docs_stats()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/documents")
    def list_documents(
        doc_type: Annotated[str | None, Query()] = None,
        payment_status: Annotated[str | None, Query()] = None,
        billing_status: Annotated[str | None, Query()] = None,
        needs_review: Annotated[bool | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=5000)] = 500,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        try:
            return bridge.list_docs(
                doc_type=doc_type,
                payment_status=payment_status,
                billing_status=billing_status,
                needs_review=needs_review,
                date_from=date_from,
                date_to=date_to,
                query=q,
                limit=limit,
                offset=offset,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/lab-values")
    def list_lab_values(
        doc_id: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
        flag: Annotated[str | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=5000)] = 500,
    ) -> dict[str, Any]:
        items = _load_lab_values(doc_id=doc_id, q=q, flag=flag, date_from=date_from, date_to=date_to, limit=limit)
        return {"count": len(items), "lab_values": items}

    @router.get("/prescriptions")
    def list_prescriptions(
        doc_id: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
        category: Annotated[str | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=5000)] = 500,
    ) -> dict[str, Any]:
        items = _load_prescriptions(
            doc_id=doc_id, q=q, category=category, date_from=date_from, date_to=date_to, limit=limit
        )
        return {"count": len(items), "prescriptions": items}

    @router.get("/lab-matrix")
    def get_lab_matrix(
        group_synonyms: Annotated[bool, Query()] = True,
        q: Annotated[str | None, Query()] = None,
        category: Annotated[str | None, Query()] = None,
        flag: Annotated[str | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        parameters: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        data_dir = Path(__file__).resolve().parent.parent.parent / "data" / "aerzte"
        param_list = [p.strip() for p in parameters.split(",") if p.strip()] if parameters else None
        return build_lab_matrix(
            data_dir / "lab_values.jsonl",
            data_dir / "documents.jsonl",
            group_synonyms=group_synonyms,
            q=q,
            category=category,
            flag=flag,
            date_from=date_from,
            date_to=date_to,
            parameters=param_list,
        )

    @router.get("/medication-matrix")
    def get_medication_matrix(
        group_variants: Annotated[bool, Query()] = True,
        q: Annotated[str | None, Query()] = None,
        category: Annotated[str | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        medications: Annotated[str | None, Query()] = None,
    ) -> dict[str, Any]:
        data_dir = Path(__file__).resolve().parent.parent.parent / "data" / "aerzte"
        med_list = [m.strip() for m in medications.split(",") if m.strip()] if medications else None
        return build_medication_matrix(
            data_dir / "prescriptions.jsonl",
            data_dir / "documents.jsonl",
            group_variants=group_variants,
            q=q,
            category=category,
            date_from=date_from,
            date_to=date_to,
            medications=med_list,
        )

    @router.get("/documents/{doc_id}")
    def get_document(doc_id: str) -> dict[str, Any]:
        try:
            resp = bridge.get_doc(doc_id)
            resp["lab_values"] = _load_lab_values(doc_id=doc_id, limit=0)
            resp["prescriptions"] = _load_prescriptions(doc_id=doc_id, limit=0)
            return resp
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.put("/documents/{doc_id}")
    def update_document(doc_id: str, payload: AerzteDocUpdateRequest) -> dict[str, Any]:
        try:
            updates = payload.model_dump(exclude_unset=True)
            return bridge.save_doc(doc_id, updates)
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.get("/documents/{doc_id}/file")
    def serve_document_file(doc_id: str) -> FileResponse:
        """Stream the original read-only document file directly from its linked source_path."""
        try:
            resp = bridge.get_doc(doc_id)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc

        doc = resp.get("document", {})
        source_path_str = str(doc.get("source_path") or "")
        file_path = Path(source_path_str)
        if not source_path_str or not file_path.is_file():
            raise HTTPException(status_code=404, detail=f"Originaldatei nicht gefunden: {source_path_str}")

        media_type, _ = mimetypes.guess_type(str(file_path))
        return FileResponse(
            path=file_path,
            media_type=media_type or "application/octet-stream",
            headers={"Content-Disposition": f'inline; filename="{file_path.name}"'},
        )

    return router
