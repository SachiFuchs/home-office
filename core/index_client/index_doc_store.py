"""Individual per-document JSON metadata store under data/index_client/documents/."""

from __future__ import annotations

import json
import logging
import os
import re
import tempfile
from pathlib import Path
from typing import Any

from core.constants import INDEX_CLIENT_SUBDIR, INDEX_DOCS_SUBDIR, SCHEMA_VERSION

logger = logging.getLogger(__name__)
_SLUG_RE = re.compile(r"[^a-z0-9]+")


class IndexDocStore:
    """Stores one readable JSON metadata file per indexed or deleted document."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the per-document store under `<home_dir>/data/index_client/documents/`."""
        self._docs_dir = home_dir / INDEX_CLIENT_SUBDIR / INDEX_DOCS_SUBDIR

    @property
    def docs_dir(self) -> Path:
        """Return directory holding individual document JSON files."""
        return self._docs_dir

    def build_meta_filename(self, record: dict[str, Any]) -> str:
        """Build a deterministic human-readable JSON filename for a metadata record."""
        date_part = str(record.get("doc_date") or "undated")[:10]
        raw_slug = f"{record.get('doc_name') or ''}-{record.get('doc_sub_name') or ''}".strip("-")
        if not raw_slug:
            raw_slug = Path(str(record.get("original_filename") or "dokument")).stem
        slug = _SLUG_RE.sub("-", raw_slug.lower()).strip("-")[:40] or "dokument"
        index_id = str(record.get("index_id") or "idx_00000000")
        short_id = index_id[:12]
        return f"{date_part}_{slug}_{short_id}.json"

    def save_record(self, record: dict[str, Any]) -> dict[str, Any]:
        """Write a single document metadata record atomically as its own JSON file."""
        payload = dict(record)
        payload["schema_version"] = SCHEMA_VERSION
        meta_file = str(payload.get("meta_file") or "").strip()
        if not meta_file:
            meta_file = self.build_meta_filename(payload)
            payload["meta_file"] = meta_file
        target_path = self._docs_dir / meta_file
        self._write_atomic(target_path, json.dumps(payload, indent=2, ensure_ascii=False) + "\n")
        logger.info("Index-Metadaten gespeichert: %s", target_path)
        return payload

    def load_all(self) -> list[dict[str, Any]]:
        """Load all individual document JSON files sorted newest-first by indexed_at."""
        if not self._docs_dir.exists():
            return []
        records: list[dict[str, Any]] = []
        for path in sorted(self._docs_dir.glob("*.json")):
            try:
                raw = json.loads(path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    raw.setdefault("meta_file", path.name)
                    records.append(raw)
            except (OSError, json.JSONDecodeError) as exc:
                logger.warning("Konnte Index-JSON %s nicht lesen: %s", path.name, exc)
        records.sort(key=lambda r: (str(r.get("indexed_at") or ""), str(r.get("index_id") or "")), reverse=True)
        return records

    def get(self, index_id: str) -> dict[str, Any] | None:
        """Find and return a single metadata record by index_id."""
        cleaned = index_id.strip()
        for record in self.load_all():
            if record.get("index_id") == cleaned:
                return record
        return None

    def query(
        self,
        *,
        status: str | None = None,
        folder: str | None = None,
        query: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Filter and paginate indexed document metadata records."""
        all_docs = self.load_all()
        filtered = all_docs
        if status:
            filtered = [d for d in filtered if str(d.get("status") or "") == status]
        if folder:
            needle_folder = folder.strip().lower()
            filtered = [
                d for d in filtered if needle_folder in str(d.get("target_relpath") or "").lower()
            ]
        if query:
            needle = query.strip().lower()
            filtered = [d for d in filtered if self._matches_query(d, needle)]

        total = len(filtered)
        page = filtered[offset:] if limit <= 0 else filtered[offset : offset + limit]
        return {
            "total": total,
            "count": len(page),
            "indexed_count": sum(1 for d in all_docs if d.get("status") == "indexed"),
            "deleted_count": sum(1 for d in all_docs if d.get("status") == "deleted"),
            "documents": page,
        }

    @staticmethod
    def _matches_query(doc: dict[str, Any], needle: str) -> bool:
        """Case-insensitive substring match across main metadata fields."""
        haystack = " ".join(
            [
                str(doc.get("original_filename") or ""),
                str(doc.get("target_relpath") or ""),
                str(doc.get("target_filename") or ""),
                str(doc.get("doc_name") or ""),
                str(doc.get("doc_sub_name") or ""),
                str(doc.get("notes") or ""),
                " ".join(str(t) for t in (doc.get("tags") or [])),
            ]
        ).lower()
        return needle in haystack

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
