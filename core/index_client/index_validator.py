"""Validator for Index Client config, rules, and per-document JSON metadata."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from core.constants import INDEX_CLIENT_SUBDIR, INDEX_DOCS_SUBDIR, INDEX_ID_PATTERN, SCHEMA_VERSION
from core.index_client.index_config_store import IndexConfigStore
from core.index_client.index_rule_store import IndexRuleStore

logger = logging.getLogger(__name__)


class IndexValidator:
    """Validates data/index_client/ config, rules.json, and individual document JSON files."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize validator bound to `home_dir`."""
        self._home_dir = home_dir
        self._base = home_dir / INDEX_CLIENT_SUBDIR
        self._docs_dir = self._base / INDEX_DOCS_SUBDIR

    def validate(self) -> dict[str, Any]:
        """Return `{errors, warnings, counts}` compatible with Home-Office VALIDATE."""
        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        rules_count = 0
        docs_count = 0
        inbox_count = 0

        cfg = IndexConfigStore(self._home_dir).load_config()
        scan_root = Path(str(cfg["scan_root"]))
        if scan_root.is_dir():
            inbox_count = sum(1 for p in scan_root.iterdir() if p.is_file() and p.suffix.lower() == ".pdf")

        rule_store = IndexRuleStore(self._home_dir)
        if rule_store.rules_path.exists():
            rules_count = self._validate_rules(rule_store.rules_path, errors)

        if self._docs_dir.exists():
            docs_count = self._validate_docs(errors, warnings)

        return {
            "errors": errors,
            "warnings": warnings,
            "counts": {
                "index_inbox": inbox_count,
                "index_rules": rules_count,
                "index_documents": docs_count,
            },
        }

    def _validate_rules(self, rules_path: Path, errors: list[dict[str, str]]) -> int:
        """Validate rules.json structure and compile all regex patterns."""
        try:
            raw = json.loads(rules_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            errors.append({"where": "index_client/rules.json", "message": f"Ungültiges JSON: {exc}"})
            return 0
        if not isinstance(raw, dict) or not isinstance(raw.get("rules"), list):
            errors.append({"where": "index_client/rules.json", "message": "Feld 'rules' fehlt"})
            return 0

        seen_ids: set[str] = set()
        for idx, rule in enumerate(raw["rules"]):
            where = f"index_client/rules.json[{idx}]"
            rid = str(rule.get("id") or "")
            if not rid or rid in seen_ids:
                errors.append({"where": where, "message": f"Fehlende oder doppelte Regel-ID: '{rid}'"})
            seen_ids.add(rid)
            for cond in rule.get("conditions") or []:
                if cond.get("is_regex", True):
                    try:
                        re.compile(str(cond.get("pattern") or ""), re.IGNORECASE | re.MULTILINE)
                    except re.error as exc:
                        errors.append({"where": where, "message": f"Ungültige Regex: {exc}"})
        return len(raw["rules"])

    def _validate_docs(
        self, errors: list[dict[str, str]], warnings: list[dict[str, str]]
    ) -> int:
        """Validate all individual document JSON files under documents/."""
        count = 0
        for path in sorted(self._docs_dir.glob("*.json")):
            count += 1
            where = f"index_client/documents/{path.name}"
            try:
                doc = json.loads(path.read_text(encoding="utf-8"))
            except (OSError, json.JSONDecodeError) as exc:
                errors.append({"where": where, "message": f"Ungültiges JSON: {exc}"})
                continue
            if not isinstance(doc, dict):
                errors.append({"where": where, "message": "Dokument-Metadaten müssen ein Objekt sein"})
                continue
            if doc.get("schema_version") != SCHEMA_VERSION:
                errors.append({"where": where, "message": "Ungültige schema_version"})
            idx_id = str(doc.get("index_id") or "")
            if not INDEX_ID_PATTERN.match(idx_id):
                errors.append({"where": where, "message": f"Ungültige index_id: '{idx_id}'"})
            if doc.get("status") == "indexed":
                target = Path(str(doc.get("target_fullpath") or ""))
                if not target.is_file():
                    warnings.append({"where": where, "message": f"Zieldatei fehlt auf Disk: {target}"})
        return count
