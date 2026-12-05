"""FastAPI router for Aerzte/medical documents (metadata in data/aerzte/, read-only original links)."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from web.core_bridge import CoreBridge, CoreBridgeError


class AerzteConfigRequest(BaseModel):
    """Payload to update the read-only source_root folder."""

    source_root: str


class AerzteScanRequest(BaseModel):
    """Optional parameters for triggering a read-only folder scan."""

    source_root: str | None = None
    dry_run: bool = False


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
    invoice: dict[str, Any] | None = None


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
            return bridge.scan_docs(source_root=req.source_root, dry_run=req.dry_run)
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
                needs_review=needs_review,
                date_from=date_from,
                date_to=date_to,
                query=q,
                limit=limit,
                offset=offset,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/documents/{doc_id}")
    def get_document(doc_id: str) -> dict[str, Any]:
        try:
            return bridge.get_doc(doc_id)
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
