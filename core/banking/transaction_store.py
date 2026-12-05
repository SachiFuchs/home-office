"""Persistent JSONL store for normalized multi-bank transactions."""

from __future__ import annotations

import json
import logging
import os
import tempfile
from pathlib import Path
from typing import Any

from core.constants import BANKING_SUBDIR, TRANSACTIONS_FILENAME

logger = logging.getLogger(__name__)


class TransactionStore:
    """Manages reading, sorting and atomic persistence of transactions.jsonl."""

    def __init__(self, home_dir: Path) -> None:
        """Initialize the transaction store for a given project root.

        Args:
            home_dir: Resolved HOME_OFFICE_HOME directory.
        """
        self._path = home_dir / BANKING_SUBDIR / TRANSACTIONS_FILENAME

    @property
    def path(self) -> Path:
        """Return the absolute path to transactions.jsonl."""
        return self._path

    def load(self) -> list[dict[str, Any]]:
        """Load all transactions from transactions.jsonl.

        Returns:
            List of transaction dicts (empty list if file does not yet exist).

        Raises:
            ValueError: If any line is not a valid JSON object.
        """
        if not self._path.exists():
            logger.debug("Transaction file does not exist yet: %s", self._path)
            return []
        transactions: list[dict[str, Any]] = []
        raw_text = self._path.read_text(encoding="utf-8")
        for line_no, raw_line in enumerate(raw_text.splitlines(), start=1):
            stripped = raw_line.strip()
            if not stripped:
                continue
            try:
                item = json.loads(stripped)
            except json.JSONDecodeError as exc:
                raise ValueError(
                    f"Ungültiges JSON in {self._path.name} Zeile {line_no}: {exc}"
                ) from exc
            if not isinstance(item, dict):
                raise TypeError(
                    f"Ungültiger Eintrag in {self._path.name} Zeile {line_no}: Objekt erwartet"
                )
            transactions.append(item)
        logger.debug("Loaded %d transactions from %s", len(transactions), self._path)
        return transactions

    def save_all(self, transactions: list[dict[str, Any]]) -> None:
        """Sort deterministically and write all transactions atomically as JSONL.

        Args:
            transactions: List of normalized transaction dicts.
        """
        self._path.parent.mkdir(parents=True, exist_ok=True)
        sorted_items = sorted(
            transactions,
            key=lambda item: (
                str(item.get("booking_date", "")),
                str(item.get("transaction_id", "")),
            ),
        )
        lines = [
            json.dumps(item, ensure_ascii=False, separators=(",", ":"))
            for item in sorted_items
        ]
        content = ("\n".join(lines) + "\n") if lines else ""
        self._atomic_write(content)
        logger.info("Saved %d transactions to %s", len(sorted_items), self._path)

    def _atomic_write(self, content: str) -> None:
        """Write JSONL content atomically via a temporary file in the same folder."""
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self._path.parent),
            prefix=".transactions_",
            suffix=".tmp",
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as handle:
                handle.write(content)
            os.replace(tmp_name, self._path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
