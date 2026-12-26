"""Safe file move, backup, trash, and undo executor for the Index Client."""

from __future__ import annotations

import logging
import re
import shutil
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.index_client.document_metadata_extractor import DocumentMetadataExtractor
from core.index_client.folder_tree_service import FolderTreeService
from core.index_client.index_analyzer import IndexAnalyzer
from core.index_client.index_config_store import IndexConfigStore
from core.index_client.index_doc_store import IndexDocStore
from core.index_client.index_rule_store import IndexRuleStore
from core.index_client.pdf_text_extractor import PdfTextExtractor

logger = logging.getLogger(__name__)
_INVALID_FILENAME_CHARS = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
_ISO_DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")


class IndexExecutor:
    """Executes safe PDF move/rename, backup, trash, undo, and single-JSON persistence."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize executor bound to `home_dir`."""
        self._cfg_store = IndexConfigStore(home_dir)
        self._doc_store = IndexDocStore(home_dir)
        self._rule_store = IndexRuleStore(home_dir)
        self._analyzer = IndexAnalyzer(home_dir)
        self._folders = FolderTreeService()
        self._extractor = PdfTextExtractor()
        self._meta_extractor = DocumentMetadataExtractor()

    def execute_move(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Backup (optional), move & rename PDF into multi-level folder, and save single JSON."""
        filename = str(payload.get("filename") or "").strip()
        src_path = self._analyzer.resolve_inbox_file(filename)
        cfg = self._cfg_store.load_config()

        target_rel = str(payload.get("target_relpath") or "").strip().replace("\\", "/").strip("/")
        target_dir = self._folders.resolve_safe_target_dir(cfg["target_root"], target_rel)
        if payload.get("create_missing_dir", True):
            target_dir.mkdir(parents=True, exist_ok=True)
        elif not target_dir.is_dir():
            raise FileNotFoundError(f"Zielordner existiert nicht: {target_dir}")

        doc_date = self._validate_date(payload.get("doc_date"))
        doc_name = str(payload.get("doc_name") or "").strip()
        doc_sub = str(payload.get("doc_sub_name") or "").strip()
        custom_fn = str(payload.get("custom_filename") or "").strip()
        target_filename = self._build_target_filename(doc_date, doc_name, doc_sub, custom_fn)
        dest_path, collision_renamed = self._resolve_collision(target_dir / target_filename)

        extracted = self._extractor.extract(src_path, ignored_dates=cfg.get("ignored_dates"))
        raw_meta = payload.get("extracted_metadata")
        extracted_meta = (
            raw_meta
            if isinstance(raw_meta, dict)
            else self._meta_extractor.extract(src_path, extracted["text"], target_relpath=target_rel)
        )
        backup_enabled = bool(payload.get("backup_enabled", cfg.get("backup_enabled", True)))
        backup_path_str = self._create_backup(src_path, cfg.get("backup_dir")) if backup_enabled else None

        shutil.move(str(src_path), str(dest_path))

        index_id = f"idx_{extracted['sha256'][:16]}"
        now = datetime.now(UTC).isoformat()
        tags = [str(t).strip() for t in (payload.get("tags") or []) if str(t).strip()]
        matched_rule_id = payload.get("matched_rule_id") or None
        rescan_domain = (
            self._detect_rescan_domain(target_rel) if cfg.get("auto_rescan_domains", True) else None
        )

        record = {
            "index_id": index_id,
            "status": "indexed",
            "sha256": extracted["sha256"],
            "original_filename": src_path.name,
            "original_scan_path": str(src_path),
            "target_relpath": target_rel,
            "target_levels": [s for s in target_rel.split("/") if s],
            "target_filename": dest_path.name,
            "target_fullpath": str(dest_path),
            "collision_renamed": collision_renamed,
            "backup_path": backup_path_str,
            "doc_date": doc_date,
            "doc_name": doc_name,
            "doc_sub_name": doc_sub,
            "tags": tags,
            "notes": str(payload.get("notes") or "").strip() or None,
            "page_count": extracted["page_count"],
            "file_size": extracted["file_size"],
            "has_text_layer": extracted["has_text_layer"],
            "text_excerpt": extracted["text_excerpt"],
            "learning_tokens": extracted["learning_tokens"],
            "extracted_metadata": extracted_meta,
            "suggestion_source": str(payload.get("suggestion_source") or "manual"),
            "matched_rule_id": matched_rule_id,
            "confidence": payload.get("confidence"),
            "ai_feedback": payload.get("ai_feedback") if isinstance(payload.get("ai_feedback"), dict) else None,
            "domain_rescan_triggered": rescan_domain,
            "indexed_at": now,
            "updated_at": now,
        }
        saved = self._doc_store.save_record(record)
        self._cfg_store.record_catalog_entry(target_rel, doc_name, doc_sub)
        if matched_rule_id:
            self._rule_store.increment_hit(str(matched_rule_id))

        return {"ok": True, "record": saved, "rescan_domain": rescan_domain}

    def delete_to_trash(self, filename: str) -> dict[str, Any]:
        """Move a scan PDF into `trash_dir` (Scan\\deleted) and record single JSON."""
        src_path = self._analyzer.resolve_inbox_file(filename)
        cfg = self._cfg_store.load_config()
        trash_dir = Path(cfg["trash_dir"])
        trash_dir.mkdir(parents=True, exist_ok=True)
        dest_path, _ = self._resolve_collision(trash_dir / src_path.name)

        extracted = self._extractor.extract(src_path, ignored_dates=cfg.get("ignored_dates"))
        shutil.move(str(src_path), str(dest_path))

        now = datetime.now(UTC).isoformat()
        record = {
            "index_id": f"idx_{extracted['sha256'][:16]}",
            "status": "deleted",
            "sha256": extracted["sha256"],
            "original_filename": src_path.name,
            "original_scan_path": str(src_path),
            "target_relpath": "",
            "target_levels": [],
            "target_filename": dest_path.name,
            "target_fullpath": str(dest_path),
            "backup_path": None,
            "doc_date": extracted["default_date"],
            "doc_name": "",
            "doc_sub_name": "",
            "tags": [],
            "notes": "In Papierkorb verschoben",
            "page_count": extracted["page_count"],
            "file_size": extracted["file_size"],
            "has_text_layer": extracted["has_text_layer"],
            "text_excerpt": extracted["text_excerpt"],
            "learning_tokens": [],
            "suggestion_source": "manual",
            "matched_rule_id": None,
            "confidence": None,
            "domain_rescan_triggered": None,
            "indexed_at": now,
            "updated_at": now,
        }
        saved = self._doc_store.save_record(record)
        return {"ok": True, "record": saved}

    def undo(self, index_id: str) -> dict[str, Any]:
        """Move an indexed/deleted PDF back to `scan_root` and mark its JSON record undone."""
        rec = self._doc_store.get(index_id)
        if rec is None:
            raise FileNotFoundError(f"Index-Datensatz nicht gefunden: {index_id}")
        if rec.get("status") == "undone":
            raise ValueError("Aktion wurde bereits rückgängig gemacht")

        current_path = Path(str(rec.get("target_fullpath") or ""))
        if not current_path.is_file():
            raise FileNotFoundError(f"Zieldatei existiert nicht mehr: {current_path}")

        cfg = self._cfg_store.load_config()
        scan_root = Path(cfg["scan_root"])
        scan_root.mkdir(parents=True, exist_ok=True)
        orig_name = str(rec.get("original_filename") or current_path.name)
        restore_path, _ = self._resolve_collision(scan_root / orig_name)
        shutil.move(str(current_path), str(restore_path))

        rec["status"] = "undone"
        rec["restored_path"] = str(restore_path)
        rec["updated_at"] = datetime.now(UTC).isoformat()
        saved = self._doc_store.save_record(rec)
        return {"ok": True, "record": saved, "restored_path": str(restore_path)}

    @staticmethod
    def _validate_date(raw_date: Any) -> str | None:
        """Validate optional ISO YYYY-MM-DD date string."""
        if raw_date is None or str(raw_date).strip() == "":
            return None
        cleaned = str(raw_date).strip()
        if not _ISO_DATE_RE.match(cleaned):
            raise ValueError(f"Ungültiges Datumsformat (erwartet YYYY-MM-DD): {cleaned}")
        return cleaned

    @staticmethod
    def _build_target_filename(
        doc_date: str | None, doc_name: str, doc_sub: str, custom_fn: str
    ) -> str:
        """Build sanitized Windows-safe target `.pdf` filename."""
        if custom_fn:
            base = custom_fn[:-4] if custom_fn.lower().endswith(".pdf") else custom_fn
        else:
            parts = [p for p in (doc_date, doc_name, doc_sub) if p]
            if not parts:
                raise ValueError("Mindestens Datum, DocName oder DocSubName muss angegeben sein")
            base = "-".join(parts)
        safe = _INVALID_FILENAME_CHARS.sub("-", base).strip(" .")
        if not safe:
            raise ValueError("Erzeugter Dateiname ist leer")
        return f"{safe}.pdf"

    @staticmethod
    def _resolve_collision(path: Path) -> tuple[Path, bool]:
        """Ensure an existing target file is never overwritten by appending `_2`, `_3`, ..."""
        if not path.exists():
            return path, False
        stem, suffix = path.stem, path.suffix
        counter = 2
        while True:
            candidate = path.with_name(f"{stem}_{counter}{suffix}")
            if not candidate.exists():
                return candidate, True
            counter += 1

    @staticmethod
    def _create_backup(src_path: Path, backup_dir_str: str | None) -> str | None:
        """Copy source PDF to `Scan\\done\\` before moving."""
        if not backup_dir_str:
            return None
        bdir = Path(backup_dir_str)
        bdir.mkdir(parents=True, exist_ok=True)
        dest, _ = IndexExecutor._resolve_collision(bdir / src_path.name)
        shutil.copy2(str(src_path), str(dest))
        return str(dest)

    @staticmethod
    def _detect_rescan_domain(target_relpath: str) -> str | None:
        """Return managed domain name if `target_relpath` maps to Aerzte or uniVersa."""
        parts = [p.lower() for p in target_relpath.split("/") if p]
        if not parts:
            return None
        if parts[0] == "aerzte":
            return "aerzte"
        if parts[0] == "versicherungen" and len(parts) >= 2 and parts[1] == "universa":
            return "versicherungen"
        return None
