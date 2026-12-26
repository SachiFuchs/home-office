"""FastAPI router for the Home-Office Index Client (Scanner-Ablage)."""

from __future__ import annotations

import mimetypes
from pathlib import Path
from typing import Annotated, Any

from fastapi import APIRouter, HTTPException, Query
from fastapi.responses import FileResponse
from pydantic import BaseModel

from core.index_client.index_analyzer import IndexAnalyzer
from core.index_client.index_config_store import (
    DEFAULT_AI_PROMPT_TEMPLATE,
    DEFAULT_AI_SYSTEM_INSTRUCTION,
)
from core.index_client.index_doc_store import IndexDocStore
from core.index_client.similarity_matcher import SimilarityMatcher
from scripts.ocr_make_readable_pdf import convert_pdf_to_searchable
from web.ai_suggester import AiDocumentSuggester
from web.core_bridge import CoreBridge, CoreBridgeError


class IndexConfigUpdateRequest(BaseModel):
    """Editable Index Client configuration fields."""

    scan_root: str | None = None
    target_root: str | None = None
    backup_dir: str | None = None
    trash_dir: str | None = None
    backup_enabled: bool | None = None
    auto_rescan_domains: bool | None = None
    auto_ocr_enabled: bool | None = None
    ocr_lang: str | None = None
    ocr_dpi: int | None = None
    max_folder_depth: int | None = None
    excluded_folders: list[str] | None = None
    ignored_dates: list[str] | None = None
    ai_model: str | None = None
    ai_keystore_name: str | None = None
    ai_notes: list[str] | None = None
    ai_system_instruction: str | None = None
    ai_prompt_template: str | None = None


class AiNoteAddRequest(BaseModel):
    """Payload to append a single persistent AI learning hint."""

    note: str


class FolderCreateRequest(BaseModel):
    """Payload to create a new multi-level subfolder inside target_root."""

    relpath: str


class IndexExecuteRequest(BaseModel):
    """Payload to move/rename a scanned PDF and write its individual JSON metadata."""

    filename: str
    target_relpath: str
    doc_date: str | None = None
    doc_name: str = ""
    doc_sub_name: str = ""
    custom_filename: str = ""
    tags: list[str] = []
    notes: str | None = None
    backup_enabled: bool | None = None
    create_missing_dir: bool = True
    suggestion_source: str = "manual"
    matched_rule_id: str | None = None
    confidence: float | None = None
    extracted_metadata: dict[str, Any] | None = None
    ai_feedback: dict[str, Any] | None = None


class IndexDeleteRequest(BaseModel):
    """Payload to move a scanned PDF into Scan\\deleted."""

    filename: str


class RuleSaveRequest(BaseModel):
    """Payload to create or update a rule in rules.json."""

    id: str | None = None
    name: str
    origin: str = "learned"
    enabled: bool = True
    priority: int = 100
    stop_rules: bool = False
    conditions: list[Any]
    exclude_patterns: list[str] = []
    target_relpath: str
    doc_name: str = ""
    doc_sub_name: str = ""
    tags: list[str] = []


class RuleTestRequest(BaseModel):
    """Payload to test text against all enabled rules."""

    text: str
    doc_date: str | None = None


class AiSuggestRequest(BaseModel):
    """Optional parameters for triggering an on-demand AI suggestion."""

    force_refresh: bool = False


class OcrRunRequest(BaseModel):
    """Optional parameters for manual OCR conversion of an inbox PDF."""

    force: bool = False


