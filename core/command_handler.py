"""Thread-safe unified JSON command dispatcher for Home-Office core (Banking + Aerzte)."""

from __future__ import annotations

import json
import logging
import threading
from pathlib import Path
from typing import Any

from core.aerzte.document_query import DocumentQuery
from core.aerzte.document_scanner import DocumentScanner
from core.aerzte.document_stats import DocumentStats
from core.aerzte.document_store import DocumentStore
from core.aerzte.document_validator import DocumentValidator
from core.banking.account_store import AccountStore
from core.banking.bank_stats import BankStats
from core.banking.bank_validator import BankValidator
from core.banking.sskm_etl import SskmEtl
from core.banking.transaction_query import TransactionQuery
from core.banking.transaction_store import TransactionStore
from core.constants import ALLOWED_DOCUMENT_EXTENSIONS, resolve_home_dir

logger = logging.getLogger(__name__)


class CommandHandler:
    """Dispatches JSON commands to the Banking and Aerzte/Documents core services."""

    def __init__(self, home_dir: Path | None = None) -> None:
        """Initialize a command handler bound to an optional home directory."""
        self._home_override = home_dir
        self._lock = threading.Lock()
        self._txn_query = TransactionQuery()
        self._bank_stats = BankStats()
        self._doc_query = DocumentQuery()
        self._doc_stats = DocumentStats()

    def handle(self, command_json: str) -> str:
        """Execute a JSON command and return the UTF-8 JSON response string."""
        try:
            request = json.loads(command_json)
        except json.JSONDecodeError as exc:
            return self._dump({"error": f"Ungültiges JSON: {exc}"})

        if not isinstance(request, dict):
            return self._dump({"error": "Anfrage muss ein JSON-Objekt sein"})

        command = request.get("command")
        if not isinstance(command, str) or not command.strip():
            return self._dump({"error": "Feld 'command' fehlt"})

        try:
            with self._lock:
                response = self._dispatch(command.strip().upper(), request)
            return self._dump(response)
        except (FileNotFoundError, TypeError, ValueError) as exc:
            logger.debug("Command %s failed with user error: %s", command, exc)
            return self._dump({"error": str(exc)})
        except Exception as exc:
            logger.exception("Unexpected error executing command %s", command)
            return self._dump({"error": f"Interner Fehler: {exc}"})

    def _dispatch(self, command: str, request: dict[str, Any]) -> dict[str, Any]:
        """Route a validated command name to Banking or Aerzte handlers."""
        home_dir = resolve_home_dir(self._home_override)
        if command == "ETL_SSKM":
            return self._run_etl_sskm(home_dir, request)
        if command == "VALIDATE":
            return self._run_validate(home_dir)
        if command == "TRANSACTIONS":
            return self._run_transactions(home_dir, request)
        if command == "STATS":
            return self._run_stats(home_dir, request)
        if command == "ACCOUNTS":
            accounts = AccountStore(home_dir).load()
            return {"count": len(accounts), "accounts": accounts}
        if command == "ACCOUNT_SAVE":
            return self._run_account_save(home_dir, request)
        if command.startswith("DOCS_"):
            return self._dispatch_docs(command, home_dir, request)
        raise ValueError(f"Unbekanntes Kommando: {command}")

    def _dispatch_docs(self, command: str, home_dir: Path, request: dict[str, Any]) -> dict[str, Any]:
        """Route Aerzte/Documents commands."""
        store = DocumentStore(home_dir)
        if command == "DOCS_CONFIG":
            cfg = store.load_config()
            cfg["allowed_extensions"] = sorted(ALLOWED_DOCUMENT_EXTENSIONS)
            return cfg
        if command == "DOCS_CONFIG_SAVE":
            src = request.get("source_root")
            if not isinstance(src, str):
                raise ValueError("Feld 'source_root' fehlt oder ist kein String")
            return store.save_config(src)
        if command == "DOCS_SCAN":
            src = request.get("source_root")
            if src is not None and not isinstance(src, str):
                raise ValueError("'source_root' muss ein String sein")
            return DocumentScanner(home_dir).scan(
                source_root=src,
                dry_run=bool(request.get("dry_run", False)),
            )
        if command == "DOCS_LIST":
            return self._run_docs_list(store, request)
        if command == "DOCS_GET":
            doc_id = request.get("doc_id")
            if not isinstance(doc_id, str) or not doc_id.strip():
                raise ValueError("Feld 'doc_id' fehlt")
            doc = store.get(doc_id.strip())
            if doc is None:
                raise FileNotFoundError(f"Dokument nicht gefunden: {doc_id}")
            return {"ok": True, "document": doc, "file_exists": Path(str(doc.get("source_path") or "")).is_file()}
        if command == "DOCS_SAVE":
            doc_id = request.get("doc_id")
            if not isinstance(doc_id, str) or not doc_id.strip():
                raise ValueError("Feld 'doc_id' fehlt")
            updated = store.update(doc_id.strip(), request)
            return {"ok": True, "document": updated}
        if command == "DOCS_STATS":
            return self._doc_stats.compute(store.load())
        raise ValueError(f"Unbekanntes Kommando: {command}")

    def _run_validate(self, home_dir: Path) -> dict[str, Any]:
        """Validate both Banking (data/banken/) and Aerzte (data/aerzte/) stores."""
        bank = BankValidator(home_dir).validate()
        docs = DocumentValidator(home_dir).validate()
        errors = [*bank["errors"], *docs["errors"]]
        warnings = [*bank["warnings"], *docs["warnings"]]
        counts = {**bank["counts"], **docs["counts"]}
        return {"ok": len(errors) == 0, "errors": errors, "warnings": warnings, "counts": counts}

    def _run_etl_sskm(self, home_dir: Path, request: dict[str, Any]) -> dict[str, Any]:
        """Execute ETL_SSKM with validated parameters."""
        input_path = request.get("input_path")
        if input_path is not None and not isinstance(input_path, str):
            raise ValueError("'input_path' muss ein String sein")
        return SskmEtl(home_dir).run(
            input_path=input_path,
            include_pending=bool(request.get("include_pending", False)),
            dry_run=bool(request.get("dry_run", False)),
        )

    def _run_transactions(self, home_dir: Path, request: dict[str, Any]) -> dict[str, Any]:
        """Execute TRANSACTIONS query."""
        txns = TransactionStore(home_dir).load()
        return self._txn_query.execute(
            txns,
            source=request.get("source"),
            account_id=request.get("account_id"),
            date_from=request.get("date_from"),
            date_to=request.get("date_to"),
            query=request.get("query"),
            min_amount=request.get("min_amount"),
            max_amount=request.get("max_amount"),
            limit=int(request.get("limit", 50)),
            offset=int(request.get("offset", 0)),
        )

    def _run_stats(self, home_dir: Path, request: dict[str, Any]) -> dict[str, Any]:
        """Execute banking STATS aggregation."""
        txns = TransactionStore(home_dir).load()
        accounts = AccountStore(home_dir).load()
        return self._bank_stats.compute(
            txns,
            accounts,
            source=request.get("source"),
            account_id=request.get("account_id"),
            date_from=request.get("date_from"),
            date_to=request.get("date_to"),
        )

    def _run_account_save(self, home_dir: Path, request: dict[str, Any]) -> dict[str, Any]:
        """Execute ACCOUNT_SAVE upsert."""
        account_payload = request.get("account")
        if not isinstance(account_payload, dict):
            raise TypeError("Feld 'account' fehlt oder ist kein Objekt")
        saved, created = AccountStore(home_dir).upsert(account_payload)
        return {"ok": True, "created": created, "account": saved}

    def _run_docs_list(self, store: DocumentStore, request: dict[str, Any]) -> dict[str, Any]:
        """Execute DOCS_LIST query."""
        raw_review = request.get("needs_review")
        needs_review = bool(raw_review) if raw_review is not None else None
        return self._doc_query.execute(
            store.load(),
            doc_type=request.get("doc_type"),
            payment_status=request.get("payment_status"),
            needs_review=needs_review,
            date_from=request.get("date_from"),
            date_to=request.get("date_to"),
            query=request.get("query"),
            limit=int(request.get("limit", 200)),
            offset=int(request.get("offset", 0)),
        )

    @staticmethod
    def _dump(payload: dict[str, Any]) -> str:
        """Serialize a response dict to UTF-8 JSON."""
        return json.dumps(payload, ensure_ascii=False)


_DEFAULT_HANDLER = CommandHandler()


def handle(command_json: str) -> str:
    """Module-level JSON command entry point for Home-Office core."""
    return _DEFAULT_HANDLER.handle(command_json)
