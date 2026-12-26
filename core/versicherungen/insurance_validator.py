"""Schema and read-only path-link validator for data/versicherungen/documents.jsonl."""

from __future__ import annotations

import json
import logging
from pathlib import Path
from typing import Any

from core.constants import (
    INSURANCE_DOC_ID_PATTERN,
    ISO_DATE_PATTERN,
    SCHEMA_VERSION,
    VALID_CONTRACT_SUBTYPES,
    VALID_INSURANCE_CATEGORIES,
    VALID_SETTLEMENT_STATUSES,
)
from core.versicherungen.insurance_store import InsuranceStore

logger = logging.getLogger(__name__)


class InsuranceValidator:
    """Validates schema, unique IDs, settlement/contract values and source_path links."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize validator bound to `<home_dir>`."""
        self._store = InsuranceStore(home_dir)

    def validate(self) -> dict[str, Any]:
        """Validate data/versicherungen/documents.jsonl and return errors/warnings/counts."""
        errors: list[dict[str, str]] = []
        warnings: list[dict[str, str]] = []
        docs_path = self._store.documents_path

        if not docs_path.exists():
            return {
                "ok": True,
                "errors": errors,
                "warnings": warnings,
                "counts": {"insurance_documents": 0, "insurance_needs_review": 0},
            }

        seen_ids: set[str] = set()
        doc_count = 0
        review_count = 0

        with docs_path.open("r", encoding="utf-8") as fh:
            for line_no, raw_line in enumerate(fh, start=1):
                stripped = raw_line.strip()
                if not stripped:
                    continue
                where = f"versicherungen/documents.jsonl:{line_no}"
                try:
                    rec = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    errors.append({"where": where, "message": f"Ungültiges JSON: {exc}"})
                    continue
                if not isinstance(rec, dict):
                    errors.append({"where": where, "message": "Zeile ist kein JSON-Objekt"})
                    continue
                doc_count += 1
                if rec.get("needs_review"):
                    review_count += 1
                self._validate_record(rec, where, seen_ids, errors, warnings)

        return {
            "ok": len(errors) == 0,
            "errors": errors,
            "warnings": warnings,
            "counts": {"insurance_documents": doc_count, "insurance_needs_review": review_count},
        }

    @staticmethod
    def _validate_record(
        rec: dict[str, Any],
        where: str,
        seen_ids: set[str],
        errors: list[dict[str, str]],
        warnings: list[dict[str, str]],
    ) -> None:
        """Validate a single insurance document metadata dict."""
        if rec.get("schema_version") != SCHEMA_VERSION:
            errors.append({"where": where, "message": f"Ungültige schema_version: {rec.get('schema_version')}"})

        doc_id = rec.get("doc_id")
        if not isinstance(doc_id, str) or not INSURANCE_DOC_ID_PATTERN.match(doc_id):
            errors.append({"where": where, "message": f"Ungültige doc_id: {doc_id}"})
        elif doc_id in seen_ids:
            errors.append({"where": where, "message": f"Doppelte doc_id: {doc_id}"})
        else:
            seen_ids.add(doc_id)

        category = rec.get("category")
        if category is not None and category not in VALID_INSURANCE_CATEGORIES:
            errors.append({"where": where, "message": f"Ungültige category: {category}"})

        subtype = rec.get("doc_subtype")
        if subtype is not None and subtype not in VALID_CONTRACT_SUBTYPES:
            errors.append({"where": where, "message": f"Ungültiger doc_subtype: {subtype}"})

        doc_date = rec.get("doc_date")
        if doc_date is not None and (not isinstance(doc_date, str) or not ISO_DATE_PATTERN.match(doc_date)):
            errors.append({"where": where, "message": f"Ungültiges doc_date: {doc_date}"})

        settlement = rec.get("settlement")
        if settlement is not None:
            if not isinstance(settlement, dict):
                errors.append({"where": where, "message": "Feld 'settlement' muss ein Objekt sein"})
            else:
                st = settlement.get("status", "unknown")
                if st not in VALID_SETTLEMENT_STATUSES:
                    errors.append({"where": where, "message": f"Ungültiger settlement.status: {st}"})
                for key in (
                    "submitted_amount", "reimbursed_amount", "own_share",
                    "tariff_benefit_amount", "deductible_amount", "offset_amount", "payout_amount",
                ):
                    val = settlement.get(key)
                    if val is not None and not isinstance(val, (int, float)):
                        errors.append({"where": where, "message": f"Ungültiger Betrag in settlement.{key}: {val}"})
                positions = settlement.get("positions")
                if positions is not None and (not isinstance(positions, list) or any(not isinstance(p, dict) for p in positions)):
                    errors.append({"where": where, "message": "Feld 'settlement.positions' muss eine Liste von Objekten sein"})
                annotations = settlement.get("annotations")
                if annotations is not None and (not isinstance(annotations, list) or any(not isinstance(a, dict) for a in annotations)):
                    errors.append({"where": where, "message": "Feld 'settlement.annotations' muss eine Liste von Objekten sein"})
                rule_flags = settlement.get("rule_flags")
                if rule_flags is not None and (not isinstance(rule_flags, list) or any(not isinstance(f, str) for f in rule_flags)):
                    errors.append({"where": where, "message": "Feld 'settlement.rule_flags' muss eine Liste von Strings sein"})

        contract = rec.get("contract")
        if contract is not None:
            if not isinstance(contract, dict):
                errors.append({"where": where, "message": "Feld 'contract' muss ein Objekt sein"})
            else:
                eff = contract.get("effective_from")
                if eff is not None and (not isinstance(eff, str) or not ISO_DATE_PATTERN.match(eff)):
                    errors.append({"where": where, "message": f"Ungültiges contract.effective_from: {eff}"})
                for key in ("monthly_contribution", "employer_subsidy"):
                    val = contract.get(key)
                    if val is not None and not isinstance(val, (int, float)):
                        errors.append({"where": where, "message": f"Ungültiger Betrag in contract.{key}: {val}"})

        source_path = rec.get("source_path")
        if not isinstance(source_path, str) or not source_path.strip():
            errors.append({"where": where, "message": "Feld 'source_path' fehlt"})
        elif not Path(source_path).is_file():
            warnings.append({"where": where, "message": f"Originaldatei nicht gefunden: {source_path}"})
