"""Aerzte / medical documents domain package (read-only links, data/aerzte/ metadata)."""

from __future__ import annotations

from core.aerzte.document_query import DocumentQuery
from core.aerzte.document_scanner import DocumentScanner
from core.aerzte.document_stats import DocumentStats
from core.aerzte.document_store import DocumentStore
from core.aerzte.document_validator import DocumentValidator

__all__ = [
    "DocumentQuery",
    "DocumentScanner",
    "DocumentStats",
    "DocumentStore",
    "DocumentValidator",
]
