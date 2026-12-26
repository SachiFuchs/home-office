"""Command dispatcher for all IDX_* Index Client JSON core commands."""

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any

from core.index_client.folder_tree_service import FolderTreeService
from core.index_client.index_analyzer import IndexAnalyzer
from core.index_client.index_config_store import IndexConfigStore
from core.index_client.index_doc_store import IndexDocStore
from core.index_client.index_executor import IndexExecutor
from core.index_client.index_rule_store import IndexRuleStore
from core.index_client.rule_matcher import RuleMatcher

logger = logging.getLogger(__name__)


class IndexCommandDispatcher:
    """Routes validated `IDX_*` commands to Index Client services."""

    def __init__(self) -> None:
        """Initialize stateless folder and rule matching helpers."""
        self._folders = FolderTreeService()
        self._rule_matcher = RuleMatcher()

    def dispatch(self, command: str, home_dir: Path, request: dict[str, Any]) -> dict[str, Any]:
        """Dispatch a single `IDX_*` command."""
        if command == "IDX_CONFIG":
            return {"ok": True, "config": IndexConfigStore(home_dir).load_config()}
        if command == "IDX_CONFIG_SAVE":
            updates = request.get("config") if isinstance(request.get("config"), dict) else request
            return IndexConfigStore(home_dir).save_config(updates)
        if command == "IDX_FOLDERS":
            cfg = IndexConfigStore(home_dir).load_config()
            return self._folders.scan(
                cfg["target_root"],
                max_depth=int(request.get("max_depth", cfg.get("max_folder_depth", 4))),
                excluded_folders=cfg.get("excluded_folders", []),
            )
        if command == "IDX_FOLDER_CREATE":
            cfg = IndexConfigStore(home_dir).load_config()
            relpath = str(request.get("relpath") or "")
            return self._folders.create_subfolder(cfg["target_root"], relpath)
        if command == "IDX_INBOX":
            return IndexAnalyzer(home_dir).list_inbox()
        if command == "IDX_ANALYZE":
            return IndexAnalyzer(home_dir).analyze(str(request.get("filename") or ""))
        if command == "IDX_EXECUTE":
            return IndexExecutor(home_dir).execute_move(request)
        if command == "IDX_DELETE":
            return IndexExecutor(home_dir).delete_to_trash(str(request.get("filename") or ""))
        if command == "IDX_UNDO":
            return IndexExecutor(home_dir).undo(str(request.get("index_id") or ""))
        if command == "IDX_HISTORY":
            return IndexDocStore(home_dir).query(
                status=request.get("status"),
                folder=request.get("folder"),
                query=request.get("query"),
                limit=int(request.get("limit", 200)),
                offset=int(request.get("offset", 0)),
            )
        if command == "IDX_HISTORY_GET":
            idx_id = str(request.get("index_id") or "").strip()
            rec = IndexDocStore(home_dir).get(idx_id)
            if rec is None:
                raise FileNotFoundError(f"Index-Datensatz nicht gefunden: {idx_id}")
            target_p = Path(str(rec.get("target_fullpath") or ""))
            return {"ok": True, "record": rec, "file_exists": target_p.is_file()}
        if command == "IDX_RULES_LIST":
            rules = IndexRuleStore(home_dir).load()
            return {"ok": True, "count": len(rules), "rules": rules}
        if command == "IDX_RULE_SAVE":
            rule_data = request.get("rule")
            if not isinstance(rule_data, dict):
                raise TypeError("Feld 'rule' fehlt oder ist kein Objekt")
            saved, created = IndexRuleStore(home_dir).upsert(rule_data)
            return {"ok": True, "created": created, "rule": saved}
        if command == "IDX_RULE_DELETE":
            rid = str(request.get("rule_id") or "").strip()
            deleted = IndexRuleStore(home_dir).delete(rid)
            if not deleted:
                raise FileNotFoundError(f"Regel nicht gefunden: {rid}")
            return {"ok": True, "rule_id": rid}
        if command == "IDX_RULE_TEST":
            text = str(request.get("text") or "")
            doc_date = request.get("doc_date")
            rules = IndexRuleStore(home_dir).load()
            res = self._rule_matcher.match(text, rules, doc_date=doc_date)
            return {"ok": True, **res}
        raise ValueError(f"Unbekanntes Index-Kommando: {command}")
