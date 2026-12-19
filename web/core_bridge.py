"""Bridge between FastAPI web backend and the unified Home-Office core package."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.command_handler import CommandHandler

PROJECT_ROOT = Path(__file__).resolve().parent.parent


class CoreBridgeError(Exception):
    """Raised when core returns a structured error payload."""


def resolve_project_home(home_dir: Path | None = None) -> Path:
    """Resolve the active HOME_OFFICE_HOME directory."""
    if home_dir is not None:
        return home_dir.resolve()
    env_home = os.environ.get("HOME_OFFICE_HOME", "").strip()
    if env_home:
        return Path(env_home).resolve()
    return PROJECT_ROOT


def _summarize_transactions(items: list[dict[str, Any]]) -> dict[str, Any]:
    """Compute Decimal-accurate sums over an arbitrary filtered transaction list."""
    if not items:
        return {
            "count": 0,
            "income_total": 0.0,
            "expense_total": 0.0,
            "net_total": 0.0,
            "currency": "EUR",
            "by_currency": {},
        }

    buckets: dict[str, dict[str, Any]] = {}
    for item in items:
        currency = str(item.get("currency") or "EUR").upper()
        amount = Decimal(str(item.get("amount", 0))).quantize(Decimal("0.01"))
        bucket = buckets.setdefault(
            currency,
            {
                "count": 0,
                "income_total": Decimal("0.00"),
                "expense_total": Decimal("0.00"),
                "net_total": Decimal("0.00"),
            },
        )
        bucket["count"] += 1
        if amount > 0:
            bucket["income_total"] += amount
        elif amount < 0:
            bucket["expense_total"] += amount
        bucket["net_total"] += amount

    by_currency = {
        cur: {
            "count": data["count"],
            "income_total": float(data["income_total"].quantize(Decimal("0.01"))),
            "expense_total": float(data["expense_total"].quantize(Decimal("0.01"))),
            "net_total": float(data["net_total"].quantize(Decimal("0.01"))),
        }
        for cur, data in sorted(buckets.items())
    }
    primary_cur = "EUR" if "EUR" in by_currency else next(iter(by_currency))
    primary = by_currency[primary_cur]
    return {
        "count": len(items),
        "income_total": primary["income_total"],
        "expense_total": primary["expense_total"],
        "net_total": primary["net_total"],
        "currency": primary_cur,
        "by_currency": by_currency,
    }


class CoreBridge:
    """Thread-safe typed facade around core.CommandHandler (Banking + Aerzte)."""

    def __init__(self, home_dir: Path | None = None) -> None:
        self.home_dir = resolve_project_home(home_dir)
        self._handler = CommandHandler(home_dir=self.home_dir)

    def _call(self, payload: dict[str, Any]) -> dict[str, Any]:
        raw_response = self._handler.handle(json.dumps(payload, ensure_ascii=False))
        parsed = json.loads(raw_response)
        if not isinstance(parsed, dict):
            raise CoreBridgeError("Unerwartete Antwort vom Home-Office Core")
        if "error" in parsed:
            raise CoreBridgeError(str(parsed["error"]))
        return parsed

    def validate(self) -> dict[str, Any]:
        """Run VALIDATE across Banking and Aerzte stores."""
        return self._call({"command": "VALIDATE"})

    # --- Banking ---

    def list_accounts(self) -> dict[str, Any]:
        """Return accounts enriched with transaction counts, last update, and balance."""
        acc_resp = self._call({"command": "ACCOUNTS"})
        stats_resp = self._call({"command": "STATS"})
        txns_resp = self._call({"command": "TRANSACTIONS", "limit": 0, "offset": 0})
        stats_by_id = {str(r.get("account_id", "")): r for r in stats_resp.get("accounts", [])}

        last_import_by_id: dict[str, str] = {}
        for txn in txns_resp.get("transactions", []):
            acc_id = str(txn.get("account_id", ""))
            imp_at = str((txn.get("import_meta") or {}).get("imported_at") or "")
            if acc_id and imp_at and imp_at > last_import_by_id.get(acc_id, ""):
                last_import_by_id[acc_id] = imp_at

        enriched: list[dict[str, Any]] = []
        for acc in acc_resp.get("accounts", []):
            acc_id = str(acc.get("id", ""))
            st = stats_by_id.get(acc_id, {})
            by_cur = st.get("by_currency", {})
            acc_cur = str(acc.get("currency") or "EUR").upper()
            cur_stats = by_cur.get(acc_cur) or (next(iter(by_cur.values())) if by_cur else {})
            enriched.append({
                **acc,
                "transaction_count": int(st.get("count", 0)),
                "first_date": st.get("first_date"),
                "last_date": st.get("last_date"),
                "last_updated": last_import_by_id.get(acc_id) or st.get("last_date"),
                "balance": float(cur_stats.get("net_total", 0.0)),
                "income_total": float(cur_stats.get("income_total", 0.0)),
                "expense_total": float(cur_stats.get("expense_total", 0.0)),
                "by_currency": by_cur,
            })

        global_cur = stats_resp.get("by_currency", {})
        primary_cur = "EUR" if "EUR" in global_cur else (next(iter(global_cur)) if global_cur else "EUR")
        total_balance = float((global_cur.get(primary_cur) or {}).get("net_total", 0.0))

        return {
            "count": len(enriched),
            "total_transactions": int(stats_resp.get("total_count", 0)),
            "total_balance": total_balance,
            "currency": primary_cur,
            "by_currency": global_cur,
            "accounts": enriched,
        }

    def save_account(self, account_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Create or update an account via ACCOUNT_SAVE."""
        accounts_resp = self._call({"command": "ACCOUNTS"})
        existing = next(
            (a for a in accounts_resp.get("accounts", []) if a.get("id") == account_id),
            None,
        )
        account_payload: dict[str, Any] = dict(existing) if existing else {"id": account_id}
        account_payload.pop("auto_created", None)
        for key in ("name", "institution", "account_type", "iban", "account_number", "currency"):
            if key in updates and updates[key] is not None:
                account_payload[key] = updates[key]
        account_payload["id"] = account_id
        return self._call({"command": "ACCOUNT_SAVE", "account": account_payload})

    def list_transactions(
        self,
        *,
        source: str | None = None,
        account_id: str | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        min_amount: float | None = None,
        max_amount: float | None = None,
        status: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Return filtered transactions and Decimal-accurate sums over the full filtered set."""
        req: dict[str, Any] = {"command": "TRANSACTIONS", "limit": 0, "offset": 0}
        for key, val in (
            ("source", source),
            ("account_id", account_id),
            ("date_from", date_from),
            ("date_to", date_to),
            ("query", query),
            ("min_amount", min_amount),
            ("max_amount", max_amount),
        ):
            if val is not None and val != "":
                req[key] = val

        resp = self._call(req)
        items: list[dict[str, Any]] = list(resp.get("transactions", []))
        status_norm = status.strip().lower() if status else ""
        if status_norm in ("booked", "pending"):
            items = [t for t in items if str(t.get("status", "")).lower() == status_norm]

        summary = _summarize_transactions(items)
        start = max(offset, 0)
        page = items[start:] if limit <= 0 else items[start : start + limit]
        return {
            "total": len(items),
            "count": len(page),
            "offset": start,
            "limit": limit,
            "summary": summary,
            "transactions": page,
        }

    def get_transaction(self, transaction_id: str) -> dict[str, Any] | None:
        """Look up a single transaction by its transaction_id."""
        resp = self._call({"command": "TRANSACTIONS", "limit": 0, "offset": 0})
        for txn in resp.get("transactions", []):
            if txn.get("transaction_id") == transaction_id:
                return txn
        return None

    def run_etl_sskm(
        self,
        *,
        input_path: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Execute ETL_SSKM for a given CSV file or the latest SSKM export."""
        req: dict[str, Any] = {
            "command": "ETL_SSKM",
            "include_pending": include_pending,
            "dry_run": dry_run,
        }
        if input_path:
            req["input_path"] = input_path
        return self._call(req)

    def list_csv_files(self) -> list[dict[str, Any]]:
        """List available CSV files in <home_dir>/data sorted newest-first."""
        data_dir = self.home_dir / "data"
        if not data_dir.exists():
            return []
        files = sorted(data_dir.glob("*.csv"), key=lambda p: p.stat().st_mtime, reverse=True)
        return [
            {
                "name": path.name,
                "path": str(path),
                "size_bytes": path.stat().st_size,
                "modified_at": datetime.fromtimestamp(path.stat().st_mtime, tz=UTC).isoformat(),
            }
            for path in files
        ]

    def save_uploaded_csv(self, filename: str, raw_bytes: bytes) -> Path:
        """Persist an uploaded CSV file safely inside <home_dir>/data."""
        base = Path(filename).name
        safe = re.sub(r"[^A-Za-z0-9._-]", "_", base)
        if not safe.lower().endswith(".csv"):
            safe = f"{safe}.csv"
        if not safe or safe == ".csv":
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            safe = f"sskm_upload_{stamp}.csv"

        data_dir = self.home_dir / "data"
        data_dir.mkdir(parents=True, exist_ok=True)
        target = (data_dir / safe).resolve()
        if not target.is_relative_to(data_dir.resolve()):
            raise CoreBridgeError("Ungültiger Dateiname für CSV-Upload")
        target.write_bytes(raw_bytes)
        return target

    # --- Aerzte / Documents ---

    def get_docs_config(self) -> dict[str, Any]:
        """Return configured read-only Aerzte source folder."""
        return self._call({"command": "DOCS_CONFIG"})

    def save_docs_config(self, source_root: str) -> dict[str, Any]:
        """Save read-only Aerzte source folder to data/aerzte/config.json."""
        return self._call({"command": "DOCS_CONFIG_SAVE", "source_root": source_root})

    def scan_docs(self, *, source_root: str | None = None, dry_run: bool = False) -> dict[str, Any]:
        """Run read-only DOCS_SCAN into data/aerzte/documents.jsonl."""
        req: dict[str, Any] = {"command": "DOCS_SCAN", "dry_run": dry_run}
        if source_root:
            req["source_root"] = source_root
        return self._call(req)

    def list_docs(
        self,
        *,
        doc_type: str | None = None,
        payment_status: str | None = None,
        needs_review: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Query medical documents metadata stored in data/aerzte/documents.jsonl."""
        req: dict[str, Any] = {"command": "DOCS_LIST", "limit": limit, "offset": offset}
        for key, val in (
            ("doc_type", doc_type),
            ("payment_status", payment_status),
            ("needs_review", needs_review),
            ("date_from", date_from),
            ("date_to", date_to),
            ("query", query),
        ):
            if val is not None and val != "":
                req[key] = val
        return self._call(req)

    def get_doc(self, doc_id: str) -> dict[str, Any]:
        """Fetch a single document metadata record by doc_id."""
        return self._call({"command": "DOCS_GET", "doc_id": doc_id})

    def save_doc(self, doc_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Update document metadata in data/aerzte/documents.jsonl (original file untouched)."""
        return self._call({"command": "DOCS_SAVE", "doc_id": doc_id, **updates})

    def docs_stats(self) -> dict[str, Any]:
        """Return Aerzte document and invoice statistics."""
        return self._call({"command": "DOCS_STATS"})
