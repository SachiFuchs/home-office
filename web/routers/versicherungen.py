"""FastAPI router for Versicherungen (uniVersa & multi-provider) and guided uniVersa portal import."""

from __future__ import annotations

import base64
import binascii
import mimetypes
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import FileResponse
from pydantic import BaseModel

from web.core_bridge import CoreBridge, CoreBridgeError
from web.standard_life_session import StandardLifeImportSession
from web.universa_session import UniversaImportSession


class InsuranceConfigRequest(BaseModel):
    """Payload to update a provider's source_root folder."""

    provider: str = "universa"
    source_root: str
    name: str | None = None
    insurance_type: str | None = None


class InsuranceScanRequest(BaseModel):
    """Optional parameters for triggering a read-only folder scan."""

    provider: str = "universa"
    source_root: str | None = None
    dry_run: bool = False
    reparse: bool = False


class InsuranceDocUpdateRequest(BaseModel):
    """Editable metadata fields saved to data/versicherungen/documents.jsonl."""

    category: str | None = None
    doc_subtype: str | None = None
    doc_date: str | None = None
    date_precision: str | None = None
    title: str | None = None
    needs_review: bool | None = None
    notes: str | None = None
    settlement: dict[str, Any] | None = None
    contract: dict[str, Any] | None = None


class InsuranceUploadRequest(BaseModel):
    """Base64 file upload saved conflict-free into the provider's source_root + auto-scan."""

    provider: str = "universa"
    target_category: str | None = None
    filename: str
    content_base64: str
    auto_scan: bool = True


class InsuranceContractUpdateRequest(BaseModel):
    """Editable provider-level contract master data stored in data/versicherungen/config.json."""

    provider: str = "universa"
    policy_number: str | None = None
    policyholder: str | None = None
    tariff: str | None = None
    contract_start: str | None = None
    monthly_contribution: float | None = None
    employer_subsidy: float | None = None
    deductible: float | None = None
    payment_interval: str | None = None
    contact: str | None = None
    notes: str | None = None
    currency: str | None = None


class UniversaStartRequest(BaseModel):
    """Options for starting a guided uniVersa portal browser session."""

    external_window: bool = False
    target_category: str = ""


class UniversaCategoryRequest(BaseModel):
    """Change target subfolder for upcoming portal downloads."""

    target_category: str = ""


class StandardLifeStartRequest(BaseModel):
    """Options for starting a guided Standard Life portal browser session."""

    external_window: bool = False


class StandardLifeCloseRequest(BaseModel):
    """Options for closing the Standard Life portal session."""

    logout: bool = True


