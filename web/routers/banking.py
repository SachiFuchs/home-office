"""FastAPI router for Banking accounts, transactions and guided SSKM import."""

from __future__ import annotations

import base64
import binascii
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from pydantic import BaseModel

from web.core_bridge import CoreBridge, CoreBridgeError
from web.sskm_session import SSKM_STEPS, SskmImportSession


class AccountUpdateRequest(BaseModel):
    """Editable account metadata fields forwarded to ACCOUNT_SAVE."""

    name: str
    institution: str | None = None
    account_type: str | None = None
    iban: str | None = None
    account_number: str | None = None
    currency: str | None = None


class SskmStartRequest(BaseModel):
    """Options for starting a guided SSKM browser import session."""

    external_window: bool = False
    include_pending: bool = False


class SskmDirectEtlRequest(BaseModel):
    """Direct CSV ETL import request (existing file path or base64-uploaded CSV)."""

    input_path: str | None = None
    filename: str | None = None
    content_base64: str | None = None
    include_pending: bool = False
    dry_run: bool = False


def create_banking_router(bridge: CoreBridge, sskm_session: SskmImportSession) -> APIRouter:
    """Create the FastAPI APIRouter for Banking endpoints and SSKM WebSocket."""
    router = APIRouter(tags=["banking"])

    @router.get("/api/accounts")
    def list_accounts() -> dict[str, Any]:
        try:
            return bridge.list_accounts()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/api/accounts/{account_id}")
    def update_account(account_id: str, payload: AccountUpdateRequest) -> dict[str, Any]:
        try:
            return bridge.save_account(account_id, payload.model_dump(exclude_none=True))
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/transactions")
    def list_transactions(
        source: Annotated[str | None, Query()] = None,
        account_id: Annotated[str | None, Query()] = None,
        date_from: Annotated[str | None, Query()] = None,
        date_to: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
        min_amount: Annotated[float | None, Query()] = None,
        max_amount: Annotated[float | None, Query()] = None,
        status: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=5000)] = 500,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        try:
            return bridge.list_transactions(
                source=source,
                account_id=account_id,
                date_from=date_from,
                date_to=date_to,
                query=q,
                min_amount=min_amount,
                max_amount=max_amount,
                status=status,
                limit=limit,
                offset=offset,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/transactions/{transaction_id}")
    def get_transaction(transaction_id: str) -> dict[str, Any]:
        try:
            txn = bridge.get_transaction(transaction_id)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        if txn is None:
            raise HTTPException(status_code=404, detail=f"Buchung '{transaction_id}' nicht gefunden")
        return txn

    @router.get("/api/import/sskm/script")
    def get_sskm_script() -> dict[str, Any]:
        return {
            "script_path": "scripts/sskm_export.py",
            "source": sskm_session.get_script_source(),
            "steps": SSKM_STEPS,
            "csv_files": bridge.list_csv_files(),
        }

    @router.get("/api/import/sskm/state")
    def get_sskm_state() -> dict[str, Any]:
        return sskm_session.get_state()

    @router.post("/api/import/sskm/start")
    async def start_sskm_import(payload: SskmStartRequest) -> dict[str, Any]:
        try:
            return await sskm_session.start(
                external_window=payload.external_window,
                include_pending=payload.include_pending,
            )
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/import/sskm/continue")
    async def continue_sskm_import() -> dict[str, Any]:
        try:
            return await sskm_session.continue_step()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/import/sskm/logout")
    async def logout_sskm_import() -> dict[str, Any]:
        return await sskm_session.logout_and_close()

    @router.post("/api/import/sskm/cancel")
    async def cancel_sskm_import() -> dict[str, Any]:
        return await sskm_session.cancel()

    @router.post("/api/import/sskm/etl")
    def run_direct_sskm_etl(payload: SskmDirectEtlRequest) -> dict[str, Any]:
        target_path = payload.input_path
        if payload.content_base64:
            try:
                raw_bytes = base64.b64decode(payload.content_base64)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"Ungültige Base64-CSV-Daten: {exc}") from exc
            saved = bridge.save_uploaded_csv(payload.filename or "sskm_upload.csv", raw_bytes)
            target_path = str(saved)

        try:
            result = bridge.run_etl_sskm(
                input_path=target_path,
                include_pending=payload.include_pending,
                dry_run=payload.dry_run,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        mode_label = "Dry-Run" if payload.dry_run else "Direkt-Import"
        sskm_session.set_last_etl_result(
            result,
            f"CSV {mode_label} abgeschlossen: {result.get('inserted', 0)} neu, "
            f"{result.get('skipped_duplicate', 0)} Duplikate, "
            f"{result.get('skipped_pending', 0)} vorgemerkt.",
        )
        return {"etl_result": result, "csv_files": bridge.list_csv_files()}

    @router.websocket("/ws/import/sskm/browser")
    async def sskm_browser_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        await sskm_session.register_client(websocket)
        try:
            while True:
                msg = await websocket.receive_json()
                if isinstance(msg, dict):
                    await sskm_session.handle_browser_input(msg)
        except WebSocketDisconnect:
            pass
        finally:
            sskm_session.unregister_client(websocket)

    return router
