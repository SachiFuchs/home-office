"""Scan inbox listing and combined rule + similarity + catalog document analysis."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from core.index_client.document_metadata_extractor import DocumentMetadataExtractor
from core.index_client.index_config_store import IndexConfigStore
from core.index_client.index_doc_store import IndexDocStore
from core.index_client.index_rule_store import IndexRuleStore
from core.index_client.pdf_text_extractor import PdfTextExtractor
from core.index_client.rule_matcher import RuleMatcher
from core.index_client.similarity_matcher import SimilarityMatcher

logger = logging.getLogger(__name__)


class IndexAnalyzer:
    """Lists pending scan PDFs and produces local rule + similarity proposals."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize analyzer bound to `home_dir`."""
        self._cfg_store = IndexConfigStore(home_dir)
        self._doc_store = IndexDocStore(home_dir)
        self._rule_store = IndexRuleStore(home_dir)
        self._extractor = PdfTextExtractor()
        self._meta_extractor = DocumentMetadataExtractor()
        self._rule_matcher = RuleMatcher()
        self._sim_matcher = SimilarityMatcher()

    def list_inbox(self) -> dict[str, Any]:
        """List all pending PDF files in `scan_root` (top-level only)."""
        cfg = self._cfg_store.load_config()
        scan_root = Path(cfg["scan_root"])
        if not scan_root.exists() or not scan_root.is_dir():
            return {"scan_root": str(scan_root), "exists": False, "count": 0, "files": []}

        files: list[dict[str, Any]] = []
        for entry in sorted(scan_root.iterdir(), key=lambda p: p.name.lower()):
            if not entry.is_file() or entry.suffix.lower() != ".pdf":
                continue
            stat = entry.stat()
            files.append({
                "filename": entry.name,
                "size": stat.st_size,
                "modified_at": datetime.fromtimestamp(stat.st_mtime, tz=UTC).isoformat(),
            })
        return {"scan_root": str(scan_root), "exists": True, "count": len(files), "files": files}

    def resolve_inbox_file(self, filename: str) -> Path:
        """Safely resolve a PDF filename inside `scan_root` (blocking path traversal)."""
        cleaned = filename.strip()
        if not cleaned or "/" in cleaned or "\\" in cleaned or cleaned in (".", ".."):
            raise ValueError(f"Ungültiger Dateiname: '{filename}'")
        cfg = self._cfg_store.load_config()
        scan_root = Path(cfg["scan_root"]).resolve()
        candidate = (scan_root / cleaned).resolve()
        if candidate.parent != scan_root or not candidate.is_file():
            raise FileNotFoundError(f"Scan-Datei nicht gefunden: {cleaned}")
        return candidate

    def analyze(self, filename: str) -> dict[str, Any]:
        """Extract PDF text/dates and compute rule + similarity + catalog suggestions."""
        pdf_path = self.resolve_inbox_file(filename)
        cfg = self._cfg_store.load_config()
        extracted = self._extractor.extract(pdf_path, ignored_dates=cfg.get("ignored_dates"))
        rules = self._rule_store.load()
        rule_res = self._rule_matcher.match(
            extracted["text"], rules, doc_date=extracted["default_date"]
        )
        history = self._doc_store.load_all()
        sim_best = self._sim_matcher.suggest(extracted["learning_tokens"], history)
        catalog = self._cfg_store.load_catalog()

        proposal = self._build_proposal(rule_res.get("best"), sim_best, extracted["default_date"])
        extracted_metadata = self._meta_extractor.extract(
            pdf_path,
            extracted["text"],
            target_relpath=str(proposal.get("target_relpath") or ""),
        )
        return {
            "ok": True,
            "filename": pdf_path.name,
            "sha256": extracted["sha256"],
            "file_size": extracted["file_size"],
            "page_count": extracted["page_count"],
            "has_text_layer": extracted["has_text_layer"],
            "text": extracted["text"],
            "text_excerpt": extracted["text_excerpt"],
            "learning_tokens": extracted["learning_tokens"],
            "dates": extracted["dates"],
            "default_date": extracted["default_date"],
            "keyword_suggestions": extracted["keyword_suggestions"],
            "rule_match": rule_res.get("best"),
            "all_rule_matches": rule_res.get("all_matches", []),
            "similarity_match": sim_best,
            "proposal": proposal,
            "extracted_metadata": extracted_metadata,
            "catalog": catalog,
        }

    @staticmethod
    def _build_proposal(
        rule_best: dict[str, Any] | None,
        sim_best: dict[str, Any] | None,
        default_date: str | None,
    ) -> dict[str, Any]:
        """Select primary local proposal (rule > similarity > empty default)."""
        if rule_best:
            return {
                "source": "rule",
                "matched_rule_id": rule_best["rule_id"],
                "label": f"Regel · {rule_best['rule_name']}",
                "confidence": rule_best["confidence"],
                "target_relpath": rule_best["target_relpath"],
                "target_levels": rule_best["target_levels"],
                "doc_date": default_date,
                "doc_name": rule_best["doc_name"],
                "doc_sub_name": rule_best["doc_sub_name"],
                "tags": rule_best["tags"],
            }
        if sim_best:
            return {
                "source": "similarity",
                "matched_rule_id": None,
                "label": f"Ähnlich · {int(sim_best['confidence'] * 100)} % ({sim_best['reference_filename']})",
                "confidence": sim_best["confidence"],
                "target_relpath": sim_best["target_relpath"],
                "target_levels": sim_best["target_levels"],
                "doc_date": default_date,
                "doc_name": sim_best["doc_name"],
                "doc_sub_name": sim_best["doc_sub_name"],
                "tags": sim_best["tags"],
            }
        return {
            "source": "none",
            "matched_rule_id": None,
            "label": "Kein lokaler Treffer",
            "confidence": 0.0,
            "target_relpath": "",
            "target_levels": [],
            "doc_date": default_date,
            "doc_name": "",
            "doc_sub_name": "",
            "tags": [],
        }
