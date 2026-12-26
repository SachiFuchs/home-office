"""Atomic config & catalog store for the Index Client under data/index_client/."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from core.constants import (
    DEFAULT_INDEX_EXCLUDED_FOLDERS,
    DEFAULT_INDEX_MAX_DEPTH,
    DEFAULT_SCAN_BACKUP_DIR,
    DEFAULT_SCAN_ROOT,
    DEFAULT_SCAN_TRASH_DIR,
    DEFAULT_TARGET_ROOT,
    INDEX_CATALOG_FILENAME,
    INDEX_CLIENT_SUBDIR,
    INDEX_CONFIG_FILENAME,
    SCHEMA_VERSION,
)
from core.index_client.xlsm_rule_seed import XlsmRuleSeed

logger = logging.getLogger(__name__)


DEFAULT_AI_SYSTEM_INSTRUCTION: str = (
    "Du klassifizierst private gescannte PDF-Dokumente in bestehende mehrstufige Ordner "
    "und extrahierst zentrale Dokument-Metadaten. Antworte ausschließlich mit einem gültigen "
    "JSON-Objekt ohne Markdown-Codeblock."
)

DEFAULT_AI_PROMPT_TEMPLATE: str = (
    "Dateiname: {filename}\n"
    "Erkanntes Standarddatum: {default_date}\n\n"
    "Erlaubte Zielordner (mehrstufig):\n{folders}\n\n"
    "{learning_context}"
    "Textauszug des Dokuments:\n{text_excerpt}\n\n"
    "Gib ausschließlich JSON mit diesen Schlüsseln zurück:\n"
    '{{\n'
    '  "target_relpath": "genauer Zielordner aus der Liste oder sinnvoller Unterpfad",\n'
    '  "doc_date": "YYYY-MM-DD oder null",\n'
    '  "doc_name": "kurzer Dokumentname (z. B. Rechnung, Honorar, Verdienstnachweis, Bescheid)",\n'
    '  "doc_sub_name": "optionaler Zusatz (z. B. Aussteller, Monat, Thema)",\n'
    '  "tags": ["tag1", "tag2"],\n'
    '  "confidence": 0.90,\n'
    '  "reason": "kurze deutsche Begründung",\n'
    '  "extracted_metadata": {{\n'
    '    "doc_category": "invoice|payslip|contract|notice|receipt|statement|medical|insurance|other",\n'
    '    "sender": "Absender / Firma / Arzt oder null",\n'
    '    "invoice_number": "Rechnungs-/Belegnummer oder null",\n'
    '    "customer_number": "Kunden-/Vertrags-/Patientennummer oder null",\n'
    '    "amount_total": null,\n'
    '    "currency": "EUR",\n'
    '    "due_date": "YYYY-MM-DD oder null",\n'
    '    "iban": "IBAN oder null",\n'
    '    "line_items": [{{"description": "Position", "quantity": 1, "unit_price": 0.0, "total": 0.0}}]\n'
    '  }}\n'
    '}}'
)


class IndexConfigStore:
    """Reads and atomically writes data/index_client/config.json and catalog.json."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the store rooted at `<home_dir>/data/index_client/`."""
        self._dir = home_dir / INDEX_CLIENT_SUBDIR
        self._config_path = self._dir / INDEX_CONFIG_FILENAME
        self._catalog_path = self._dir / INDEX_CATALOG_FILENAME

    @property
    def base_dir(self) -> Path:
        """Return `<home_dir>/data/index_client/`."""
        return self._dir

    @property
    def config_path(self) -> Path:
        """Return path to `config.json`."""
        return self._config_path

    def default_config(self) -> dict[str, Any]:
        """Return the default configuration dictionary."""
        return {
            "schema_version": SCHEMA_VERSION,
            "scan_root": DEFAULT_SCAN_ROOT,
            "target_root": DEFAULT_TARGET_ROOT,
            "backup_dir": DEFAULT_SCAN_BACKUP_DIR,
            "trash_dir": DEFAULT_SCAN_TRASH_DIR,
            "backup_enabled": True,
            "auto_rescan_domains": True,
            "auto_ocr_enabled": True,
            "ocr_lang": "de-DE",
            "ocr_dpi": 150,
            "max_folder_depth": DEFAULT_INDEX_MAX_DEPTH,
            "excluded_folders": list(DEFAULT_INDEX_EXCLUDED_FOLDERS),
            "ignored_dates": [],
            "ai_model": "gemini-helium",
            "ai_keystore_name": "home-office-gemini",
            "ai_notes": [],
            "ai_system_instruction": DEFAULT_AI_SYSTEM_INSTRUCTION,
            "ai_prompt_template": DEFAULT_AI_PROMPT_TEMPLATE,
        }

    def load_config(self) -> dict[str, Any]:
        """Load configuration merged with defaults and runtime existence flags."""
        cfg = self.default_config()
        if self._config_path.exists():
            try:
                raw = json.loads(self._config_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    for key in cfg:
                        if key in raw and raw[key] is not None:
                            cfg[key] = raw[key]
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Konnte %s nicht lesen: %s", self._config_path, exc)
        scan_p = Path(str(cfg["scan_root"]))
        target_p = Path(str(cfg["target_root"]))
        cfg["scan_root_exists"] = scan_p.exists() and scan_p.is_dir()
        cfg["target_root_exists"] = target_p.exists() and target_p.is_dir()
        return cfg

    def save_config(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist configuration updates atomically."""
        cfg = self.load_config()
        cfg.pop("scan_root_exists", None)
        cfg.pop("target_root_exists", None)

        for str_key in (
            "scan_root",
            "target_root",
            "backup_dir",
            "trash_dir",
            "ocr_lang",
            "ai_model",
            "ai_keystore_name",
            "ai_system_instruction",
            "ai_prompt_template",
        ):
            if str_key in updates and updates[str_key] is not None:
                val = str(updates[str_key]).strip()
                if str_key in ("scan_root", "target_root") and not val:
                    raise ValueError(f"Feld '{str_key}' darf nicht leer sein")
                cfg[str_key] = val

        for bool_key in ("backup_enabled", "auto_rescan_domains", "auto_ocr_enabled"):
            if bool_key in updates and updates[bool_key] is not None:
                cfg[bool_key] = bool(updates[bool_key])

        if "ocr_dpi" in updates and updates["ocr_dpi"] is not None:
            dpi = int(updates["ocr_dpi"])
            if dpi < 72 or dpi > 600:
                raise ValueError("'ocr_dpi' muss zwischen 72 und 600 liegen")
            cfg["ocr_dpi"] = dpi

        if "max_folder_depth" in updates and updates["max_folder_depth"] is not None:
            depth = int(updates["max_folder_depth"])
            if depth < 1 or depth > 8:
                raise ValueError("'max_folder_depth' muss zwischen 1 und 8 liegen")
            cfg["max_folder_depth"] = depth

        for list_key in ("excluded_folders", "ignored_dates", "ai_notes"):
            if list_key in updates and updates[list_key] is not None:
                if not isinstance(updates[list_key], list):
                    raise TypeError(f"Feld '{list_key}' muss eine Liste sein")
                cfg[list_key] = [str(v).strip() for v in updates[list_key] if str(v).strip()]

        cfg["schema_version"] = SCHEMA_VERSION
        self._write_atomic(self._config_path, json.dumps(cfg, indent=2, ensure_ascii=False) + "\n")
        return {"ok": True, "config": self.load_config()}

    def load_catalog(self) -> dict[str, dict[str, list[str]]]:
        """Load folder -> doc_names/doc_sub_names catalog (auto-seeding if missing)."""
        if not self._catalog_path.exists():
            seed = XlsmRuleSeed.build_catalog()
            self._save_catalog_raw(seed)
            return seed
        try:
            raw = json.loads(self._catalog_path.read_text(encoding="utf-8"))
            if isinstance(raw, dict) and isinstance(raw.get("folders"), dict):
                return raw["folders"]
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Konnte %s nicht lesen: %s", self._catalog_path, exc)
        return XlsmRuleSeed.build_catalog()

    def record_catalog_entry(self, target_relpath: str, doc_name: str, doc_sub_name: str) -> None:
        """Learn newly used doc_name/doc_sub_name values for a target folder."""
        rel = target_relpath.strip().strip("/\\")
        if not rel:
            return
        catalog = self.load_catalog()
        entry = catalog.setdefault(rel, {"doc_names": [], "doc_sub_names": []})
        changed = False
        if doc_name and doc_name not in entry["doc_names"]:
            entry["doc_names"].append(doc_name)
            changed = True
        if doc_sub_name and doc_sub_name not in entry["doc_sub_names"]:
            entry["doc_sub_names"].append(doc_sub_name)
            changed = True
        if changed:
            self._save_catalog_raw(catalog)

    def _save_catalog_raw(self, folders: dict[str, dict[str, list[str]]]) -> None:
        """Write catalog.json atomically."""
        payload = {"schema_version": SCHEMA_VERSION, "folders": folders}
        self._write_atomic(self._catalog_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    @staticmethod
    def _write_atomic(path: Path, content: str) -> None:
        """Atomically write UTF-8 text via temp file and os.replace."""
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(prefix=".tmp_", dir=str(path.parent))
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
            os.replace(tmp_name, path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
