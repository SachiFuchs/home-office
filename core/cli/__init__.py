"""CLI subpackage for the unified Home-Office core."""

from __future__ import annotations

from core.cli.cli_app import CliApp, main
from core.cli.table_formatter import TableFormatter

__all__ = ["CliApp", "TableFormatter", "main"]
