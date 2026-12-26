"""FastAPI router for Banking accounts, transactions and guided SSKM / DKB imports."""

from __future__ import annotations

import base64
import binascii
import html
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query, WebSocket, WebSocketDisconnect
from fastapi.responses import HTMLResponse
from pydantic import BaseModel

from web.core_bridge import CoreBridge, CoreBridgeError
from web.dkb_session import DKB_STEPS, DkbImportSession
from web.sskm_session import SSKM_STEPS, SskmImportSession
from web.windows_keystore import KeystoreError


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
    keystore_name: str | None = None
    date_from: str | None = None


class SskmDirectEtlRequest(BaseModel):
    """Direct CSV ETL import request (existing file path or base64-uploaded CSV)."""

    input_path: str | None = None
    filename: str | None = None
    content_base64: str | None = None
    include_pending: bool = False
    dry_run: bool = False


class Psd2ConfigRequest(BaseModel):
    """Enable Banking PSD2 settings for DKB (private key content is never returned)."""

    application_id: str | None = None
    private_key_path: str | None = None
    private_key_pem: str | None = None
    aspsp_name: str | None = None
    aspsp_country: str | None = None
    redirect_url: str | None = None


class Psd2SyncRequest(BaseModel):
    """Options for fetching bank transactions via PSD2 API."""

    date_from: str | None = None
    include_pending: bool = False
    dry_run: bool = False


class Psd2CompleteRequest(BaseModel):
    """Manual redirect URL or authorization code pasted after HTTPS redirect."""

    callback_url: str


class DownloadsImportRequest(BaseModel):
    """Options for 1-click CSV import from the user's Downloads folder."""

    filename: str | None = None
    include_pending: bool = False
    dry_run: bool = False


def _psd2_callback_page(title: str, message: str, ok: bool) -> HTMLResponse:
    color = "#1a7f37" if ok else "#b42318"
    body = f"""<!DOCTYPE html>
<html lang="de"><head><meta charset="UTF-8" /><title>{html.escape(title)}</title></head>
<body style="font-family:Segoe UI,Arial,sans-serif;max-width:560px;margin:60px auto;">
<h2 style="color:{color}">{html.escape(title)}</h2>
<p>{html.escape(message)}</p>
<p>Du kannst dieses Fenster schließen und zur Home-Office App zurückkehren.</p>
</body></html>"""
    return HTMLResponse(content=body, status_code=200 if ok else 400)


