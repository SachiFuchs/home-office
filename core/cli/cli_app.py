"""Command-line interface for the unified Home-Office core."""

from __future__ import annotations

import argparse
import json
import logging
import subprocess
import sys
from pathlib import Path
from typing import Any

from core.cli.table_formatter import TableFormatter
from core.command_handler import CommandHandler
from core.constants import (
    DKB_EXPORT_SCRIPT,
    SSKM_EXPORT_SCRIPT,
    VALID_ACCOUNT_TYPES,
    resolve_home_dir,
)

logger = logging.getLogger(__name__)


class CliApp:
    """Parses CLI arguments, delegates to CommandHandler and prints results."""

    def __init__(self) -> None:
        """Initialize CLI formatter."""
        self._formatter = TableFormatter()

    def run(self, argv: list[str] | None = None) -> int:
        """Execute the CLI and return exit code 0 (ok) or 1 (error)."""
        parser = self._build_parser()
        args = parser.parse_args(argv)
        home_dir = resolve_home_dir(getattr(args, "home", None))
        json_output = bool(getattr(args, "json", False))
        handler = CommandHandler(home_dir=home_dir)

        if args.command == "etl-sskm" and args.fetch:
            exit_code = self._run_export_fetch(home_dir, SSKM_EXPORT_SCRIPT, "SSKM")
            if exit_code != 0:
                return exit_code
        if args.command == "etl-dkb" and args.fetch:
            exit_code = self._run_export_fetch(home_dir, DKB_EXPORT_SCRIPT, "DKB")
            if exit_code != 0:
                return exit_code

        payload = self._build_command_payload(args)
        response = json.loads(handler.handle(json.dumps(payload, ensure_ascii=False)))

        if json_output:
            print(json.dumps(response, indent=2, ensure_ascii=False))
            return 1 if "error" in response or response.get("ok") is False else 0

        if "error" in response:
            print(f"Fehler: {response['error']}", file=sys.stderr)
            return 1

        self._print_formatted(args.command, response)
        return 1 if response.get("ok") is False else 0

    def _build_parser(self) -> argparse.ArgumentParser:
        """Construct the top-level argparse parser with Banking & Aerzte subcommands."""
        common = argparse.ArgumentParser(add_help=False)
        common.add_argument("--home", type=Path, default=argparse.SUPPRESS, help="HOME_OFFICE_HOME überschreiben")
        common.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="Roh-JSON ausgeben")

        parser = argparse.ArgumentParser(
            prog="home-office",
            description="Home-Office Core CLI (Banken + Ärzte/Dokumente)",
            parents=[common],
        )
        sub = parser.add_subparsers(dest="command", required=True)
        self._add_banking_subparsers(sub, common)
        self._add_docs_subparsers(sub, common)
        self._add_ins_subparsers(sub, common)
        return parser

    @staticmethod
    def _add_banking_subparsers(sub: Any, common: argparse.ArgumentParser) -> None:
        """Register banking CLI subcommands."""
        p_etl = sub.add_parser("etl-sskm", parents=[common], help="SSKM CAMT-V8 CSV importieren")
        p_etl.add_argument("--input", dest="input_path", default=None)
        p_etl.add_argument("--fetch", action="store_true", help="Vorab scripts/sskm_export.py starten")
        p_etl.add_argument("--include-pending", action="store_true")
        p_etl.add_argument("--dry-run", action="store_true")

        p_dkb = sub.add_parser("etl-dkb", parents=[common], help="DKB CSV-Umsätze importieren")
        p_dkb.add_argument("--input", dest="input_path", default=None)
        p_dkb.add_argument("--fetch", action="store_true", help="Vorab scripts/dkb_export.py starten")
        p_dkb.add_argument("--include-pending", action="store_true")
        p_dkb.add_argument("--dry-run", action="store_true")

        sub.add_parser("validate", parents=[common], help="Daten in data/banken/ & data/aerzte/ prüfen")

        p_list = sub.add_parser("list", parents=[common], help="Transaktionen filtern und anzeigen")
        p_list.add_argument("--source", default=None)
        p_list.add_argument("--account", dest="account_id", default=None)
        p_list.add_argument("--from", dest="date_from", default=None)
        p_list.add_argument("--to", dest="date_to", default=None)
        p_list.add_argument("--query", default=None)
        p_list.add_argument("--min-amount", type=float, default=None)
        p_list.add_argument("--max-amount", type=float, default=None)
        p_list.add_argument("--limit", type=int, default=50)
        p_list.add_argument("--offset", type=int, default=0)

        p_stats = sub.add_parser("stats", parents=[common], help="Bank-Statistiken pro Konto & gesamt")
        p_stats.add_argument("--source", default=None)
        p_stats.add_argument("--account", dest="account_id", default=None)
        p_stats.add_argument("--from", dest="date_from", default=None)
        p_stats.add_argument("--to", dest="date_to", default=None)

        sub.add_parser("accounts", parents=[common], help="Registrierte Konten anzeigen")

        p_save = sub.add_parser("account-save", parents=[common], help="Konto anlegen/aktualisieren")
        p_save.add_argument("--id", required=True)
        p_save.add_argument("--name", required=True)
        p_save.add_argument("--institution", required=True)
        p_save.add_argument("--type", dest="account_type", required=True, choices=sorted(VALID_ACCOUNT_TYPES))
        p_save.add_argument("--iban", default=None)
        p_save.add_argument("--account-number", default=None)
        p_save.add_argument("--currency", default="EUR")

    @staticmethod
    def _add_docs_subparsers(sub: Any, common: argparse.ArgumentParser) -> None:
        """Register Aerzte/Documents CLI subcommands."""
        sub.add_parser("docs-config", parents=[common], help="Konfigurierten Ärzte-Quellordner anzeigen")
        p_scan = sub.add_parser("docs-scan", parents=[common], help="Ärzte-Ordner read-only scannen")
        p_scan.add_argument("--source", dest="source_root", default=None)
        p_scan.add_argument("--dry-run", action="store_true")
        p_scan.add_argument("--reparse", action="store_true", help="Bestehende Arztrechnungen deterministisch neu auslesen")

        p_dlist = sub.add_parser("docs-list", parents=[common], help="Ärzte-Dokumente filtern und anzeigen")
        p_dlist.add_argument("--type", dest="doc_type", default=None)
        p_dlist.add_argument("--status", dest="payment_status", default=None)
        p_dlist.add_argument("--query", default=None)
        p_dlist.add_argument("--needs-review", action="store_true", default=None)

        sub.add_parser("docs-stats", parents=[common], help="Ärzte-Dokumente & Rechnungs-Statistik")

    @staticmethod
    def _add_ins_subparsers(sub: Any, common: argparse.ArgumentParser) -> None:
        """Register Versicherungen CLI subcommands."""
        p_icfg = sub.add_parser("ins-config", parents=[common], help="Versicherungs-Quellordner anzeigen")
        p_icfg.add_argument("--provider", default="universa")
        p_iscan = sub.add_parser("ins-scan", parents=[common], help="Versicherungs-Ordner read-only scannen")
        p_iscan.add_argument("--provider", default="universa")
        p_iscan.add_argument("--source", dest="source_root", default=None)
        p_iscan.add_argument("--dry-run", action="store_true")
        p_iscan.add_argument("--reparse", action="store_true", help="Bestehende uniVersa-Abrechnungen deterministisch neu auslesen")
        p_ilist = sub.add_parser("ins-list", parents=[common], help="Versicherungs-Dokumente filtern")
        p_ilist.add_argument("--provider", default="universa")
        p_ilist.add_argument("--category", default=None)
        p_ilist.add_argument("--status", default=None)
        p_ilist.add_argument("--query", default=None)
        p_ilist.add_argument("--needs-review", action="store_true", default=None)
        p_istats = sub.add_parser("ins-stats", parents=[common], help="Versicherungs-Statistik")
        p_istats.add_argument("--provider", default="universa")

    @staticmethod
    def _build_command_payload(args: argparse.Namespace) -> dict[str, Any]:
        """Translate parsed argparse arguments into a core JSON command dict."""
        cmd = args.command
        if cmd == "etl-sskm":
            return {"command": "ETL_SSKM", "input_path": args.input_path, "include_pending": args.include_pending, "dry_run": args.dry_run}
        if cmd == "etl-dkb":
            return {"command": "ETL_DKB", "input_path": args.input_path, "include_pending": args.include_pending, "dry_run": args.dry_run}
        if cmd == "validate":
            return {"command": "VALIDATE"}
        if cmd == "list":
            return {
                "command": "TRANSACTIONS", "source": args.source, "account_id": args.account_id,
                "date_from": args.date_from, "date_to": args.date_to, "query": args.query,
                "min_amount": args.min_amount, "max_amount": args.max_amount,
                "limit": args.limit, "offset": args.offset,
            }
        if cmd == "stats":
            return {"command": "STATS", "source": args.source, "account_id": args.account_id, "date_from": args.date_from, "date_to": args.date_to}
        if cmd == "accounts":
            return {"command": "ACCOUNTS"}
        if cmd == "account-save":
            return {
                "command": "ACCOUNT_SAVE",
                "account": {
                    "id": args.id, "name": args.name, "institution": args.institution,
                    "account_type": args.account_type, "iban": args.iban,
                    "account_number": args.account_number, "currency": args.currency,
                },
            }
        if cmd == "docs-config":
            return {"command": "DOCS_CONFIG"}
        if cmd == "docs-scan":
            return {"command": "DOCS_SCAN", "source_root": args.source_root, "dry_run": args.dry_run, "reparse": args.reparse}
        if cmd == "docs-list":
            return {"command": "DOCS_LIST", "doc_type": args.doc_type, "payment_status": args.payment_status, "query": args.query, "needs_review": args.needs_review}
        if cmd == "docs-stats":
            return {"command": "DOCS_STATS"}
        if cmd == "ins-config":
            return {"command": "INS_CONFIG", "provider": args.provider}
        if cmd == "ins-scan":
            return {
                "command": "INS_SCAN", "provider": args.provider, "source_root": args.source_root,
                "dry_run": args.dry_run, "reparse": args.reparse,
            }
        if cmd == "ins-list":
            return {
                "command": "INS_LIST", "provider": args.provider, "category": args.category,
                "status": args.status, "query": args.query, "needs_review": args.needs_review,
            }
        if cmd == "ins-stats":
            return {"command": "INS_STATS", "provider": args.provider}
        raise ValueError(f"Unbekannter Subcommand: {cmd}")

    def _print_formatted(self, command: str, response: dict[str, Any]) -> None:
        """Print a human-readable response for the given CLI subcommand."""
        if command in ("etl-sskm", "etl-dkb"):
            print(self._formatter.format_etl_result(response))
        elif command == "validate":
            print(self._formatter.format_validate_result(response))
        elif command == "list":
            print(self._formatter.format_transactions(response))
        elif command == "stats":
            print(self._formatter.format_stats(response))
        elif command == "accounts":
            print(self._formatter.format_accounts(response))
        elif command == "account-save":
            action = "angelegt" if response.get("created") else "aktualisiert"
            acc = response.get("account", {})
            print(f"Konto {action}: {acc.get('id')} ({acc.get('name')})")
        else:
            print(json.dumps(response, indent=2, ensure_ascii=False))

    def _run_export_fetch(self, home_dir: Path, script_rel: Path, label: str) -> int:
        """Invoke a bank export script as a subprocess to download a fresh CSV."""
        script_path = home_dir / script_rel
        if not script_path.exists():
            print(f"Fehler: Export-Skript nicht gefunden: {script_path}", file=sys.stderr)
            return 1
        logger.info("Running %s export script: %s", label, script_path)
        result = subprocess.run([sys.executable, str(script_path)], check=False)
        if result.returncode != 0:
            print(
                f"Fehler: {label}-Export fehlgeschlagen (Exit-Code {result.returncode})",
                file=sys.stderr,
            )
        return result.returncode


def main(argv: list[str] | None = None) -> int:
    """CLI entry point for Home-Office core."""
    return CliApp().run(argv)
