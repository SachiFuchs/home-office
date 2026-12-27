"""Bridge between FastAPI web backend and the unified Home-Office core package."""

from __future__ import annotations

import json
import os
import re
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

from core.banking.dkb_psd2_etl import Psd2Etl
from core.banking.enable_banking_client import EnableBankingClient, EnableBankingError
from core.banking.paypal_etl import PaypalEtl
from core.command_handler import CommandHandler
from core.constants import BANK_SYNC_META_FILENAME, BANKING_SUBDIR, STALE_WARNING_HOURS

PROJECT_ROOT = Path(__file__).resolve().parent.parent


def _compute_freshness(
    last_updated: str | None,
    threshold_hours: int = STALE_WARNING_HOURS,
) -> dict[str, Any]:
    """Compute whether a timestamp is fresh (<= threshold_hours) or stale/missing."""
    if not last_updated:
        return {
            "last_updated": None,
            "age_hours": None,
            "is_stale": True,
            "status": "never",
            "threshold_hours": threshold_hours,
        }
    text = str(last_updated).strip()
    try:
        if len(text) == 10 and text[4] == "-" and text[7] == "-":
            parsed = datetime.fromisoformat(f"{text}T00:00:00+00:00")
        else:
            parsed = datetime.fromisoformat(text)
        if parsed.tzinfo is None:
            parsed = parsed.replace(tzinfo=UTC)
        age_hours = max(0.0, (datetime.now(UTC) - parsed.astimezone(UTC)).total_seconds() / 3600.0)
        is_stale = age_hours > float(threshold_hours)
        return {
            "last_updated": text,
            "age_hours": round(age_hours, 1),
            "is_stale": is_stale,
            "status": "stale" if is_stale else "ok",
            "threshold_hours": threshold_hours,
        }
    except ValueError:
        return {
            "last_updated": text,
            "age_hours": None,
            "is_stale": True,
            "status": "stale",
            "threshold_hours": threshold_hours,
        }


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

    def _read_bank_sync_meta(self) -> dict[str, dict[str, Any]]:
        """Read data/banken/sync_meta.json if present."""
        meta_path = self.home_dir / BANKING_SUBDIR / BANK_SYNC_META_FILENAME
        if not meta_path.exists():
            return {}
        try:
            raw = json.loads(meta_path.read_text(encoding="utf-8"))
            insts = raw.get("institutions") if isinstance(raw, dict) else None
            return insts if isinstance(insts, dict) else {}
        except (OSError, json.JSONDecodeError):
            return {}

    def list_accounts(self) -> dict[str, Any]:
        """Return accounts enriched with transaction counts, last update, and balance."""
        acc_resp = self._call({"command": "ACCOUNTS"})
        stats_resp = self._call({"command": "STATS"})
        txns_resp = self._call({"command": "TRANSACTIONS", "limit": 0, "offset": 0})
        sync_meta = self._read_bank_sync_meta()
        stats_by_id = {str(r.get("account_id", "")): r for r in stats_resp.get("accounts", [])}

        last_import_by_id: dict[str, str] = {}
        last_import_by_inst: dict[str, str] = {}
        for txn in txns_resp.get("transactions", []):
            acc_id = str(txn.get("account_id", ""))
            src = str(txn.get("source", "")).lower()
            imp_at = str((txn.get("import_meta") or {}).get("imported_at") or "")
            if acc_id and imp_at and imp_at > last_import_by_id.get(acc_id, ""):
                last_import_by_id[acc_id] = imp_at
            if src and imp_at and imp_at > last_import_by_inst.get(src, ""):
                last_import_by_inst[src] = imp_at

        enriched: list[dict[str, Any]] = []
        for acc in acc_resp.get("accounts", []):
            acc_id = str(acc.get("id", ""))
            inst = str(acc.get("institution", "")).lower()
            st = stats_by_id.get(acc_id, {})
            by_cur = st.get("by_currency", {})
            acc_cur = str(acc.get("currency") or "EUR").upper()
            cur_stats = by_cur.get(acc_cur) or (next(iter(by_cur.values())) if by_cur else {})
            inst_sync = (sync_meta.get(inst) or {}).get("last_sync_at")
            last_updated = inst_sync or last_import_by_id.get(acc_id) or st.get("last_date")
            enriched.append({
                **acc,
                "transaction_count": int(st.get("count", 0)),
                "first_date": st.get("first_date"),
                "last_date": st.get("last_date"),
                "last_updated": last_updated,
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

    def _build_bank_entry(
        self,
        *,
        bank_id: str,
        name: str,
        full_name: str,
        all_accounts: list[dict[str, Any]],
        sync_meta: dict[str, dict[str, Any]],
        default_currency: str,
    ) -> dict[str, Any]:
        """Compute summary metrics and freshness for one active bank institution."""
        accounts = [a for a in all_accounts if str(a.get("institution", "")).lower() == bank_id]
        txns = sum(int(a.get("transaction_count", 0)) for a in accounts)
        balance = float(
            sum((Decimal(str(a.get("balance", 0.0))) for a in accounts), Decimal("0.00")).quantize(
                Decimal("0.01")
            )
        )
        sync_at = (sync_meta.get(bank_id) or {}).get("last_sync_at")
        if not sync_at:
            candidates = [str(a.get("last_updated")) for a in accounts if a.get("last_updated")]
            sync_at = max(candidates) if candidates else None
        fresh = _compute_freshness(sync_at)
        last_booking = max((str(a["last_date"]) for a in accounts if a.get("last_date")), default=None)
        return {
            "id": bank_id,
            "name": name,
            "full_name": full_name,
            "implemented": True,
            "status_label": "Aktiv",
            "account_count": len(accounts),
            "transaction_count": txns,
            "total_balance": balance,
            "currency": default_currency,
            "last_booking_date": last_booking,
            "last_updated": fresh["last_updated"],
            "age_hours": fresh["age_hours"],
            "is_stale": fresh["is_stale"],
            "freshness_status": fresh["status"],
            "accounts": accounts,
        }

    def _build_ing_bank_entry(self, default_currency: str) -> dict[str, Any]:
        """Build the ING Baufinanzierung summary entry from data/banken/ing_*.json."""
        base = self.home_dir / BANKING_SUBDIR
        ov_path = base / "ing_overview.json"
        docs_path = base / "ing_documents.json"
        overview: dict[str, Any] = {}
        docs_list: list[dict[str, Any]] = []
        if ov_path.is_file():
            try:
                raw = json.loads(ov_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    overview = raw
            except (OSError, json.JSONDecodeError):
                pass
        if docs_path.is_file():
            try:
                raw_d = json.loads(docs_path.read_text(encoding="utf-8"))
                if isinstance(raw_d, dict) and isinstance(raw_d.get("documents"), list):
                    docs_list = raw_d["documents"]
            except (OSError, json.JSONDecodeError):
                pass

        loan = overview.get("loan") or {}
        bal = loan.get("current_balance_eur")
        bal_val = float(bal) if bal is not None else None
        recent = overview.get("recent_payments") or []
        last_updated = overview.get("as_of_date") or overview.get("updated_at")
        last_booking = overview.get("last_booking_date")
        imp_docs = sum(1 for d in docs_list if d.get("important"))
        acc_entry = {
            "id": "ing-baufi-2010885408",
            "name": overview.get("account_name") or "Baufinanzierung",
            "institution": "ing",
            "account_type": "loan",
            "iban": loan.get("iban") or "DE41 5001 0517 2010 8854 08",
            "account_number": loan.get("account_number") or "2010885408",
            "currency": default_currency,
            "balance": bal_val if bal_val is not None else 0.0,
            "transaction_count": len(recent),
            "last_date": last_booking,
            "last_updated": last_updated,
        }
        return {
            "id": "ing",
            "name": overview.get("name") or "ING",
            "full_name": overview.get("full_name") or "ING-DiBa AG (Baufinanzierung)",
            "kind": "loan",
            "implemented": True,
            "status_label": "Aktiv (Kreditkonto)",
            "account_count": 1,
            "transaction_count": len(recent),
            "total_balance": bal_val,
            "currency": default_currency,
            "last_booking_date": last_booking,
            "last_updated": last_updated,
            "age_hours": None,
            "is_stale": False,
            "freshness_status": "ok",
            "important_documents": imp_docs,
            "total_documents": len(docs_list),
            "accounts": [acc_entry],
        }

    def _build_volksbank_bank_entry(self, default_currency: str) -> dict[str, Any]:
        """Build the Volksbank Göppingen eG multi-account summary entry from data/banken/volksbank_*.json."""
        base = self.home_dir / BANKING_SUBDIR
        ov_path = base / "volksbank_overview.json"
        docs_path = base / "volksbank_documents.json"
        overview: dict[str, Any] = {}
        docs_list: list[dict[str, Any]] = []
        if ov_path.is_file():
            try:
                raw = json.loads(ov_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    overview = raw
            except (OSError, json.JSONDecodeError):
                pass
        if docs_path.is_file():
            try:
                raw_d = json.loads(docs_path.read_text(encoding="utf-8"))
                if isinstance(raw_d, dict) and isinstance(raw_d.get("documents"), list):
                    docs_list = raw_d["documents"]
            except (OSError, json.JSONDecodeError):
                pass

        raw_accounts = overview.get("accounts") or []
        accounts: list[dict[str, Any]] = []
        total_txns = 0
        for acc in raw_accounts:
            bal = acc.get("balance_eur")
            bal_f = float(bal) if bal is not None else 0.0
            txns_cnt = int(acc.get("transaction_count_csv") or len(acc.get("recent_transactions") or []))
            total_txns += txns_cnt
            accounts.append(
                {
                    "id": acc.get("id") or "volksbank-acc",
                    "name": acc.get("name") or "Volksbank Konto",
                    "institution": "volksbank",
                    "account_type": acc.get("account_type") or "checking",
                    "iban": acc.get("iban"),
                    "account_number": acc.get("account_number"),
                    "currency": acc.get("currency") or default_currency,
                    "balance": bal_f,
                    "transaction_count": txns_cnt,
                    "last_date": acc.get("last_booking_date"),
                    "last_updated": acc.get("as_of_date") or overview.get("as_of_date"),
                }
            )

        summary = overview.get("summary") or {}
        if summary.get("total_balance_eur") is not None:
            total_bal: float | None = float(summary["total_balance_eur"])
        elif accounts:
            total_bal = float(
                sum((Decimal(str(a["balance"])) for a in accounts), Decimal("0.00")).quantize(
                    Decimal("0.01")
                )
            )
        else:
            total_bal = None

        last_updated = overview.get("as_of_date") or overview.get("updated_at")
        last_booking = overview.get("last_booking_date") or max(
            (str(a["last_date"]) for a in accounts if a.get("last_date")),
            default=None,
        )
        imp_docs = sum(1 for d in docs_list if d.get("important"))
        acc_count = len(accounts)
        return {
            "id": "volksbank",
            "name": overview.get("name") or "Volksbank",
            "full_name": overview.get("full_name") or "Volksbank Göppingen eG",
            "kind": "multi_account",
            "implemented": True,
            "status_label": f"Aktiv ({acc_count} Konten)" if acc_count else "Aktiv",
            "account_count": acc_count,
            "transaction_count": total_txns,
            "total_balance": total_bal,
            "currency": default_currency,
            "last_booking_date": last_booking,
            "last_updated": last_updated,
            "age_hours": None,
            "is_stale": False,
            "freshness_status": "ok",
            "important_documents": imp_docs,
            "total_documents": len(docs_list),
            "accounts": accounts,
        }

    def _build_adac_bank_entry(self, default_currency: str) -> dict[str, Any]:
        """Build the ADAC Kreditkarte summary entry from data/banken/adac_*.json."""
        base = self.home_dir / BANKING_SUBDIR
        ov_path = base / "adac_overview.json"
        docs_path = base / "adac_documents.json"
        overview: dict[str, Any] = {}
        docs_list: list[dict[str, Any]] = []
        if ov_path.is_file():
            try:
                raw = json.loads(ov_path.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    overview = raw
            except (OSError, json.JSONDecodeError):
                pass
        if docs_path.is_file():
            try:
                raw_d = json.loads(docs_path.read_text(encoding="utf-8"))
                if isinstance(raw_d, dict) and isinstance(raw_d.get("documents"), list):
                    docs_list = raw_d["documents"]
            except (OSError, json.JSONDecodeError):
                pass

        account = overview.get("account") or {}
        bal = account.get("balance_eur")
        bal_val = float(bal) if bal is not None else None
        recent = overview.get("recent_transactions") or []
        cards = overview.get("cards") or []
        last_updated = overview.get("as_of_date") or overview.get("updated_at")
        last_booking = overview.get("last_booking_date")
        imp_docs = sum(1 for d in docs_list if d.get("important"))
        holder = overview.get("holder") or {}
        acc_entry = {
            "id": account.get("id") or "adac-kartenkonto-7923486871",
            "name": account.get("name") or "ADAC Kartenkonto",
            "institution": "adac",
            "account_type": "credit_card",
            "iban": account.get("iban_masked"),
            "account_number": holder.get("customer_number"),
            "currency": account.get("currency") or default_currency,
            "balance": bal_val if bal_val is not None else 0.0,
            "transaction_count": len(recent),
            "last_date": last_booking,
            "last_updated": last_updated,
        }
        card_cnt = len(cards)
        return {
            "id": "adac",
            "name": overview.get("name") or "ADAC Kreditkarte",
            "full_name": overview.get("full_name") or "ADAC Karten-Service (Solaris SE)",
            "kind": "credit_card",
            "implemented": True,
            "status_label": f"Aktiv ({card_cnt} Karten)" if card_cnt else "Aktiv (Kreditkarte)",
            "account_count": 1,
            "transaction_count": len(recent),
            "total_balance": bal_val,
            "currency": account.get("currency") or default_currency,
            "last_booking_date": last_booking,
            "last_updated": last_updated,
            "age_hours": None,
            "is_stale": False,
            "freshness_status": "ok",
            "important_documents": imp_docs,
            "total_documents": len(docs_list),
            "accounts": [acc_entry],
        }

    def list_banks(self) -> dict[str, Any]:
        """Return structured overview of configured banks (SSKM, DKB, PayPal, ING, Volksbank & ADAC active)."""
        acc_data = self.list_accounts()
        sync_meta = self._read_bank_sync_meta()
        all_accounts = acc_data["accounts"]
        default_currency = acc_data["currency"]

        banks = [
            self._build_bank_entry(
                bank_id="sskm",
                name="SSKM",
                full_name="Stadtsparkasse München",
                all_accounts=all_accounts,
                sync_meta=sync_meta,
                default_currency=default_currency,
            ),
            self._build_bank_entry(
                bank_id="dkb",
                name="DKB",
                full_name="Deutsche Kreditbank (DKB)",
                all_accounts=all_accounts,
                sync_meta=sync_meta,
                default_currency=default_currency,
            ),
            self._build_bank_entry(
                bank_id="paypal",
                name="PayPal",
                full_name="PayPal (PSD2 / Enable Banking)",
                all_accounts=all_accounts,
                sync_meta=sync_meta,
                default_currency=default_currency,
            ),
            self._build_ing_bank_entry(default_currency=default_currency),
            self._build_volksbank_bank_entry(default_currency=default_currency),
            self._build_adac_bank_entry(default_currency=default_currency),
        ]
        return {
            "count": len(banks),
            "total_accounts": acc_data["count"],
            "total_transactions": acc_data["total_transactions"],
            "total_balance": acc_data["total_balance"],
            "currency": acc_data["currency"],
            "banks": banks,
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

    def get_sskm_import_info(self) -> dict[str, Any]:
        """Return the date range and count of already imported SSKM transactions."""
        stats = self._call({"command": "STATS", "source": "sskm"})
        return {
            "loaded_until": stats.get("last_date"),
            "loaded_from": stats.get("first_date"),
            "transaction_count": int(stats.get("total_count", 0)),
        }

    def run_etl_dkb(
        self,
        *,
        input_path: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Execute ETL_DKB for a given CSV file or the latest DKB export."""
        req: dict[str, Any] = {
            "command": "ETL_DKB",
            "include_pending": include_pending,
            "dry_run": dry_run,
        }
        if input_path:
            req["input_path"] = input_path
        return self._call(req)

    def run_etl_paypal(
        self,
        *,
        input_path: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Run the PayPal CSV ETL pipeline via PaypalEtl."""
        try:
            return PaypalEtl(self.home_dir).run(
                input_path=input_path,
                include_pending=include_pending,
                dry_run=dry_run,
            )
        except (FileNotFoundError, ValueError, OSError) as exc:
            raise CoreBridgeError(str(exc)) from exc

    @staticmethod
    def _classify_csv_bank(csv_path: Path) -> str | None:
        """Inspect the first lines of a CSV file to detect whether it belongs to dkb/paypal/sskm."""
        try:
            with csv_path.open("rb") as fh:
                sample = fh.read(4096)
        except OSError:
            return None
        text = ""
        for enc in ("utf-8-sig", "utf-8", "cp1252", "latin-1"):
            try:
                text = sample.decode(enc)
                break
            except UnicodeDecodeError:
                continue
        lower = text.lower()
        if "buchungsdatum" in lower and (
            "zahlungspflichtige" in lower or "betrag (€)" in lower or "umsatztyp" in lower
        ):
            return "dkb"
        if "auftragskonto" in lower and "buchungstag" in lower and "valutadatum" in lower:
            return "sskm"
        if (
            ("transaktionscode" in lower or "transaction id" in lower)
            and ("brutto" in lower or "gross" in lower)
            and ("datum" in lower or "date" in lower)
        ):
            return "paypal"
        return None

    def list_downloads_csvs(
        self, bank_id: str, *, downloads_dir: Path | None = None
    ) -> list[dict[str, Any]]:
        """List matching CSV files for bank_id in the user's Downloads folder (newest first)."""
        bid = bank_id.strip().lower()
        folder = downloads_dir if downloads_dir is not None else (Path.home() / "Downloads")
        if not folder.is_dir():
            return []
        candidates = sorted(
            folder.glob("*.csv"),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )[:60]
        matches: list[dict[str, Any]] = []
        for path in candidates:
            if self._classify_csv_bank(path) == bid:
                stat = path.stat()
                matches.append(
                    {
                        "name": path.name,
                        "path": str(path),
                        "size_bytes": stat.st_size,
                        "modified": datetime.fromtimestamp(stat.st_mtime)
                        .astimezone()
                        .isoformat(timespec="seconds"),
                    }
                )
        return matches

    def import_from_downloads(
        self,
        bank_id: str,
        *,
        filename: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
        downloads_dir: Path | None = None,
    ) -> dict[str, Any]:
        """Import the newest (or chosen) matching CSV for bank_id from ~/Downloads."""
        bid = bank_id.strip().lower()
        matches = self.list_downloads_csvs(bid, downloads_dir=downloads_dir)
        if not matches:
            folder = downloads_dir if downloads_dir is not None else (Path.home() / "Downloads")
            raise CoreBridgeError(
                f"Keine passende {bid.upper()}-CSV im Downloads-Ordner ({folder}) gefunden."
            )
        selected = matches[0]
        if filename:
            by_name = next((m for m in matches if m["name"] == filename), None)
            if by_name is None:
                raise CoreBridgeError(f"Datei '{filename}' nicht in den erkannten {bid.upper()}-Downloads gefunden.")
            selected = by_name

        if bid == "dkb":
            return self.run_etl_dkb(
                input_path=selected["path"],
                include_pending=include_pending,
                dry_run=dry_run,
            )
        if bid == "sskm":
            return self.run_etl_sskm(
                input_path=selected["path"],
                include_pending=include_pending,
                dry_run=dry_run,
            )
        if bid == "paypal":
            return self.run_etl_paypal(
                input_path=selected["path"],
                include_pending=include_pending,
                dry_run=dry_run,
            )
        raise CoreBridgeError(f"Unbekannte Bank für Downloads-Import: {bank_id}")

    # --- PSD2 / Open-Banking (Enable Banking) for SSKM & DKB ---

    def _psd2_client(self, bank_id: str) -> EnableBankingClient:
        try:
            return EnableBankingClient(self.home_dir, bank_id=bank_id)
        except EnableBankingError as exc:
            raise CoreBridgeError(str(exc)) from exc

    def psd2_status(self, bank_id: str) -> dict[str, Any]:
        """Return the Enable Banking PSD2 configuration/consent status for a bank."""
        return self._psd2_client(bank_id).get_status()

    def psd2_update_config(self, bank_id: str, **kwargs: Any) -> dict[str, Any]:
        """Persist Enable Banking Application ID / private key / bank settings."""
        try:
            return self._psd2_client(bank_id).update_config(**kwargs)
        except EnableBankingError as exc:
            raise CoreBridgeError(str(exc)) from exc

    def psd2_start_auth(self, bank_id: str) -> dict[str, Any]:
        """Start the PSD2 consent flow and return the bank authorization URL."""
        try:
            return self._psd2_client(bank_id).start_auth()
        except EnableBankingError as exc:
            raise CoreBridgeError(str(exc)) from exc

    def psd2_complete_auth(
        self, bank_id: str, *, code: str, state: str | None
    ) -> dict[str, Any]:
        """Exchange the OAuth callback code for an Enable Banking session."""
        try:
            return self._psd2_client(bank_id).complete_auth(code=code, state=state)
        except EnableBankingError as exc:
            raise CoreBridgeError(str(exc)) from exc

    def psd2_complete_auth_from_url(self, bank_id: str, *, callback_url: str) -> dict[str, Any]:
        """Extract code/state from a pasted redirect URL (or raw code) and complete auth."""
        try:
            return self._psd2_client(bank_id).complete_auth_from_url(callback_url)
        except EnableBankingError as exc:
            raise CoreBridgeError(str(exc)) from exc

    def run_psd2_sync(
        self,
        bank_id: str,
        *,
        date_from: str | None = None,
        include_pending: bool = False,
        dry_run: bool = False,
    ) -> dict[str, Any]:
        """Fetch bank transactions via PSD2 API and merge them idempotently."""
        try:
            return Psd2Etl(self.home_dir, bank_id=bank_id).run(
                date_from=date_from,
                include_pending=include_pending,
                dry_run=dry_run,
            )
        except EnableBankingError as exc:
            raise CoreBridgeError(str(exc)) from exc

    def get_dkb_import_info(self) -> dict[str, Any]:
        """Return the date range and count of already imported DKB transactions."""
        stats = self._call({"command": "STATS", "source": "dkb"})
        return {
            "loaded_until": stats.get("last_date"),
            "loaded_from": stats.get("first_date"),
            "transaction_count": int(stats.get("total_count", 0)),
        }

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

    def scan_docs(
        self,
        *,
        source_root: str | None = None,
        dry_run: bool = False,
        reparse: bool = False,
    ) -> dict[str, Any]:
        """Run read-only DOCS_SCAN into data/aerzte/documents.jsonl."""
        req: dict[str, Any] = {"command": "DOCS_SCAN", "dry_run": dry_run, "reparse": reparse}
        if source_root:
            req["source_root"] = source_root
        return self._call(req)

    def list_docs(
        self,
        *,
        doc_type: str | None = None,
        payment_status: str | None = None,
        billing_status: str | None = None,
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
            ("billing_status", billing_status),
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

    # --- Versicherungen (uniVersa & multi-provider) ---

    def get_ins_config(self, provider: str = "universa") -> dict[str, Any]:
        """Return configured insurance source folder for a provider."""
        return self._call({"command": "INS_CONFIG", "provider": provider})

    def save_ins_config(
        self,
        source_root: str,
        *,
        provider: str = "universa",
        name: str | None = None,
        insurance_type: str | None = None,
    ) -> dict[str, Any]:
        """Save provider source_root to data/versicherungen/config.json."""
        req: dict[str, Any] = {
            "command": "INS_CONFIG_SAVE",
            "provider": provider,
            "source_root": source_root,
        }
        if name:
            req["name"] = name
        if insurance_type:
            req["insurance_type"] = insurance_type
        return self._call(req)

    def scan_ins(
        self,
        *,
        provider: str = "universa",
        source_root: str | None = None,
        dry_run: bool = False,
        reparse: bool = False,
    ) -> dict[str, Any]:
        """Run read-only INS_SCAN into data/versicherungen/documents.jsonl."""
        req: dict[str, Any] = {
            "command": "INS_SCAN",
            "provider": provider,
            "dry_run": dry_run,
            "reparse": reparse,
        }
        if source_root:
            req["source_root"] = source_root
        return self._call(req)

    def list_ins_docs(
        self,
        *,
        provider: str | None = "universa",
        category: str | None = None,
        status: str | None = None,
        needs_review: bool | None = None,
        date_from: str | None = None,
        date_to: str | None = None,
        query: str | None = None,
        limit: int = 500,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Query insurance documents metadata stored in data/versicherungen/documents.jsonl."""
        req: dict[str, Any] = {"command": "INS_LIST", "limit": limit, "offset": offset}
        for key, val in (
            ("provider", provider),
            ("category", category),
            ("status", status),
            ("needs_review", needs_review),
            ("date_from", date_from),
            ("date_to", date_to),
            ("query", query),
        ):
            if val is not None and val != "":
                req[key] = val
        return self._call(req)

    def get_ins_doc(self, doc_id: str) -> dict[str, Any]:
        """Fetch a single insurance document metadata record by doc_id."""
        return self._call({"command": "INS_GET", "doc_id": doc_id})

    def save_ins_doc(self, doc_id: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Update insurance document metadata in data/versicherungen/documents.jsonl."""
        return self._call({"command": "INS_SAVE", "doc_id": doc_id, **updates})

    def ins_stats(self, provider: str | None = "universa") -> dict[str, Any]:
        """Return insurance settlement and contract statistics."""
        req: dict[str, Any] = {"command": "INS_STATS"}
        if provider:
            req["provider"] = provider
        return self._call(req)

    def get_ins_contract(self, provider: str = "universa") -> dict[str, Any]:
        """Return persistent contract master data and values derived from contract docs."""
        return self._call({"command": "INS_CONTRACT_GET", "provider": provider})

    def save_ins_contract(self, provider: str, updates: dict[str, Any]) -> dict[str, Any]:
        """Persist provider-level contract master data."""
        return self._call({"command": "INS_CONTRACT_SAVE", "provider": provider, **updates})

    # --- Standard Life (Lebens- & Rentenversicherung) ---

    def _standard_life_dir(self) -> Path:
        return self.home_dir / "data" / "versicherungen"

    def save_standard_life_snapshot(self, snapshot: dict[str, Any]) -> Path:
        """Persist a Standard Life portal snapshot atomically as standard_life_YYYY-MM-DD.json."""
        target_dir = self._standard_life_dir()
        target_dir.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y-%m-%d")
        target = target_dir / f"standard_life_{stamp}.json"
        tmp = target.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(snapshot, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
        tmp.replace(target)
        return target

    def get_standard_life_overview(self) -> dict[str, Any]:
        """Return latest Standard Life snapshot, snapshot history, freshness, and local docs folder info."""
        snap_dir = self._standard_life_dir()
        files = sorted(snap_dir.glob("standard_life_*.json")) if snap_dir.exists() else []
        snapshots: list[dict[str, Any]] = []
        for fp in files:
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    snapshots.append({"file": fp.name, **data})
            except (OSError, json.JSONDecodeError):
                continue

        latest = snapshots[-1] if snapshots else None
        captured_at = latest.get("captured_at") if latest else None
        fresh = _compute_freshness(captured_at)

        docs_root = Path(r"D:\Users\Sachindra\Documents\Versicherungen\Standard Life")
        local_doc_count = 0
        if docs_root.is_dir():
            local_doc_count = sum(1 for p in docs_root.rglob("*") if p.is_file())

        trend = [
            {
                "file": s.get("file"),
                "captured_at": s.get("captured_at"),
                "as_of_date": (s.get("values") or {}).get("as_of_date"),
                "surrender_value_eur": (s.get("values") or {}).get("surrender_value_eur"),
                "avg_annual_return_percent": (s.get("values") or {}).get("avg_annual_return_percent"),
            }
            for s in snapshots
        ]

        return {
            "provider": "standard-life",
            "name": "Standard Life",
            "insurance_type": "lebensversicherung",
            "insurance_type_label": "Lebens- & Rentenversicherung",
            "source_root": str(docs_root),
            "source_exists": docs_root.is_dir(),
            "local_document_count": local_doc_count,
            "snapshot_count": len(snapshots),
            "latest": latest,
            "trend": trend,
            "last_updated": fresh["last_updated"],
            "age_hours": fresh["age_hours"],
            "is_stale": fresh["is_stale"],
            "freshness_status": fresh["status"],
        }

    # --- Allianz (Direktversicherung / bAV) ---

    def get_allianz_overview(self) -> dict[str, Any]:
        """Return latest Allianz snapshot (Standmitteilungen), freshness, and local docs folder info."""
        snap_dir = self._standard_life_dir()
        files = sorted(snap_dir.glob("allianz_*.json")) if snap_dir.exists() else []
        snapshots: list[dict[str, Any]] = []
        for fp in files:
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    snapshots.append({"file": fp.name, **data})
            except (OSError, json.JSONDecodeError):
                continue

        latest = snapshots[-1] if snapshots else None
        captured_at = latest.get("captured_at") if latest else None
        fresh = _compute_freshness(captured_at, threshold_hours=24 * 400)

        docs_root = Path(r"D:\Users\Sachindra\Documents\Versicherungen\Allianz")
        local_doc_count = 0
        if docs_root.is_dir():
            local_doc_count = sum(1 for p in docs_root.rglob("*") if p.is_file())

        return {
            "provider": "allianz",
            "name": "Allianz",
            "insurance_type": "lebensversicherung",
            "insurance_type_label": "Lebens- & Rentenversicherung",
            "source_root": str(docs_root),
            "source_exists": docs_root.is_dir(),
            "local_document_count": local_doc_count,
            "snapshot_count": len(snapshots),
            "latest": latest,
            "last_updated": fresh["last_updated"],
            "age_hours": fresh["age_hours"],
            "is_stale": fresh["is_stale"],
            "freshness_status": fresh["status"],
        }

    # --- BMW Altersvorsorge (Alterskapital, Zusatzvorsorge & VIFA AVWL) ---

    def get_bmw_altersvorsorge_overview(self) -> dict[str, Any]:
        """Return latest BMW Altersvorsorge snapshot (Kontoauszüge), documents metadata, freshness, and local docs folder info."""
        snap_dir = self._standard_life_dir()
        files = sorted(
            fp for fp in (snap_dir.glob("bmw_altersvorsorge_*.json") if snap_dir.exists() else [])
            if fp.name != "bmw_altersvorsorge_documents.json"
        )
        snapshots: list[dict[str, Any]] = []
        for fp in files:
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    snapshots.append({"file": fp.name, **data})
            except (OSError, json.JSONDecodeError):
                continue

        documents_meta: list[dict[str, Any]] = []
        docs_meta_path = snap_dir / "bmw_altersvorsorge_documents.json"
        if docs_meta_path.is_file():
            try:
                raw_meta = json.loads(docs_meta_path.read_text(encoding="utf-8"))
                if isinstance(raw_meta, dict) and isinstance(raw_meta.get("documents"), list):
                    documents_meta = raw_meta["documents"]
            except (OSError, json.JSONDecodeError):
                documents_meta = []

        latest = snapshots[-1] if snapshots else None
        captured_at = latest.get("captured_at") if latest else None
        fresh = _compute_freshness(captured_at, threshold_hours=24 * 400)

        docs_root = Path(r"D:\Users\Sachindra\Documents\Versicherungen\BMW Altersvorsorge")
        local_doc_count = 0
        if docs_root.is_dir():
            local_doc_count = sum(1 for p in docs_root.rglob("*") if p.is_file())

        return {
            "provider": "bmw-altersvorsorge",
            "name": "BMW Altersvorsorge",
            "insurance_type": "lebensversicherung",
            "insurance_type_label": "Lebens- & Rentenversicherung",
            "source_root": str(docs_root),
            "source_exists": docs_root.is_dir(),
            "local_document_count": local_doc_count,
            "snapshot_count": len(snapshots),
            "latest": latest,
            "documents": documents_meta,
            "last_updated": fresh["last_updated"],
            "age_hours": fresh["age_hours"],
            "is_stale": fresh["is_stale"],
            "freshness_status": fresh["status"],
        }

    # --- Rentenversicherung (BfA / Deutsche Rentenversicherung) ---

    def get_rentenversicherung_bfa_overview(self) -> dict[str, Any]:
        """Return latest Rentenversicherung (BfA) snapshot, freshness, and local docs folder info."""
        snap_dir = self._standard_life_dir()
        files = sorted(snap_dir.glob("rentenversicherung_bfa_*.json")) if snap_dir.exists() else []
        snapshots: list[dict[str, Any]] = []
        for fp in files:
            try:
                data = json.loads(fp.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    snapshots.append({"file": fp.name, **data})
            except (OSError, json.JSONDecodeError):
                continue

        latest = snapshots[-1] if snapshots else None
        captured_at = latest.get("captured_at") if latest else None
        fresh = _compute_freshness(captured_at, threshold_hours=24 * 400)

        docs_root = Path(r"D:\Users\Sachindra\Documents\Versicherungen\Rentenversicherung (BfA)")
        local_doc_count = 0
        if docs_root.is_dir():
            local_doc_count = sum(1 for p in docs_root.rglob("*") if p.is_file())

        return {
            "provider": "rentenversicherung-bfa",
            "name": "Rentenversicherung (BfA)",
            "insurance_type": "lebensversicherung",
            "insurance_type_label": "Lebens- & Rentenversicherung",
            "source_root": str(docs_root),
            "source_exists": docs_root.is_dir(),
            "local_document_count": local_doc_count,
            "snapshot_count": len(snapshots),
            "latest": latest,
            "last_updated": fresh["last_updated"],
            "age_hours": fresh["age_hours"],
            "is_stale": fresh["is_stale"],
            "freshness_status": fresh["status"],
        }

    # --- HUK24 (Sachversicherung / KFZ) ---

    def get_huk_overview(self) -> dict[str, Any]:
        """Return HUK24 KFZ overview, document counts, freshness, and local docs folder info."""
        snap_dir = self._standard_life_dir()
        overview_file = snap_dir / "huk_overview.json"
        docs_file = snap_dir / "huk_documents.json"

        overview: dict[str, Any] = {}
        if overview_file.is_file():
            try:
                raw = json.loads(overview_file.read_text(encoding="utf-8"))
                if isinstance(raw, dict):
                    overview = raw
            except (OSError, json.JSONDecodeError):
                overview = {}

        docs: list[dict[str, Any]] = []
        if docs_file.is_file():
            try:
                raw_docs = json.loads(docs_file.read_text(encoding="utf-8"))
                if isinstance(raw_docs, dict) and isinstance(raw_docs.get("documents"), list):
                    docs = raw_docs["documents"]
            except (OSError, json.JSONDecodeError):
                docs = []

        docs_root = Path(str(overview.get("source_root") or r"D:\Users\Sachindra\Documents\Versicherungen\HUK24"))
        local_doc_count = len(docs)
        if not local_doc_count and docs_root.is_dir():
            local_doc_count = sum(1 for p in docs_root.iterdir() if p.is_file())
        important_doc_count = sum(1 for d in docs if d.get("important"))

        updated_at = overview.get("updated_at") or overview.get("as_of_date")
        fresh = _compute_freshness(updated_at, threshold_hours=24 * 400)

        return {
            "provider": "huk",
            "name": overview.get("name") or "HUK24 (KFZ)",
            "insurance_type": "sachversicherung",
            "insurance_type_label": "Sachversicherung (KFZ)",
            "source_root": str(docs_root),
            "source_exists": docs_root.is_dir(),
            "local_document_count": local_doc_count,
            "important_document_count": important_doc_count,
            "overview": overview,
            "last_updated": fresh["last_updated"],
            "age_hours": fresh["age_hours"],
            "is_stale": fresh["is_stale"],
            "freshness_status": fresh["status"],
        }

    def list_insurance_providers(self) -> dict[str, Any]:
        """Return structured list of insurance providers grouped by insurance type."""
        cfg = self.get_ins_config("universa")
        stats = self.ins_stats("universa")
        docs_resp = self.list_ins_docs(provider="universa", limit=0, offset=0)
        docs = docs_resp.get("documents", [])

        last_updated = cfg.get("last_scan_at")
        if not last_updated and docs:
            stamps = [
                str(d.get("imported_at") or d.get("updated_at") or "")
                for d in docs
                if d.get("imported_at") or d.get("updated_at")
            ]
            last_updated = max(stamps) if stamps else None
        fresh = _compute_freshness(last_updated)

        docs_base = Path(r"D:\Users\Sachindra\Documents\Versicherungen")

        def _planned(
            provider_id: str,
            name: str,
            insurance_type: str,
            insurance_type_label: str,
            folder_name: str,
            status_label: str = "Später",
        ) -> dict[str, Any]:
            source_path = docs_base / folder_name
            return {
                "id": provider_id,
                "name": name,
                "insurance_type": insurance_type,
                "insurance_type_label": insurance_type_label,
                "implemented": False,
                "status_label": status_label,
                "source_root": str(source_path),
                "source_exists": source_path.exists(),
                "last_updated": None,
                "age_hours": None,
                "is_stale": False,
                "freshness_status": "not_implemented",
                "document_count": 0,
                "needs_review_count": 0,
                "by_category": {},
                "settlements": {},
                "contracts": {},
                "contract_info": {},
            }

        sl_overview = self.get_standard_life_overview()
        sl_latest = sl_overview.get("latest") or {}
        sl_values = sl_latest.get("values") or {}
        sl_contract = sl_latest.get("contract") or {}

        az_overview = self.get_allianz_overview()
        az_latest = az_overview.get("latest") or {}
        az_values = az_latest.get("values") or {}
        az_contract = az_latest.get("contract") or {}

        bmw_overview = self.get_bmw_altersvorsorge_overview()
        bmw_latest = bmw_overview.get("latest") or {}
        bmw_values = bmw_latest.get("values") or {}
        bmw_contract = bmw_latest.get("contract") or {}

        rv_overview = self.get_rentenversicherung_bfa_overview()
        rv_latest = rv_overview.get("latest") or {}
        rv_values = rv_latest.get("values") or {}
        rv_contract = rv_latest.get("contract") or {}

        huk_overview = self.get_huk_overview()
        huk_data = huk_overview.get("overview") or {}
        huk_contract = huk_data.get("contract") or {}
        huk_vehicle = huk_data.get("vehicle") or {}

        providers = [
            {
                "id": "universa",
                "name": cfg.get("name") or "uniVersa",
                "insurance_type": cfg.get("insurance_type") or "krankenversicherung",
                "insurance_type_label": "Krankenversicherung (PKV)",
                "implemented": True,
                "status_label": "Aktiv",
                "source_root": cfg.get("source_root"),
                "source_exists": bool(cfg.get("exists")),
                "last_updated": fresh["last_updated"],
                "age_hours": fresh["age_hours"],
                "is_stale": fresh["is_stale"],
                "freshness_status": fresh["status"],
                "document_count": int(stats.get("total_count", 0)),
                "needs_review_count": int(stats.get("needs_review_count", 0)),
                "by_category": stats.get("by_category", {}),
                "settlements": stats.get("settlements", {}),
                "contracts": stats.get("contracts", {}),
                "contract_info": cfg.get("contract_info") or {},
            },
            {
                "id": "huk",
                "name": huk_overview["name"],
                "insurance_type": "sachversicherung",
                "insurance_type_label": "Sachversicherung (KFZ)",
                "implemented": True,
                "status_label": "Aktiv",
                "source_root": huk_overview["source_root"],
                "source_exists": huk_overview["source_exists"],
                "last_updated": huk_overview["last_updated"],
                "age_hours": huk_overview["age_hours"],
                "is_stale": huk_overview["is_stale"],
                "freshness_status": huk_overview["freshness_status"],
                "document_count": int(huk_overview["local_document_count"]),
                "important_document_count": int(huk_overview["important_document_count"]),
                "policy_number": huk_contract.get("policy_number"),
                "license_plate": huk_vehicle.get("license_plate"),
                "vehicle_label": " ".join(
                    p for p in (huk_vehicle.get("make"), huk_vehicle.get("license_plate")) if p
                )
                or None,
                "annual_contribution_eur": huk_contract.get("annual_contribution_eur"),
                "sf_liability": huk_contract.get("sf_liability_2027"),
                "sf_kasko": huk_contract.get("sf_kasko_2027"),
                "telematik_bonus_pct": huk_contract.get("telematik_bonus_pct"),
                "valid_from": huk_data.get("valid_from"),
                "as_of_date": huk_data.get("as_of_date"),
                "needs_review_count": 0,
                "by_category": {},
                "settlements": {},
                "contracts": {},
                "contract_info": {},
            },
            {
                "id": "standard-life",
                "name": "Standard Life",
                "insurance_type": "lebensversicherung",
                "insurance_type_label": "Lebens- & Rentenversicherung",
                "implemented": True,
                "status_label": "Aktiv",
                "source_root": sl_overview["source_root"],
                "source_exists": sl_overview["source_exists"],
                "last_updated": sl_overview["last_updated"],
                "age_hours": sl_overview["age_hours"],
                "is_stale": sl_overview["is_stale"],
                "freshness_status": sl_overview["freshness_status"],
                "document_count": int(sl_overview["local_document_count"]),
                "snapshot_count": int(sl_overview["snapshot_count"]),
                "policy_number": sl_contract.get("policy_number"),
                "surrender_value_eur": sl_values.get("surrender_value_eur"),
                "guaranteed_maturity_value_eur": sl_values.get("guaranteed_maturity_value_eur"),
                "avg_annual_return_percent": sl_values.get("avg_annual_return_percent"),
                "needs_review_count": 0,
                "by_category": {},
                "settlements": {},
                "contracts": {},
                "contract_info": {},
            },
            {
                "id": "bmw-altersvorsorge",
                "name": "BMW Altersvorsorge",
                "insurance_type": "lebensversicherung",
                "insurance_type_label": "Lebens- & Rentenversicherung",
                "implemented": True,
                "status_label": "Aktiv",
                "source_root": bmw_overview["source_root"],
                "source_exists": bmw_overview["source_exists"],
                "last_updated": bmw_overview["last_updated"],
                "age_hours": bmw_overview["age_hours"],
                "is_stale": bmw_overview["is_stale"],
                "freshness_status": bmw_overview["freshness_status"],
                "document_count": int(bmw_overview["local_document_count"]),
                "snapshot_count": int(bmw_overview["snapshot_count"]),
                "personal_number": bmw_contract.get("personal_number"),
                "vifa_policy_number": bmw_contract.get("vifa_policy_number"),
                "total_balance_eur": bmw_values.get("total_balance_eur"),
                "total_contributions_eur": bmw_values.get("total_contributions_eur"),
                "total_performance_eur": bmw_values.get("total_performance_eur"),
                "total_guaranteed_eur": bmw_values.get("total_guaranteed_eur"),
                "as_of_date": bmw_values.get("as_of_date"),
                "needs_review_count": 0,
                "by_category": {},
                "settlements": {},
                "contracts": {},
                "contract_info": {},
            },
            {
                "id": "allianz",
                "name": "Allianz",
                "insurance_type": "lebensversicherung",
                "insurance_type_label": "Lebens- & Rentenversicherung",
                "implemented": True,
                "status_label": "Aktiv",
                "source_root": az_overview["source_root"],
                "source_exists": az_overview["source_exists"],
                "last_updated": az_overview["last_updated"],
                "age_hours": az_overview["age_hours"],
                "is_stale": az_overview["is_stale"],
                "freshness_status": az_overview["freshness_status"],
                "document_count": int(az_overview["local_document_count"]),
                "snapshot_count": int(az_overview["snapshot_count"]),
                "policy_number": az_contract.get("policy_number"),
                "guaranteed_maturity_value_eur": az_values.get("guaranteed_maturity_value_eur"),
                "possible_maturity_value_eur": az_values.get("possible_maturity_value_eur"),
                "surrender_value_eur": az_values.get("surrender_value_eur"),
                "as_of_date": az_values.get("as_of_date"),
                "needs_review_count": 0,
                "by_category": {},
                "settlements": {},
                "contracts": {},
                "contract_info": {},
            },
            {
                "id": "rentenversicherung-bfa",
                "name": "Rentenversicherung (BfA)",
                "insurance_type": "lebensversicherung",
                "insurance_type_label": "Lebens- & Rentenversicherung",
                "implemented": True,
                "status_label": "Aktiv",
                "source_root": rv_overview["source_root"],
                "source_exists": rv_overview["source_exists"],
                "last_updated": rv_overview["last_updated"],
                "age_hours": rv_overview["age_hours"],
                "is_stale": rv_overview["is_stale"],
                "freshness_status": rv_overview["freshness_status"],
                "document_count": int(rv_overview["local_document_count"]),
                "snapshot_count": int(rv_overview["snapshot_count"]),
                "insurance_number": rv_contract.get("insurance_number"),
                "current_pension_entitlement_eur": rv_values.get("current_pension_entitlement_eur"),
                "projected_pension_eur": rv_values.get("projected_pension_eur"),
                "full_disability_pension_eur": rv_values.get("full_disability_pension_eur"),
                "earnings_points": rv_values.get("earnings_points"),
                "regular_retirement_date": rv_values.get("regular_retirement_date"),
                "as_of_date": rv_values.get("as_of_date"),
                "needs_review_count": 0,
                "by_category": {},
                "settlements": {},
                "contracts": {},
                "contract_info": {},
            },
            _planned(
                "landwirtschaftliche-bg",
                "Landwirtschaftliche Berufsgenossenschaft",
                "lebensversicherung",
                "Lebens- & Rentenversicherung",
                "Landwirtschaftliche Berufsgenossenschaft",
            ),
            _planned(
                "bvv",
                "BVV Bankenversicherungsverein",
                "lebensversicherung",
                "Lebens- & Rentenversicherung",
                "BVV Bankenversicherungsverein",
            ),
        ]
        return {
            "count": len(providers),
            "providers": providers,
        }

    def resolve_insurance_target_dir(self, provider: str = "universa", target_category: str | None = None) -> Path:
        """Resolve (and create) the target subfolder inside the provider's configured source_root."""
        cfg = self.get_ins_config(provider)
        root = Path(str(cfg["source_root"])).expanduser().resolve()
        submap = {
            "abrechnung": "Abrechnungen",
            "vertragsdokument": "Vertragsdokumente",
        }
        subfolder = submap.get((target_category or "").strip().lower(), "Posteingang")
        target_dir = (root / subfolder).resolve()
        if not target_dir.is_relative_to(root):
            raise CoreBridgeError("Ungültiger Zielordner für Versicherungs-Import")
        target_dir.mkdir(parents=True, exist_ok=True)
        return target_dir

    def save_insurance_file(
        self,
        *,
        provider: str = "universa",
        target_category: str | None = None,
        filename: str,
        raw_bytes: bytes,
    ) -> Path:
        """Save a newly imported/uploaded insurance file without ever overwriting existing files."""
        base = Path(filename).name
        safe = re.sub(r"[^A-Za-z0-9ÄÖÜäöüß._ -]", "_", base).strip()
        if not safe or safe in (".", ".."):
            stamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
            safe = f"universa_dokument_{stamp}.pdf"
        if "." not in safe:
            safe = f"{safe}.pdf"

        target_dir = self.resolve_insurance_target_dir(provider, target_category)
        stem = Path(safe).stem
        suffix = Path(safe).suffix
        candidate = (target_dir / safe).resolve()
        counter = 2
        while candidate.exists():
            candidate = (target_dir / f"{stem}_{counter}{suffix}").resolve()
            counter += 1
        if not candidate.is_relative_to(target_dir):
            raise CoreBridgeError("Ungültiger Dateiname für Versicherungs-Upload")
        candidate.write_bytes(raw_bytes)
        return candidate

    # --- Index Client (Scanner-Ablage) ---

    def idx_config(self) -> dict[str, Any]:
        """Return Index Client configuration."""
        return self._call({"command": "IDX_CONFIG"})

    def idx_config_save(self, updates: dict[str, Any]) -> dict[str, Any]:
        """Save Index Client configuration updates."""
        return self._call({"command": "IDX_CONFIG_SAVE", "config": updates})

    def idx_folders(self, max_depth: int | None = None) -> dict[str, Any]:
        """Scan multi-level target folders under target_root."""
        payload: dict[str, Any] = {"command": "IDX_FOLDERS"}
        if max_depth is not None:
            payload["max_depth"] = max_depth
        return self._call(payload)

    def idx_folder_create(self, relpath: str) -> dict[str, Any]:
        """Safely create a new multi-level subfolder under target_root."""
        return self._call({"command": "IDX_FOLDER_CREATE", "relpath": relpath})

    def idx_inbox(self) -> dict[str, Any]:
        """List pending scan PDFs in scan_root."""
        return self._call({"command": "IDX_INBOX"})

    def idx_analyze(self, filename: str) -> dict[str, Any]:
        """Analyze a single scan PDF (text, dates, rule + similarity proposals)."""
        return self._call({"command": "IDX_ANALYZE", "filename": filename})

    def idx_execute(self, payload: dict[str, Any]) -> dict[str, Any]:
        """Move/rename scan PDF, persist single JSON, and optionally auto-rescan domains."""
        res = self._call({"command": "IDX_EXECUTE", **payload})
        rescan = res.get("rescan_domain")
        rescan_result = None
        if rescan == "aerzte":
            try:
                rescan_result = self.scan_docs()
            except CoreBridgeError:
                rescan_result = {"ok": False}
        elif rescan == "versicherungen":
            try:
                rescan_result = self.scan_ins(provider="universa")
            except CoreBridgeError:
                rescan_result = {"ok": False}
        res["rescan_result"] = rescan_result
        return res

    def idx_delete(self, filename: str) -> dict[str, Any]:
        """Move a scan PDF into trash_dir."""
        return self._call({"command": "IDX_DELETE", "filename": filename})

    def idx_undo(self, index_id: str) -> dict[str, Any]:
        """Undo an indexing or delete operation and restore PDF to scan_root."""
        return self._call({"command": "IDX_UNDO", "index_id": index_id})

    def idx_history(
        self,
        *,
        status: str | None = None,
        folder: str | None = None,
        query: str | None = None,
        limit: int = 200,
        offset: int = 0,
    ) -> dict[str, Any]:
        """Query individual document JSON history records."""
        return self._call({
            "command": "IDX_HISTORY",
            "status": status,
            "folder": folder,
            "query": query,
            "limit": limit,
            "offset": offset,
        })

    def idx_history_get(self, index_id: str) -> dict[str, Any]:
        """Return a single history record by index_id."""
        return self._call({"command": "IDX_HISTORY_GET", "index_id": index_id})

    def idx_rules_list(self) -> dict[str, Any]:
        """List all Index Client rules."""
        return self._call({"command": "IDX_RULES_LIST"})

    def idx_rule_save(self, rule: dict[str, Any]) -> dict[str, Any]:
        """Create or update an Index Client rule."""
        return self._call({"command": "IDX_RULE_SAVE", "rule": rule})

    def idx_rule_delete(self, rule_id: str) -> dict[str, Any]:
        """Delete an Index Client rule."""
        return self._call({"command": "IDX_RULE_DELETE", "rule_id": rule_id})

    def idx_rule_test(self, text: str, doc_date: str | None = None) -> dict[str, Any]:
        """Test arbitrary text against all enabled rules."""
        return self._call({"command": "IDX_RULE_TEST", "text": text, "doc_date": doc_date})