def create_banking_router(
    bridge: CoreBridge,
    sskm_session: SskmImportSession,
    dkb_session: DkbImportSession,
) -> APIRouter:
    """Create the FastAPI APIRouter for Banking endpoints and SSKM/DKB WebSockets."""
    router = APIRouter(tags=["banking"])

    @router.get("/api/banks")
    def list_banks() -> dict[str, Any]:
        try:
            return bridge.list_banks()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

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
                keystore_name=payload.keystore_name,
                date_from=payload.date_from,
            )
        except (KeystoreError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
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

    @router.get("/api/import/dkb/script")
    def get_dkb_script() -> dict[str, Any]:
        return {
            "script_path": "scripts/dkb_export.py",
            "source": dkb_session.get_script_source(),
            "steps": DKB_STEPS,
            "csv_files": bridge.list_csv_files(),
        }

    @router.get("/api/import/dkb/state")
    def get_dkb_state() -> dict[str, Any]:
        return dkb_session.get_state()

    @router.post("/api/import/dkb/start")
    async def start_dkb_import(payload: SskmStartRequest) -> dict[str, Any]:
        try:
            return await dkb_session.start(
                external_window=payload.external_window,
                include_pending=payload.include_pending,
                keystore_name=payload.keystore_name,
                date_from=payload.date_from,
            )
        except (KeystoreError, ValueError) as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/import/dkb/continue")
    async def continue_dkb_import() -> dict[str, Any]:
        try:
            return await dkb_session.continue_step()
        except RuntimeError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc

    @router.post("/api/import/dkb/logout")
    async def logout_dkb_import() -> dict[str, Any]:
        return await dkb_session.logout_and_close()

    @router.post("/api/import/dkb/cancel")
    async def cancel_dkb_import() -> dict[str, Any]:
        return await dkb_session.cancel()

    @router.post("/api/import/dkb/etl")
    def run_direct_dkb_etl(payload: SskmDirectEtlRequest) -> dict[str, Any]:
        target_path = payload.input_path
        if payload.content_base64:
            try:
                raw_bytes = base64.b64decode(payload.content_base64)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(status_code=400, detail=f"Ungültige Base64-CSV-Daten: {exc}") from exc
            saved = bridge.save_uploaded_csv(payload.filename or "dkb_upload.csv", raw_bytes)
            target_path = str(saved)

        try:
            result = bridge.run_etl_dkb(
                input_path=target_path,
                include_pending=payload.include_pending,
                dry_run=payload.dry_run,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        mode_label = "Dry-Run" if payload.dry_run else "Direkt-Import"
        dkb_session.set_last_etl_result(
            result,
            f"DKB CSV {mode_label} abgeschlossen: {result.get('inserted', 0)} neu, "
            f"{result.get('skipped_duplicate', 0)} Duplikate, "
            f"{result.get('skipped_pending', 0)} vorgemerkt.",
        )
        return {"etl_result": result, "csv_files": bridge.list_csv_files()}

    @router.post("/api/import/paypal/etl")
    def run_direct_paypal_etl(payload: SskmDirectEtlRequest) -> dict[str, Any]:
        target_path = payload.input_path
        if payload.content_base64:
            try:
                raw_bytes = base64.b64decode(payload.content_base64)
            except (binascii.Error, ValueError) as exc:
                raise HTTPException(
                    status_code=400, detail=f"Ungültige Base64-CSV-Daten: {exc}"
                ) from exc
            saved = bridge.save_uploaded_csv(payload.filename or "paypal_upload.csv", raw_bytes)
            target_path = str(saved)

        try:
            result = bridge.run_etl_paypal(
                input_path=target_path,
                include_pending=payload.include_pending,
                dry_run=payload.dry_run,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        return {"etl_result": result, "csv_files": bridge.list_csv_files()}

    @router.get("/api/import/{bank_id}/downloads")
    def list_bank_downloads_csvs(bank_id: str) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        files = bridge.list_downloads_csvs(bid)
        return {"bank_id": bid, "files": files, "latest": files[0] if files else None}

    @router.post("/api/import/{bank_id}/downloads/import")
    def import_bank_from_downloads(
        bank_id: str, payload: DownloadsImportRequest
    ) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        try:
            result = bridge.import_from_downloads(
                bid,
                filename=payload.filename,
                include_pending=payload.include_pending,
                dry_run=payload.dry_run,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

        mode_label = "Dry-Run" if payload.dry_run else "Downloads-Import"
        target_session = sskm_session if bid == "sskm" else (dkb_session if bid == "dkb" else None)
        if target_session is not None:
            target_session.set_last_etl_result(
                result,
                f"{bid.upper()} CSV {mode_label} abgeschlossen: {result.get('inserted', 0)} neu, "
                f"{result.get('skipped_duplicate', 0)} Duplikate, "
                f"{result.get('skipped_pending', 0)} vorgemerkt.",
            )
        return {
            "etl_result": result,
            "downloads": bridge.list_downloads_csvs(bid),
            "csv_files": bridge.list_csv_files(),
        }

    def _validate_psd2_bank(bank_id: str) -> str:
        normalized = bank_id.strip().lower()
        if normalized not in ("sskm", "dkb", "paypal"):
            raise HTTPException(status_code=404, detail=f"Unbekannte Bank: {bank_id}")
        return normalized

    @router.get("/api/import/{bank_id}/psd2/status")
    def get_psd2_status(bank_id: str) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        try:
            return bridge.psd2_status(bid)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/api/import/{bank_id}/psd2/config")
    def update_psd2_config(bank_id: str, payload: Psd2ConfigRequest) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        try:
            return bridge.psd2_update_config(bid, **payload.model_dump())
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/import/{bank_id}/psd2/auth")
    def start_psd2_auth(bank_id: str) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        try:
            return bridge.psd2_start_auth(bid)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/api/import/{bank_id}/psd2/complete")
    def complete_psd2_auth_manual(bank_id: str, payload: Psd2CompleteRequest) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        try:
            return bridge.psd2_complete_auth_from_url(bid, callback_url=payload.callback_url)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/api/import/{bank_id}/psd2/callback", response_class=HTMLResponse)
    def psd2_callback(
        bank_id: str,
        code: Annotated[str | None, Query()] = None,
        state: Annotated[str | None, Query()] = None,
        error: Annotated[str | None, Query()] = None,
        error_description: Annotated[str | None, Query()] = None,
    ) -> HTMLResponse:
        bid = _validate_psd2_bank(bank_id)
        label = bid.upper()
        if error:
            return _psd2_callback_page(
                f"{label}-Freigabe abgebrochen", error_description or error, ok=False
            )
        if not code:
            return _psd2_callback_page(
                f"{label}-Freigabe fehlgeschlagen", "Kein Autorisierungs-Code erhalten.", ok=False
            )
        try:
            status = bridge.psd2_complete_auth(bid, code=code, state=state)
        except CoreBridgeError as exc:
            return _psd2_callback_page(f"{label}-Freigabe fehlgeschlagen", str(exc), ok=False)
        return _psd2_callback_page(
            f"{label} erfolgreich verbunden",
            f"{status.get('account_count', 0)} Konto/Konten verknüpft, "
            f"gültig bis {status.get('valid_until') or 'unbekannt'}.",
            ok=True,
        )

    @router.post("/api/import/{bank_id}/psd2/sync")
    def run_psd2_sync(bank_id: str, payload: Psd2SyncRequest) -> dict[str, Any]:
        bid = _validate_psd2_bank(bank_id)
        label = bid.upper()
        try:
            result = bridge.run_psd2_sync(
                bid,
                date_from=payload.date_from,
                include_pending=payload.include_pending,
                dry_run=payload.dry_run,
            )
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        mode_label = "Dry-Run" if payload.dry_run else "Abruf"
        target_session = sskm_session if bid == "sskm" else (dkb_session if bid == "dkb" else None)
        if target_session is not None:
            target_session.set_last_etl_result(
                result,
                f"{label} PSD2-{mode_label} abgeschlossen: {result.get('inserted', 0)} neu, "
                f"{result.get('skipped_duplicate', 0)} Duplikate, "
                f"{result.get('skipped_pending', 0)} vorgemerkt.",
            )
        return {"etl_result": result, "psd2": bridge.psd2_status(bid)}

    @router.websocket("/ws/import/dkb/browser")
    async def dkb_browser_ws(websocket: WebSocket) -> None:
        await websocket.accept()
        await dkb_session.register_client(websocket)
        try:
            while True:
                msg = await websocket.receive_json()
                if isinstance(msg, dict):
                    await dkb_session.handle_browser_input(msg)
        except WebSocketDisconnect:
            pass
        finally:
            dkb_session.unregister_client(websocket)

    return router
