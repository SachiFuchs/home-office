"""Atomic JSON rule store under data/index_client/rules.json with XLSM seed bootstrap."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.constants import INDEX_CLIENT_SUBDIR, INDEX_RULES_FILENAME, SCHEMA_VERSION
from core.index_client.xlsm_rule_seed import XlsmRuleSeed

logger = logging.getLogger(__name__)
_RULE_ID_RE = re.compile(r"^[a-z0-9][a-z0-9_-]{1,63}$")


class IndexRuleStore:
    """Manages extensible and learnable classification rules in data/index_client/rules.json."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the rule store under `<home_dir>/data/index_client/rules.json`."""
        self._rules_path = home_dir / INDEX_CLIENT_SUBDIR / INDEX_RULES_FILENAME

    @property
    def rules_path(self) -> Path:
        """Return path to `rules.json`."""
        return self._rules_path

    def load(self) -> list[dict[str, Any]]:
        """Load all rules (seeding from XlsmRuleSeed if rules.json does not exist yet)."""
        if not self._rules_path.exists():
            seeded = XlsmRuleSeed.build_rules()
            self.save_all(seeded)
            return seeded
        raw = json.loads(self._rules_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict) or not isinstance(raw.get("rules"), list):
            raise TypeError("Ungültiges Format in rules.json: Feld 'rules' fehlt")
        return list(raw["rules"])

    def save_all(self, rules: list[dict[str, Any]]) -> None:
        """Sort deterministically by (-priority, id) and write rules.json atomically."""
        ordered = sorted(
            rules,
            key=lambda r: (-int(r.get("priority", 100)), str(r.get("id") or "")),
        )
        payload = {"schema_version": SCHEMA_VERSION, "rules": ordered}
        self._write_atomic(self._rules_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")

    def upsert(self, rule_data: dict[str, Any]) -> tuple[dict[str, Any], bool]:
        """Validate and create or update a rule; returns `(rule, created)`."""
        normalized = self._normalize_rule(rule_data)
        rules = self.load()
        now = datetime.now(UTC).isoformat()

        for idx, existing in enumerate(rules):
            if existing.get("id") == normalized["id"]:
                normalized["hit_count"] = int(existing.get("hit_count", 0))
                normalized["created_at"] = existing.get("created_at") or now
                normalized["updated_at"] = now
                rules[idx] = normalized
                self.save_all(rules)
                return normalized, False

        normalized["hit_count"] = int(normalized.get("hit_count", 0))
        normalized["created_at"] = now
        normalized["updated_at"] = now
        rules.append(normalized)
        self.save_all(rules)
        return normalized, True

    def delete(self, rule_id: str) -> bool:
        """Delete a rule by ID; returns True if deleted."""
        cleaned = rule_id.strip()
        rules = self.load()
        remaining = [r for r in rules if r.get("id") != cleaned]
        if len(remaining) == len(rules):
            return False
        self.save_all(remaining)
        return True

    def increment_hit(self, rule_id: str) -> None:
        """Increment hit_count for a matched rule after successful indexing."""
        if not rule_id:
            return
        rules = self.load()
        for rule in rules:
            if rule.get("id") == rule_id:
                rule["hit_count"] = int(rule.get("hit_count", 0)) + 1
                rule["updated_at"] = datetime.now(UTC).isoformat()
                self.save_all(rules)
                return

    def _normalize_rule(self, raw: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize a rule payload including regex compilation checks."""
        if not isinstance(raw, dict):
            raise TypeError("Regel muss ein JSON-Objekt sein")
        name = str(raw.get("name") or "").strip()
        if not name:
            raise ValueError("Regelname ('name') darf nicht leer sein")
        target = str(raw.get("target_relpath") or "").strip().replace("\\", "/").strip("/")
        if not target:
            raise ValueError("Zielordner ('target_relpath') darf nicht leer sein")
        if ".." in Path(target).parts:
            raise ValueError("Ungültiger Zielordner ('..' nicht erlaubt)")

        raw_id = str(raw.get("id") or "").strip().lower()
        if not raw_id:
            slug = re.sub(r"[^a-z0-9]+", "_", name.lower()).strip("_")[:32] or "rule"
            raw_id = f"learned_{slug}_{uuid.uuid4().hex[:6]}"
        if not _RULE_ID_RE.match(raw_id):
            raise ValueError(f"Ungültige Regel-ID: {raw_id}")

        conditions = self._normalize_conditions(raw.get("conditions"))
        excludes = self._normalize_excludes(raw.get("exclude_patterns") or [])
        tags = [str(t).strip() for t in (raw.get("tags") or []) if str(t).strip()]
        origin = str(raw.get("origin") or "learned").strip() or "learned"

        return {
            "id": raw_id,
            "name": name,
            "origin": origin,
            "enabled": bool(raw.get("enabled", True)),
            "priority": int(raw.get("priority", 100)),
            "stop_rules": bool(raw.get("stop_rules", False)),
            "conditions": conditions,
            "exclude_patterns": excludes,
            "target_relpath": target,
            "doc_name": str(raw.get("doc_name") or "").strip(),
            "doc_sub_name": str(raw.get("doc_sub_name") or "").strip(),
            "tags": tags,
        }

    @staticmethod
    def _normalize_conditions(raw_conds: Any) -> list[dict[str, Any]]:
        """Validate non-empty list of regex/keyword conditions."""
        if not isinstance(raw_conds, list) or not raw_conds:
            raise ValueError("Mindestens eine Bedingung ('conditions') erforderlich")
        result: list[dict[str, Any]] = []
        for item in raw_conds:
            if isinstance(item, str):
                pat, is_rx = item.strip(), True
            elif isinstance(item, dict):
                pat = str(item.get("pattern") or "").strip()
                is_rx = bool(item.get("is_regex", True))
            else:
                raise TypeError("Bedingung muss String oder Objekt sein")
            if not pat:
                continue
            if is_rx:
                try:
                    re.compile(pat, re.IGNORECASE | re.MULTILINE)
                except re.error as exc:
                    raise ValueError(f"Ungültige Regex '{pat}': {exc}") from exc
            result.append({"pattern": pat, "is_regex": is_rx})
        if not result:
            raise ValueError("Mindestens eine nicht-leere Bedingung erforderlich")
        return result

    @staticmethod
    def _normalize_excludes(raw_excl: Any) -> list[str]:
        """Validate optional list of exclude regex patterns."""
        if not isinstance(raw_excl, list):
            raise TypeError("'exclude_patterns' muss eine Liste sein")
        out: list[str] = []
        for pat in raw_excl:
            cleaned = str(pat).strip()
            if not cleaned:
                continue
            try:
                re.compile(cleaned, re.IGNORECASE | re.MULTILINE)
            except re.error as exc:
                raise ValueError(f"Ungültige Ausschluss-Regex '{cleaned}': {exc}") from exc
            out.append(cleaned)
        return out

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
