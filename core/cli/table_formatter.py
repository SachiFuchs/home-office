"""Human-readable text and table formatting for CLI command results."""

from __future__ import annotations

import logging
from typing import Any

logger = logging.getLogger(__name__)


class TableFormatter:
    """Formats JSON responses from home_office_core for terminal display."""

    def format_etl_result(self, data: dict[str, Any]) -> str:
        """Format an ETL result summary."""
        mode = " (DRY-RUN)" if data.get("dry_run") else ""
        lines = [
            f"ETL {str(data.get('source', '')).upper()}{mode}",
            f"  Datei:            {data.get('input_file')}",
            f"  Zeilen gesamt:    {data.get('total_rows', 0)}",
            f"  Neu importiert:   {data.get('inserted', 0)}",
            f"  Duplikate:        {data.get('skipped_duplicate', 0)}",
            f"  Vorgemerkt skip:  {data.get('skipped_pending', 0)}",
            f"  Gesamt im Store:  {data.get('total_in_store', 0)}",
        ]
        for warning in data.get("warnings", []):
            lines.append(f"  [Hinweis] {warning}")
        return "\n".join(lines)

    def format_validate_result(self, data: dict[str, Any]) -> str:
        """Format a VALIDATE result."""
        status = "OK" if data.get("ok") else "FEHLER"
        counts = data.get("counts", {})
        lines = [
            f"Validierung: {status}",
            (
                f"  Konten: {counts.get('accounts', 0)} | "
                f"Transaktionen: {counts.get('transactions', 0)} "
                f"(gebucht: {counts.get('booked', 0)}, vorgemerkt: {counts.get('pending', 0)})"
            ),
        ]
        for err in data.get("errors", []):
            lines.append(f"  [ERROR] {err.get('where')}: {err.get('message')}")
        for warn in data.get("warnings", []):
            lines.append(f"  [WARN]  {warn.get('where')}: {warn.get('message')}")
        return "\n".join(lines)

    def format_transactions(self, data: dict[str, Any]) -> str:
        """Format a TRANSACTIONS query result as an aligned text table."""
        txns = data.get("transactions", [])
        header = f"Transaktionen: {data.get('count', 0)} von {data.get('total', 0)}"
        if not txns:
            return f"{header}\n  (keine Einträge)"

        rows = []
        for txn in txns:
            cp_name = str((txn.get("counterparty") or {}).get("name") or "")
            purpose = str(txn.get("purpose") or "")
            label = cp_name or purpose
            rows.append([
                str(txn.get("booking_date", "")),
                str(txn.get("source", "")),
                f"{float(txn.get('amount', 0.0)):>10.2f} {txn.get('currency', '')}",
                self._truncate(str(txn.get("booking_type", "")), 22),
                self._truncate(label, 42),
            ])
        table = self._render_table(
            ["Datum", "Quelle", "Betrag", "Art", "Empfänger / Zweck"],
            rows,
        )
        return f"{header}\n{table}"

    def format_stats(self, data: dict[str, Any]) -> str:
        """Format a STATS aggregation result."""
        lines = [
            (
                f"Statistik gesamt: {data.get('total_count', 0)} Buchungen "
                f"({data.get('first_date') or '-'} bis {data.get('last_date') or '-'})"
            )
        ]
        for cur, values in (data.get("by_currency") or {}).items():
            lines.append(
                f"  {cur}: Einnahmen {values['income_total']:>10.2f} | "
                f"Ausgaben {values['expense_total']:>10.2f} | "
                f"Saldo {values['net_total']:>10.2f}"
            )
        accounts = data.get("accounts") or []
        if accounts:
            lines.append("")
            rows = []
            for acc in accounts:
                cur_summary = ", ".join(
                    f"{cur} {vals['net_total']:+.2f}"
                    for cur, vals in (acc.get("by_currency") or {}).items()
                )
                rows.append([
                    str(acc.get("account_id", "")),
                    str(acc.get("institution", "")),
                    str(acc.get("count", 0)),
                    f"{acc.get('first_date') or '-'}..{acc.get('last_date') or '-'}",
                    cur_summary,
                ])
            lines.append(
                self._render_table(["Konto-ID", "Institut", "Anz.", "Zeitraum", "Saldo"], rows)
            )
        return "\n".join(lines)

    def format_accounts(self, data: dict[str, Any]) -> str:
        """Format an ACCOUNTS list result."""
        accounts = data.get("accounts", [])
        header = f"Konten: {data.get('count', 0)}"
        if not accounts:
            return f"{header}\n  (keine Konten registriert)"
        rows = [
            [
                str(acc.get("id", "")),
                str(acc.get("institution", "")),
                str(acc.get("account_type", "")),
                str(acc.get("iban") or acc.get("account_number") or "-"),
                str(acc.get("name", "")),
            ]
            for acc in accounts
        ]
        return f"{header}\n" + self._render_table(
            ["ID", "Institut", "Typ", "IBAN / Nr.", "Name"],
            rows,
        )

    @staticmethod
    def _truncate(text: str, max_len: int) -> str:
        """Truncate a string with an ellipsis if it exceeds max_len."""
        if len(text) <= max_len:
            return text
        return text[: max_len - 1] + "…"

    @staticmethod
    def _render_table(headers: list[str], rows: list[list[str]]) -> str:
        """Render a plain-text aligned table."""
        widths = [len(col) for col in headers]
        for row in rows:
            for idx, cell in enumerate(row):
                widths[idx] = max(widths[idx], len(cell))
        fmt = "  ".join(f"{{:<{width}}}" for width in widths)
        lines = [fmt.format(*headers), "  ".join("-" * width for width in widths)]
        lines.extend(fmt.format(*row) for row in rows)
        return "\n".join(lines)