def create_versicherungen_router(
    bridge: CoreBridge,
    universa_session: UniversaImportSession,
    standard_life_session: StandardLifeImportSession | None = None,
) -> APIRouter:
    """Create the FastAPI APIRouter for Versicherungen endpoints and uniVersa WebSocket."""
    router = APIRouter(tags=["versicherungen"])

    @router.get("/api/versicherungen/providers")
    def list_providers() -> dict[str, Any]:
        try:
            return bridge.list_insurance_providers()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/versicherungen/contract")
    def get_contract(provider: Annotated[str, Query()] = "universa") -> dict[str, Any]:
        try:
            return bridge.get_ins_contract(provider=provider)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/api/versicherungen/contract")
    def save_contract(payload: InsuranceContractUpdateRequest) -> dict[str, Any]:
        try:
            updates = payload.model_dump(exclude_unset=True)
            provider = str(updates.pop("provider", payload.provider) or "universa")
            return bridge.save_ins_contract(provider=provider, updates=updates)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/versicherungen/config")
    def get_config(provider: Annotated[str, Query()] = "universa") -> dict[str, Any]:
        try:
            return bridge.get_ins_config(provider)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/api/versicherungen/config")
    def save_config(payload: InsuranceConfigRequest) -> dict[str, Any]:
        try:
            return bridge.save_ins_config(
                payload.source_root,
                provider=payload.provider,
                name=payload.name,
                insurance_type=payload.insurance_type,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/versicherungen/scan")
    def scan_documents(payload: InsuranceScanRequest | None = None) -> dict[str, Any]:
        req = payload or InsuranceScanRequest()
        try:
            result = bridge.scan_ins(
                provider=req.provider,
                source_root=req.source_root,
                dry_run=req.dry_run,
                reparse=req.reparse,
            )
            return result
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/versicherungen/upload")
    def upload_document(payload: InsuranceUploadRequest) -> dict[str, Any]:
        try:
            raw_bytes = base64.b64decode(payload.content_base64)
        except (binascii.Error, ValueError) as exc:
            raise HTTPException(status_code=400, detail=f"Ungültige Base64-Daten: {exc}") from exc
        try:
            saved = bridge.save_insurance_file(
                provider=payload.provider,
                target_category=payload.target_category,
                filename=payload.filename,
                raw_bytes=raw_bytes,
            )
            scan_result = bridge.scan_ins(provider=payload.provider, dry_run=False) if payload.auto_scan else None
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {
            "ok": True,
            "saved_path": str(saved),
            "filename": saved.name,
            "subfolder": saved.parent.name,
            "scan_result": scan_result,
        }

    @router.get("/api/versicherungen/stats")
    def get_stats(provider: Annotated[str | None, Query()] = "universa") -> dict[str, Any]:
        try:
            return bridge.ins_stats(provider=provider)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/versicherungen/documents")
    def list_documents(
        provider: Annotated[str | None, Query()] = "universa",
        category: Annotated[str | None, Query()] = None,
        status: Annotated[str | None, Query()] = None,
        needs_review: Annotated[bool | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=5000)] = 500,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        try:
            return bridge.list_ins_docs(
                provider=provider,
                category=category,
                status=status,
                needs_review=needs_review,
                date_from=date_from,
                date_to=date_to,
                query=q,
                limit=limit,
                offset=offset,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/versicherungen/documents/{doc_id}")
    def get_document(doc_id: str) -> dict[str, Any]:
        try:
            return bridge.get_ins_doc(doc_id)
        except CoreBridgeError as exc:
            code = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=code, detail=str(exc)) from exc

    @router.put("/api/versicherungen/documents/{doc_id}")
    def update_document(doc_id: str, payload: InsuranceDocUpdateRequest) -> dict[str, Any]:
        try:
            updates = payload.model_dump(exclude_unset=True)
            return bridge.save_ins_doc(doc_id, updates)
        except CoreBridgeError as exc:
            code = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=code, detail=str(exc)) from exc

    @router.get("/api/versicherungen/documents/{doc_id}/file")
    def serve_document_file(doc_id: str) -> FileResponse:
        """Stream the original read-only insurance document file directly from its source_path."""
        try:
            resp = bridge.get_ins_doc(doc_id)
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

    # --- Guided uniVersa Portal Import ---

    @router.get("/api/import/universa/state")
    def get_universa_state() -> dict[str, Any]:
        return universa_session.get_state()

    @router.post("/api/import/universa/start")
    async def start_universa_import(payload: UniversaStartRequest) -> dict[str, Any]:
        try:
            return await universa_session.start(
                external_window=payload.external_window,
                target_category=payload.target_category,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.put("/api/import/universa/category")
    async def set_universa_category(payload: UniversaCategoryRequest) -> dict[str, Any]:
        return await universa_session.set_target_category(payload.target_category)

    @router.post("/api/import/universa/scan")
    async def scan_universa_import() -> dict[str, Any]:
        return await universa_session.scan_now()

    @router.post("/api/import/universa/close")
    async def close_universa_import() -> dict[str, Any]:
        return await universa_session.close_and_scan()

    @router.post("/api/import/universa/cancel")
    async def cancel_universa_import() -> dict[str, Any]:
        return await universa_session.cancel()

    @router.websocket("/ws/import/universa")
    async def universa_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        await universa_session.register_ws(websocket)
        try:
            while True:
                data = await websocket.receive_json()
                if isinstance(data, dict):
                    await universa_session.handle_ws_input(data)
        except WebSocketDisconnect:
            pass
        finally:
            universa_session.unregister_ws(websocket)

    # --- Standard Life (Snapshot Overview & Guided Portal Import) ---

    @router.get("/api/versicherungen/standard-life")
    def get_standard_life_overview() -> dict[str, Any]:
        return bridge.get_standard_life_overview()

    # --- Allianz (Direktversicherung / Standmitteilungen Overview) ---

    @router.get("/api/versicherungen/allianz")
    def get_allianz_overview() -> dict[str, Any]:
        return bridge.get_allianz_overview()

    @router.get("/api/versicherungen/allianz/file/{filename}")
    def serve_allianz_file(filename: str) -> FileResponse:
        """Stream a read-only Allianz PDF directly from the Allianz documents folder."""
        overview = bridge.get_allianz_overview()
        root = Path(str(overview.get("source_root") or "")).resolve()
        candidate = (root / Path(filename).name).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Allianz-Dokument nicht gefunden: {filename}")
        media_type, _ = mimetypes.guess_type(str(candidate))
        return FileResponse(
            path=candidate,
            media_type=media_type or "application/pdf",
            headers={"Content-Disposition": f'inline; filename="{candidate.name}"'},
        )

    # --- BMW Altersvorsorge (Alterskapital, Zusatzvorsorge & VIFA AVWL Overview) ---

    @router.get("/api/versicherungen/bmw-altersvorsorge")
    def get_bmw_altersvorsorge_overview() -> dict[str, Any]:
        return bridge.get_bmw_altersvorsorge_overview()

    @router.get("/api/versicherungen/bmw-altersvorsorge/documents/{filename}")
    def serve_bmw_altersvorsorge_document(filename: str) -> FileResponse:
        """Stream a read-only BMW Altersvorsorge PDF directly from the local archive folder."""
        overview = bridge.get_bmw_altersvorsorge_overview()
        docs_root = Path(str(overview.get("source_root") or "")).resolve()
        candidate = (docs_root / filename).resolve()
        if candidate.parent != docs_root or not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Dokument nicht gefunden: {filename}")
        media_type, _ = mimetypes.guess_type(str(candidate))
        return FileResponse(
            path=candidate,
            media_type=media_type or "application/pdf",
            headers={"Content-Disposition": f'inline; filename="{candidate.name}"'},
        )

    # --- Rentenversicherung (BfA / Deutsche Rentenversicherung) ---

    @router.get("/api/versicherungen/rentenversicherung-bfa")
    def get_rentenversicherung_bfa_overview() -> dict[str, Any]:
        return bridge.get_rentenversicherung_bfa_overview()

    @router.get("/api/versicherungen/rentenversicherung-bfa/file/{filename}")
    def serve_rentenversicherung_bfa_file(filename: str) -> FileResponse:
        """Stream a read-only Rentenversicherung PDF directly from the local documents folder."""
        overview = bridge.get_rentenversicherung_bfa_overview()
        root = Path(str(overview.get("source_root") or "")).resolve()
        candidate = (root / Path(filename).name).resolve()
        if not candidate.is_relative_to(root) or not candidate.is_file():
            raise HTTPException(status_code=404, detail=f"Rentenversicherung-Dokument nicht gefunden: {filename}")
        media_type, _ = mimetypes.guess_type(str(candidate))
        return FileResponse(
            path=candidate,
            media_type=media_type or "application/pdf",
            headers={"Content-Disposition": f'inline; filename="{candidate.name}"'},
        )

    if standard_life_session is not None:

        @router.get("/api/import/standard-life/state")
        def get_standard_life_state() -> dict[str, Any]:
            return standard_life_session.get_state()

        @router.post("/api/import/standard-life/start")
        async def start_standard_life_import(payload: StandardLifeStartRequest | None = None) -> dict[str, Any]:
            req = payload or StandardLifeStartRequest()
            try:
                return await standard_life_session.start(external_window=req.external_window)
            except RuntimeError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

        @router.post("/api/import/standard-life/extract")
        async def extract_standard_life_import() -> dict[str, Any]:
            try:
                return await standard_life_session.extract_now()
            except RuntimeError as exc:
                raise HTTPException(status_code=409, detail=str(exc)) from exc

        @router.post("/api/import/standard-life/close")
        async def close_standard_life_import(payload: StandardLifeCloseRequest | None = None) -> dict[str, Any]:
            req = payload or StandardLifeCloseRequest()
            return await standard_life_session.close_session(logout=req.logout)

        @router.post("/api/import/standard-life/cancel")
        async def cancel_standard_life_import() -> dict[str, Any]:
            return await standard_life_session.cancel()

        @router.websocket("/ws/import/standard-life")
        async def standard_life_ws(websocket: WebSocket) -> None:
            await websocket.accept()
            await standard_life_session.register_ws(websocket)
            try:
                while True:
                    data = await websocket.receive_json()
                    if isinstance(data, dict):
                        await standard_life_session.handle_ws_input(data)
            except WebSocketDisconnect:
                pass
            finally:
                standard_life_session.unregister_ws(websocket)

    return router
