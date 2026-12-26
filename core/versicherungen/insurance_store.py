"""Atomic JSONL & multi-provider config store for insurance metadata in data/versicherungen/."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path
from typing import Any

from core import constants as C

logger = logging.getLogger(__name__)


class InsuranceStore:
    """Reads and atomically writes data/versicherungen/config.json and documents.jsonl."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the store under `<home_dir>/data/versicherungen/`."""
        self._dir = home_dir / C.VERSICHERUNGEN_SUBDIR
        self._config_path = self._dir / C.DOCS_CONFIG_FILENAME
        self._docs_path = self._dir / C.DOCUMENTS_FILENAME

    @property
    def config_path(self) -> Path:
        """Return path to data/versicherungen/config.json."""
        return self._config_path

    @property
    def documents_path(self) -> Path:
        """Return path to data/versicherungen/documents.jsonl."""
        return self._docs_path

    def load_config(self, provider: str | None = None) -> dict[str, Any]:
        """Load multi-provider configuration and return active provider details."""
        providers: dict[str, dict[str, Any]] = {
            C.DEFAULT_INSURANCE_PROVIDER: {
                "name": C.DEFAULT_UNIVERSA_NAME,
                "insurance_type": C.DEFAULT_UNIVERSA_TYPE,
                "source_root": C.resolve_default_universa_root(),
                "last_scan_at": None,
                "contract_info": self._default_contract_info(),
            }
        }
        if self._config_path.exists():
            try:
                raw = json.loads(self._config_path.read_text(encoding="utf-8"))
                raw_p = raw.get("providers") if isinstance(raw, dict) else None
                if isinstance(raw_p, dict):
                    for key, cfg in raw_p.items():
                        if isinstance(key, str) and isinstance(cfg, dict) and str(cfg.get("source_root", "")).strip():
                            pid_key = key.strip().lower()
                            raw_ci = cfg.get("contract_info")
                            ci = (
                                self._normalize_contract_info(raw_ci, self._default_contract_info())
                                if isinstance(raw_ci, dict)
                                else self._default_contract_info()
                            )
                            providers[pid_key] = {
                                "name": str(cfg.get("name") or key).strip(),
                                "insurance_type": str(cfg.get("insurance_type") or "sonstige").strip(),
                                "source_root": str(cfg["source_root"]).strip(),
                                "last_scan_at": self._clean_str(cfg.get("last_scan_at")),
                                "contract_info": ci,
                            }
            except (OSError, json.JSONDecodeError, ValueError) as exc:
                logger.warning("Konnte %s nicht lesen: %s", self._config_path, exc)

        pid = (provider or C.DEFAULT_INSURANCE_PROVIDER).strip().lower()
        if pid not in providers:
            raise ValueError(f"Unbekannter Versicherungs-Provider: {pid}")
        enriched = {k: {**v, "exists": Path(v["source_root"]).is_dir()} for k, v in providers.items()}
        return {"provider": pid, **enriched[pid], "providers": enriched}

    def _serialize_providers_config(self, providers: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
        """Strip transient fields (like 'exists') before persisting providers to config.json."""
        serialized: dict[str, dict[str, Any]] = {}
        for k, v in providers.items():
            entry: dict[str, Any] = {
                "name": v["name"],
                "insurance_type": v["insurance_type"],
                "source_root": v["source_root"],
            }
            if v.get("last_scan_at"):
                entry["last_scan_at"] = v["last_scan_at"]
            if isinstance(v.get("contract_info"), dict):
                entry["contract_info"] = v["contract_info"]
            serialized[k] = entry
        return serialized

    def save_config(
        self, source_root: str, *, provider: str | None = None, name: str | None = None, insurance_type: str | None = None
    ) -> dict[str, Any]:
        """Persist provider source_root atomically to data/versicherungen/config.json."""
        pid = (provider or C.DEFAULT_INSURANCE_PROVIDER).strip().lower()
        if not C.PROVIDER_ID_PATTERN.match(pid):
            raise ValueError(f"Ungültige Provider-ID: {pid}")
        cleaned = source_root.strip()
        if not cleaned:
            raise ValueError("Feld 'source_root' darf nicht leer sein")

        current = self.load_config(C.DEFAULT_INSURANCE_PROVIDER)["providers"]
        existing = current.get(pid, {})
        providers_payload = self._serialize_providers_config(current)
        providers_payload[pid] = {
            "name": (name or existing.get("name") or pid).strip(),
            "insurance_type": (insurance_type or existing.get("insurance_type") or C.DEFAULT_UNIVERSA_TYPE).strip(),
            "source_root": cleaned,
            **(
                {"last_scan_at": existing["last_scan_at"]}
                if existing.get("last_scan_at")
                else {}
            ),
            **(
                {"contract_info": existing["contract_info"]}
                if isinstance(existing.get("contract_info"), dict)
                else {}
            ),
        }
        self._write_atomic(
            self._config_path,
            json.dumps({"schema_version": C.SCHEMA_VERSION, "providers": providers_payload}, indent=2, ensure_ascii=False) + "\n",
        )
        return {"ok": True, "provider": pid, **providers_payload[pid], "exists": Path(cleaned).is_dir()}

    def record_scan(self, provider: str | None = None, *, scanned_at: str | None = None) -> str:
        """Record the timestamp of the latest successful scan for a provider."""
        pid = (provider or C.DEFAULT_INSURANCE_PROVIDER).strip().lower()
        cfg = self.load_config(pid)
        providers = cfg["providers"]
        stamp = scanned_at or datetime.now(UTC).isoformat()
        providers[pid]["last_scan_at"] = stamp
        providers_payload = self._serialize_providers_config(providers)
        self._write_atomic(
            self._config_path,
            json.dumps({"schema_version": C.SCHEMA_VERSION, "providers": providers_payload}, indent=2, ensure_ascii=False) + "\n",
        )
        return stamp

    def get_contract_info(self, provider: str | None = None) -> dict[str, Any]:
        """Return persistent provider-level contract master data."""
        cfg = self.load_config(provider)
        return dict(cfg.get("contract_info") or self._default_contract_info())

    def save_contract_info(self, provider: str | None, changes: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist provider-level contract master data in config.json."""
        pid = (provider or C.DEFAULT_INSURANCE_PROVIDER).strip().lower()
        cfg = self.load_config(pid)
        providers = cfg["providers"]
        existing_ci = providers[pid].get("contract_info") or self._default_contract_info()
        updated = self._normalize_contract_info(changes, existing_ci)
        updated["updated_at"] = datetime.now(UTC).isoformat()
        providers[pid]["contract_info"] = updated
        providers_payload = self._serialize_providers_config(providers)
        self._write_atomic(
            self._config_path,
            json.dumps({"schema_version": C.SCHEMA_VERSION, "providers": providers_payload}, indent=2, ensure_ascii=False) + "\n",
        )
        return {"ok": True, "provider": pid, "contract_info": updated}

    @staticmethod
    def _default_contract_info() -> dict[str, Any]:
        """Return an empty default contract_info structure."""
        return {
            "policy_number": None,
            "policyholder": None,
            "tariff": None,
            "contract_start": None,
            "monthly_contribution": None,
            "employer_subsidy": None,
            "deductible": None,
            "payment_interval": "monthly",
            "contact": None,
            "notes": None,
            "currency": "EUR",
            "updated_at": None,
        }

    def _normalize_contract_info(self, raw: dict[str, Any], existing: dict[str, Any]) -> dict[str, Any]:
        """Validate and normalize provider-level contract master data fields."""
        base = {**self._default_contract_info(), **(existing or {})}
        interval = str(raw.get("payment_interval", base.get("payment_interval")) or "monthly").strip().lower()
        if interval not in C.VALID_PAYMENT_INTERVALS:
            raise ValueError(f"Ungültige Zahlungsweise: {interval}")
        return {
            "policy_number": self._clean_str(raw["policy_number"] if "policy_number" in raw else base.get("policy_number")),
            "policyholder": self._clean_str(raw["policyholder"] if "policyholder" in raw else base.get("policyholder")),
            "tariff": self._clean_str(raw["tariff"] if "tariff" in raw else base.get("tariff")),
            "contract_start": self._clean_date(
                raw["contract_start"] if "contract_start" in raw else base.get("contract_start"),
                "contract_start",
            ),
            "monthly_contribution": self._clean_amount(
                raw["monthly_contribution"] if "monthly_contribution" in raw else base.get("monthly_contribution"),
                "monthly_contribution",
            ),
            "employer_subsidy": self._clean_amount(
                raw["employer_subsidy"] if "employer_subsidy" in raw else base.get("employer_subsidy"),
                "employer_subsidy",
            ),
            "deductible": self._clean_amount(
                raw["deductible"] if "deductible" in raw else base.get("deductible"),
                "deductible",
            ),
            "payment_interval": interval,
            "contact": self._clean_str(raw["contact"] if "contact" in raw else base.get("contact")),
            "notes": self._clean_str(raw["notes"] if "notes" in raw else base.get("notes")),
            "currency": self._clean_currency(raw.get("currency") or base.get("currency") or "EUR"),
            "updated_at": self._clean_str(raw.get("updated_at", base.get("updated_at"))),
        }

    def load(self) -> list[dict[str, Any]]:
        """Load all insurance document metadata records from documents.jsonl."""
        if not self._docs_path.exists():
            return []
        docs: list[dict[str, Any]] = []
        with self._docs_path.open("r", encoding="utf-8") as fh:
            for line_no, line in enumerate(fh, start=1):
                stripped = line.strip()
                if not stripped:
                    continue
                try:
                    item = json.loads(stripped)
                except json.JSONDecodeError as exc:
                    raise ValueError(f"Ungültiges JSON in versicherungen/documents.jsonl Zeile {line_no}: {exc}") from exc
                if not isinstance(item, dict):
                    raise ValueError(f"Zeile {line_no} in versicherungen/documents.jsonl ist kein Objekt")
                docs.append(item)
        return docs

    def save_all(self, documents: list[dict[str, Any]]) -> None:
        """Sort deterministically by (doc_date, doc_id) and write documents.jsonl atomically."""
        ordered = sorted(documents, key=lambda d: (str(d.get("doc_date") or ""), str(d.get("doc_id") or "")))
        lines = [json.dumps(item, ensure_ascii=False, separators=(",", ":")) for item in ordered]
        self._write_atomic(self._docs_path, ("\n".join(lines) + "\n") if lines else "")
        logger.info("Gespeichert: %d Versicherungs-Dokumente in %s", len(ordered), self._docs_path)

    def get(self, doc_id: str) -> dict[str, Any] | None:
        """Return a single document record by doc_id, or None if not found."""
        return next((d for d in self.load() if d.get("doc_id") == doc_id), None)

    def update(self, doc_id: str, changes: dict[str, Any]) -> dict[str, Any]:
        """Validate and persist editable metadata fields for an existing document."""
        docs = self.load()
        target = next((d for d in docs if d.get("doc_id") == doc_id), None)
        if target is None:
            raise FileNotFoundError(f"Versicherungsdokument nicht gefunden: {doc_id}")
        self._apply_changes(target, changes)
        target["updated_at"] = datetime.now(UTC).isoformat()
        self.save_all(docs)
        return target

    def _apply_changes(self, target: dict[str, Any], changes: dict[str, Any]) -> None:
        """Validate and apply editable fields onto a document dict in-place."""
        if "category" in changes:
            val = changes["category"]
            if val is not None and val != "" and val not in C.VALID_INSURANCE_CATEGORIES:
                raise ValueError(f"Ungültige category: {val}")
            target["category"] = val or None
        if "doc_subtype" in changes:
            sub = self._clean_str(changes["doc_subtype"])
            if sub is not None and sub not in C.VALID_CONTRACT_SUBTYPES:
                raise ValueError(f"Ungültiger doc_subtype: {sub}")
            target["doc_subtype"] = sub
        if "doc_date" in changes:
            target["doc_date"] = self._clean_date(changes["doc_date"], "doc_date")
        if "date_precision" in changes:
            prec = changes["date_precision"] or "unknown"
            if prec not in C.VALID_DATE_PRECISIONS:
                raise ValueError(f"Ungültige date_precision: {prec}")
            target["date_precision"] = prec
        for field in ("title", "notes"):
            if field in changes:
                target[field] = self._clean_str(changes[field])
        if "needs_review" in changes:
            target["needs_review"] = bool(changes["needs_review"])
        if "settlement" in changes:
            target["settlement"] = self._normalize_settlement(changes["settlement"], target.get("settlement"))
        if "contract" in changes:
            target["contract"] = self._normalize_contract(changes["contract"], target.get("contract"))

    def _normalize_settlement(self, raw: Any, existing: Any) -> dict[str, Any] | None:
        """Normalize Abrechnung (settlement) fields while preserving parsed positions and notes."""
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise ValueError("'settlement' muss ein Objekt sein")
        base = dict(existing) if isinstance(existing, dict) else {}
        sub = self._clean_amount(raw.get("submitted_amount", base.get("submitted_amount")), "submitted_amount")
        reimb = self._clean_amount(raw.get("reimbursed_amount", base.get("reimbursed_amount")), "reimbursed_amount")
        own = self._clean_amount(raw.get("own_share", base.get("own_share")), "own_share")
        if own is None and sub is not None and reimb is not None:
            own = float((Decimal(str(sub)) - Decimal(str(reimb))).quantize(Decimal("0.01")))
        status = str(raw.get("status") or base.get("status") or "unknown").strip().lower()
        if status not in C.VALID_SETTLEMENT_STATUSES:
            raise ValueError(f"Ungültiger Abrechnungs-Status: {status}")
        result: dict[str, Any] = {
            "settlement_number": self._clean_str(raw.get("settlement_number", base.get("settlement_number"))),
            "submitted_amount": sub, "reimbursed_amount": reimb, "own_share": own,
            "currency": self._clean_currency(raw.get("currency") or base.get("currency") or "EUR"),
            "status": status,
            "aerzte_doc_id": self._clean_str(raw.get("aerzte_doc_id", base.get("aerzte_doc_id"))),
            "transaction_id": self._clean_str(raw.get("transaction_id", base.get("transaction_id"))),
        }
        for key in ("policy_number", "format_version", "reconciled", "payout_recipients", "rule_flags", "annotations", "positions"):
            if key in raw or key in base:
                result[key] = raw.get(key, base.get(key))
        for amt_key in ("tariff_benefit_amount", "deductible_amount", "offset_amount", "payout_amount"):
            if amt_key in raw or amt_key in base:
                result[amt_key] = self._clean_amount(raw.get(amt_key, base.get(amt_key)), amt_key)
        return result

    def _normalize_contract(self, raw: Any, existing: Any) -> dict[str, Any] | None:
        """Normalize Vertragsdokument (Beitrag) fields with Decimal-validated amounts."""
        if raw is None:
            return None
        if not isinstance(raw, dict):
            raise ValueError("'contract' muss ein Objekt sein")
        base = dict(existing) if isinstance(existing, dict) else {}
        return {
            "policy_number": self._clean_str(raw.get("policy_number", base.get("policy_number"))),
            "tariff": self._clean_str(raw.get("tariff", base.get("tariff"))),
            "effective_from": self._clean_date(raw.get("effective_from", base.get("effective_from")), "effective_from"),
            "monthly_contribution": self._clean_amount(raw.get("monthly_contribution", base.get("monthly_contribution")), "monthly_contribution"),
            "employer_subsidy": self._clean_amount(raw.get("employer_subsidy", base.get("employer_subsidy")), "employer_subsidy"),
            "currency": self._clean_currency(raw.get("currency") or base.get("currency") or "EUR"),
        }

    @staticmethod
    def _clean_str(value: Any) -> str | None:
        """Strip string values and convert blanks to None."""
        return str(value).strip() or None if value is not None else None

    @staticmethod
    def _clean_date(value: Any, field: str) -> str | None:
        """Validate ISO YYYY-MM-DD date string or None."""
        if value is None or str(value).strip() == "":
            return None
        text = str(value).strip()
        if not C.ISO_DATE_PATTERN.match(text):
            raise ValueError(f"Ungültiges Datum in '{field}' (erwartet YYYY-MM-DD): {text}")
        return text

    @staticmethod
    def _clean_amount(value: Any, field: str) -> float | None:
        """Parse and round a monetary amount using Decimal."""
        if value is None or value == "":
            return None
        try:
            return float(Decimal(str(value).replace(",", ".")).quantize(Decimal("0.01")))
        except (InvalidOperation, ValueError) as exc:
            raise ValueError(f"Ungültiger Betrag in '{field}': {value}") from exc

    @staticmethod
    def _clean_currency(value: Any) -> str:
        """Validate 3-letter uppercase ISO-4217 currency code."""
        cur = str(value).strip().upper()
        if not C.CURRENCY_PATTERN.match(cur):
            raise ValueError(f"Ungültige Währung: {cur}")
        return cur

    def _write_atomic(self, target: Path, content: str) -> None:
        """Write UTF-8 text atomically using a temporary file and os.replace."""
        self._dir.mkdir(parents=True, exist_ok=True)
        fd, tmp_name = tempfile.mkstemp(dir=str(self._dir), prefix=f".{target.name}.", suffix=".tmp")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
            os.replace(tmp_name, target)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
