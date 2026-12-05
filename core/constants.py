"""Constants, patterns and defaults for the unified Home-Office core."""

from __future__ import annotations

import os
import re
from pathlib import Path

SCHEMA_VERSION: int = 1
ENV_HOME_VAR: str = "HOME_OFFICE_HOME"
ENV_DOCS_ROOT_VAR: str = "HEALTH_DOCS_ROOT"

# Banking paths
BANKING_SUBDIR: Path = Path("data") / "banken"
ACCOUNTS_FILENAME: str = "accounts.json"
TRANSACTIONS_FILENAME: str = "transactions.jsonl"
SSKM_EXPORT_SCRIPT: Path = Path("scripts") / "sskm_export.py"
SSKM_DEFAULT_GLOB: str = "sskm_umsaetze_*.csv"

# Aerzte / Documents paths
AERZTE_SUBDIR: Path = Path("data") / "aerzte"
DOCS_CONFIG_FILENAME: str = "config.json"
DOCUMENTS_FILENAME: str = "documents.jsonl"
DEFAULT_AERZTE_SOURCE_ROOT: str = r"D:\Users\Sachindra\Documents\Aerzte"

# Regex patterns
ACCOUNT_ID_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TRANSACTION_ID_PATTERN: re.Pattern[str] = re.compile(r"^txn_[0-9a-f]{16}$")
DOCUMENT_ID_PATTERN: re.Pattern[str] = re.compile(r"^doc_[0-9a-f]{16}$")
CURRENCY_PATTERN: re.Pattern[str] = re.compile(r"^[A-Z]{3}$")
ISO_DATE_PATTERN: re.Pattern[str] = re.compile(r"^\d{4}-\d{2}-\d{2}$")

VALID_ACCOUNT_TYPES: frozenset[str] = frozenset({
    "checking",
    "savings",
    "credit_card",
    "payment_service",
})

VALID_TRANSACTION_STATUSES: frozenset[str] = frozenset({
    "booked",
    "pending",
})

VALID_DOC_TYPES: frozenset[str] = frozenset({
    "invoice",
    "lab_result",
    "report",
    "prescription",
    "insurance_letter",
    "certificate",
    "other",
})

VALID_DATE_PRECISIONS: frozenset[str] = frozenset({
    "day",
    "month",
    "year",
    "unknown",
})

VALID_PAYMENT_STATUSES: frozenset[str] = frozenset({
    "unknown",
    "open",
    "paid",
})

ALLOWED_DOCUMENT_EXTENSIONS: frozenset[str] = frozenset({
    ".pdf",
    ".png",
    ".jpg",
    ".jpeg",
    ".tif",
    ".tiff",
    ".doc",
    ".docx",
    ".txt",
})

IGNORED_SCAN_DIRS: frozenset[str] = frozenset({".json", ".git", "__pycache__"})
IGNORED_SCAN_FILES: frozenset[str] = frozenset({"desktop.ini", "thumbs.db", ".ds_store"})

INSTITUTION_DEFAULT_ACCOUNT_TYPE: dict[str, str] = {
    "sskm": "checking",
    "dkb": "checking",
    "adac": "credit_card",
    "paypal": "payment_service",
}

SSKM_REQUIRED_COLUMNS: tuple[str, ...] = (
    "Auftragskonto",
    "Buchungstag",
    "Valutadatum",
    "Buchungstext",
    "Verwendungszweck",
    "Beguenstigter/Zahlungspflichtiger",
    "Kontonummer/IBAN",
    "BIC (SWIFT-Code)",
    "Betrag",
    "Waehrung",
    "Info",
)

TRANSACTION_REQUIRED_FIELDS: tuple[str, ...] = (
    "schema_version",
    "transaction_id",
    "source",
    "account_id",
    "booking_date",
    "value_date",
    "amount",
    "currency",
    "status",
    "booking_type",
    "counterparty",
    "purpose",
    "references",
    "category",
    "import_meta",
    "raw",
)


def resolve_home_dir(override: Path | None = None) -> Path:
    """Resolve the active HOME_OFFICE_HOME directory."""
    if override is not None:
        return override.expanduser().resolve()
    env_value = os.environ.get(ENV_HOME_VAR)
    if env_value:
        return Path(env_value).expanduser().resolve()
    return Path(__file__).resolve().parent.parent


def resolve_default_aerzte_root() -> str:
    """Resolve the default read-only source folder for Aerzte documents."""
    env_val = os.environ.get(ENV_DOCS_ROOT_VAR, "").strip()
    if env_val:
        return env_val
    return DEFAULT_AERZTE_SOURCE_ROOT