def create_index_client_router(
    bridge: CoreBridge,
    ai_suggester: AiDocumentSuggester,
) -> APIRouter:
    """Create the FastAPI APIRouter for `/api/index` endpoints."""
    router = APIRouter(prefix="/api/index", tags=["index-client"])

    @router.get("/config")
    def get_config() -> dict[str, Any]:
        try:
            resp = bridge.idx_config()
            resp["defaults"] = {
                "ai_system_instruction": DEFAULT_AI_SYSTEM_INSTRUCTION,
                "ai_prompt_template": DEFAULT_AI_PROMPT_TEMPLATE,
            }
            return resp
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/config")
    def save_config(payload: IndexConfigUpdateRequest) -> dict[str, Any]:
        try:
            resp = bridge.idx_config_save(payload.model_dump(exclude_unset=True))
            ai_suggester.clear_cache()
            return resp
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/ai-notes")
    def add_ai_note(payload: AiNoteAddRequest) -> dict[str, Any]:
        cleaned = payload.note.strip()
        if not cleaned:
            raise HTTPException(status_code=400, detail="KI-Hinweis darf nicht leer sein")
        try:
            cfg = bridge.idx_config()["config"]
            notes = list(cfg.get("ai_notes") or [])
            added = cleaned not in notes
            if added:
                notes.append(cleaned)
                bridge.idx_config_save({"ai_notes": notes})
                ai_suggester.clear_cache()
            return {"ok": True, "added": added, "ai_notes": notes}
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/folders")
    def list_folders(max_depth: Annotated[int | None, Query(ge=1, le=8)] = None) -> dict[str, Any]:
        try:
            return bridge.idx_folders(max_depth=max_depth)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/folders")
    def create_folder(payload: FolderCreateRequest) -> dict[str, Any]:
        try:
            return bridge.idx_folder_create(payload.relpath)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/inbox")
    def list_inbox() -> dict[str, Any]:
        try:
            return bridge.idx_inbox()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/inbox/{filename}/analyze")
    def analyze_inbox_file(filename: str) -> dict[str, Any]:
        try:
            analyzed = bridge.idx_analyze(filename)
            cfg = bridge.idx_config()["config"]
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        ocr_info: dict[str, Any] | None = None
        if not analyzed.get("has_text_layer") and cfg.get("auto_ocr_enabled", True):
            try:
                pdf_path = IndexAnalyzer(bridge.home_dir).resolve_inbox_file(filename)
                ocr_backup = bridge.home_dir / "data" / "index_client" / "ocr_backups"
                ocr_info = convert_pdf_to_searchable(
                    pdf_path,
                    dpi=int(cfg.get("ocr_dpi", 150)),
                    lang=str(cfg.get("ocr_lang", "de-DE")),
                    backup_dir=ocr_backup,
                )
                analyzed = bridge.idx_analyze(filename)
            except (OSError, RuntimeError, ValueError, CoreBridgeError) as exc:
                ocr_info = {"status": "error", "error": str(exc)}

        analyzed["ocr_result"] = ocr_info
        return analyzed

    @router.post("/inbox/{filename}/ocr")
    def run_ocr_on_inbox_file(filename: str, payload: OcrRunRequest | None = None) -> dict[str, Any]:
        req = payload or OcrRunRequest()
        try:
            cfg = bridge.idx_config()["config"]
            pdf_path = IndexAnalyzer(bridge.home_dir).resolve_inbox_file(filename)
            ocr_backup = bridge.home_dir / "data" / "index_client" / "ocr_backups"
            ocr_info = convert_pdf_to_searchable(
                pdf_path,
                dpi=int(cfg.get("ocr_dpi", 150)),
                lang=str(cfg.get("ocr_lang", "de-DE")),
                force=req.force,
                backup_dir=ocr_backup,
            )
            analyzed = bridge.idx_analyze(filename)
            analyzed["ocr_result"] = ocr_info
            return analyzed
        except (ValueError, FileNotFoundError, CoreBridgeError, RuntimeError) as exc:
            status = 404 if isinstance(exc, FileNotFoundError) else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.post("/inbox/{filename}/ai-suggest")
    def ai_suggest_file(filename: str, payload: AiSuggestRequest | None = None) -> dict[str, Any]:
        req = payload or AiSuggestRequest()
        try:
            analyzed = bridge.idx_analyze(filename)
            cfg = bridge.idx_config()["config"]
            folders = bridge.idx_folders().get("paths", [])
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        history = IndexDocStore(bridge.home_dir).load_all()
        similar_examples = SimilarityMatcher().find_top_matches(
            analyzed.get("learning_tokens") or [],
            history,
            limit=5,
            min_score=0.08,
        )
        correction_examples = [
            rec
            for rec in history
            if rec.get("status") == "indexed"
            and isinstance(rec.get("ai_feedback"), dict)
            and rec["ai_feedback"].get("corrected")
        ][:6]

        return ai_suggester.suggest(
            sha256=str(analyzed.get("sha256") or ""),
            filename=filename,
            text=str(analyzed.get("text") or ""),
            available_folders=folders,
            default_date=analyzed.get("default_date"),
            model=str(cfg.get("ai_model") or "gemini-helium"),
            keystore_name=str(cfg.get("ai_keystore_name") or "home-office-gemini"),
            system_instruction=cfg.get("ai_system_instruction"),
            prompt_template=cfg.get("ai_prompt_template"),
            ai_notes=cfg.get("ai_notes") or [],
            similar_examples=similar_examples,
            correction_examples=correction_examples,
            force_refresh=req.force_refresh,
        )

    @router.get("/inbox/{filename}/file")
    def serve_inbox_file(filename: str) -> FileResponse:
        try:
            file_path = IndexAnalyzer(bridge.home_dir).resolve_inbox_file(filename)
        except (ValueError, FileNotFoundError) as exc:
            status = 404 if isinstance(exc, FileNotFoundError) else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

        return FileResponse(
            path=file_path,
            media_type="application/pdf",
            headers={"Content-Disposition": f'inline; filename="{file_path.name}"'},
        )

    @router.post("/execute")
    def execute_move(payload: IndexExecuteRequest) -> dict[str, Any]:
        try:
            resp = bridge.idx_execute(payload.model_dump(exclude_none=True))
            ai_suggester.clear_cache()
            return resp
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.post("/delete")
    def delete_file(payload: IndexDeleteRequest) -> dict[str, Any]:
        try:
            return bridge.idx_delete(payload.filename)
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.post("/undo/{index_id}")
    def undo_action(index_id: str) -> dict[str, Any]:
        try:
            return bridge.idx_undo(index_id)
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.get("/history")
    def list_history(
        status: Annotated[str | None, Query()] = None,
        folder: Annotated[str | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
        limit: Annotated[int, Query(ge=0, le=5000)] = 200,
        offset: Annotated[int, Query(ge=0)] = 0,
    ) -> dict[str, Any]:
        try:
            return bridge.idx_history(status=status, folder=folder, query=q, limit=limit, offset=offset)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.get("/history/{index_id}")
    def get_history_item(index_id: str) -> dict[str, Any]:
        try:
            return bridge.idx_history_get(index_id)
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.get("/history/{index_id}/file")
    def serve_history_file(index_id: str) -> FileResponse:
        try:
            resp = bridge.idx_history_get(index_id)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=404, detail=str(exc)) from exc
        rec = resp.get("record", {})
        file_path = Path(str(rec.get("target_fullpath") or ""))
        if not file_path.is_file():
            raise HTTPException(status_code=404, detail=f"Zieldatei nicht gefunden: {file_path}")
        media_type, _ = mimetypes.guess_type(str(file_path))
        return FileResponse(
            path=file_path,
            media_type=media_type or "application/pdf",
            headers={"Content-Disposition": f'inline; filename="{file_path.name}"'},
        )

    @router.get("/rules")
    def list_rules() -> dict[str, Any]:
        try:
            return bridge.idx_rules_list()
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.post("/rules")
    def create_rule(payload: RuleSaveRequest) -> dict[str, Any]:
        try:
            return bridge.idx_rule_save(payload.model_dump())
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.put("/rules/{rule_id}")
    def update_rule(rule_id: str, payload: RuleSaveRequest) -> dict[str, Any]:
        try:
            data = payload.model_dump()
            data["id"] = rule_id
            return bridge.idx_rule_save(data)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    @router.delete("/rules/{rule_id}")
    def delete_rule(rule_id: str) -> dict[str, Any]:
        try:
            return bridge.idx_rule_delete(rule_id)
        except CoreBridgeError as exc:
            status = 404 if "nicht gefunden" in str(exc).lower() else 400
            raise HTTPException(status_code=status, detail=str(exc)) from exc

    @router.post("/rules/test")
    def test_rules(payload: RuleTestRequest) -> dict[str, Any]:
        try:
            return bridge.idx_rule_test(payload.text, doc_date=payload.doc_date)
        except CoreBridgeError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return router
