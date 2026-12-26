"""Constants, patterns and defaults for the unified Home-Office core."""

from __future__ import annotations

import os
import re
from pathlib import Path

SCHEMA_VERSION: int = 1
ENV_HOME_VAR: str = "HOME_OFFICE_HOME"
ENV_DOCS_ROOT_VAR: str = "HEALTH_DOCS_ROOT"
ENV_INSURANCE_ROOT_VAR: str = "INSURANCE_DOCS_ROOT"

# Banking paths
BANKING_SUBDIR: Path = Path("data") / "banken"
ACCOUNTS_FILENAME: str = "accounts.json"
TRANSACTIONS_FILENAME: str = "transactions.jsonl"
BANK_SYNC_META_FILENAME: str = "sync_meta.json"
STALE_WARNING_HOURS: int = 24
SSKM_EXPORT_SCRIPT: Path = Path("scripts") / "sskm_export.py"
SSKM_DEFAULT_GLOB: str = "sskm_umsaetze_*.csv"
DKB_EXPORT_SCRIPT: Path = Path("scripts") / "dkb_export.py"
DKB_DEFAULT_GLOB: str = "dkb_umsaetze_*.csv"
DKB_PSD2_CONFIG_FILENAME: str = "dkb_psd2.json"
DKB_PSD2_DEFAULT_PEM_FILENAME: str = "enable_banking.pem"
ENABLE_BANKING_CONFIG_FILENAME: str = "enable_banking.json"
ENABLE_BANKING_DEFAULT_PEM_FILENAME: str = "enable_banking.pem"

# Aerzte / Documents paths
AERZTE_SUBDIR: Path = Path("data") / "aerzte"
DOCS_CONFIG_FILENAME: str = "config.json"
DOCUMENTS_FILENAME: str = "documents.jsonl"
DEFAULT_AERZTE_SOURCE_ROOT: str = r"D:\Users\Sachindra\Documents\Aerzte"

# Versicherungen paths & defaults
VERSICHERUNGEN_SUBDIR: Path = Path("data") / "versicherungen"
DEFAULT_INSURANCE_PROVIDER: str = "universa"
DEFAULT_UNIVERSA_NAME: str = "uniVersa"
DEFAULT_UNIVERSA_TYPE: str = "krankenversicherung"
DEFAULT_UNIVERSA_SOURCE_ROOT: str = r"D:\Users\Sachindra\Documents\Versicherungen\uniVersa"

# Index Client paths & defaults
INDEX_CLIENT_SUBDIR: Path = Path("data") / "index_client"
INDEX_DOCS_SUBDIR: str = "documents"
INDEX_CONFIG_FILENAME: str = "config.json"
INDEX_RULES_FILENAME: str = "rules.json"
INDEX_CATALOG_FILENAME: str = "catalog.json"
DEFAULT_SCAN_ROOT: str = r"D:\Users\Sachindra\Documents\Scan"
DEFAULT_TARGET_ROOT: str = r"D:\Users\Sachindra\Documents"
DEFAULT_SCAN_BACKUP_DIR: str = r"D:\Users\Sachindra\Documents\Scan\done"
DEFAULT_SCAN_TRASH_DIR: str = r"D:\Users\Sachindra\Documents\Scan\deleted"
DEFAULT_INDEX_MAX_DEPTH: int = 4
DEFAULT_INDEX_EXCLUDED_FOLDERS: tuple[str, ...] = (
    "Scan",
    "Scanned Documents",
    "Adobe",
    "Bluetooth",
    "Captura",
    "CeWe Fotobuch",
    "Develop",
    "Digital Microscope",
    "Downloads",
    "Favorites",
    "Fax",
    "Meine Datenquellen",
    "Meine PSP-Dateien",
    "Microcapture_Photo",
    "Microcapture_Video",
    "My Digital Editions",
    "My PageManager",
    "OneMediaHub",
    "OneNote-Notizbücher",
    "PicWish",
    "Plustek",
    "Python Scripts",
    "Soundaufnahmen",
    "Templates",
    "Vorlagen",
    "WebCam Media",
    "WindowsPowerShell",
    "Zoom",
    "cache",
)

# Regex patterns
ACCOUNT_ID_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
TRANSACTION_ID_PATTERN: re.Pattern[str] = re.compile(r"^txn_[0-9a-f]{16}$")
DOCUMENT_ID_PATTERN: re.Pattern[str] = re.compile(r"^doc_[0-9a-f]{16}$")
INSURANCE_DOC_ID_PATTERN: re.Pattern[str] = re.compile(r"^ins_[0-9a-f]{16}$")
INDEX_ID_PATTERN: re.Pattern[str] = re.compile(r"^idx_[0-9a-f]{16}$")
PROVIDER_ID_PATTERN: re.Pattern[str] = re.compile(r"^[a-z0-9]+(-[a-z0-9]+)*$")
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

VALID_BILLING_STATUSES: frozenset[str] = frozenset({
    "not_submitted",
    "submitted",
    "reimbursed",
    "partial",
    "rejected",
    "not_applicable",
})

VALID_PAYMENT_INTERVALS: frozenset[str] = frozenset({
    "monthly",
    "quarterly",
    "semiannual",
    "annual",
})

AERZTE_NAV_GROUPS: dict[str, tuple[str, ...]] = {
    "rechnungen": ("invoice",),
    "rezepte": ("prescription",),
    "befunde": ("report", "lab_result"),
    "sonst": ("other", "certificate", "insurance_letter", "unset"),
}

VALID_INSURANCE_CATEGORIES: frozenset[str] = frozenset({
    "abrechnung",
    "vertragsdokument",
})

VALID_SETTLEMENT_STATUSES: frozenset[str] = frozenset({
    "unknown",
    "open",
    "reimbursed",
    "partial",
    "deductible",
    "rejected",
})

VALID_CONTRACT_SUBTYPES: frozenset[str] = frozenset({
    "beitragsanpassung",
    "police",
    "nachtrag",
    "steuerbescheinigung",
    "sonstiges",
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

IGNORED_SCAN_DIRS: frozenset[str] = frozenset({
    ".json",
    ".git",
    "__pycache__",
    "viewer",
    "java",
    "jre",
    "thumbs",
    "oem",
})
IGNORED_SCAN_FILES: frozenset[str] = frozenset({
    "desktop.ini",
    "thumbs.db",
    ".ds_store",
    "readme.txt",
    "license.txt",
    "thirdpartylicensereadme.txt",
    "shortdoc_de.pdf",
    "shortdoc_en.pdf",
})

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

DKB_REQUIRED_COLUMNS: tuple[str, ...] = (
    "Buchungsdatum",
    "Wertstellung",
    "Status",
    "Zahlungspflichtige*r",
    "Zahlungsempfänger*in",
    "Verwendungszweck",
    "Umsatztyp",
    "IBAN",
    "Betrag (€)",
    "Gläubiger-ID",
    "Mandatsreferenz",
    "Kundenreferenz",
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


def resolve_default_universa_root() -> str:
    """Resolve the default read-only source folder for uniVersa insurance documents."""
    env_val = os.environ.get(ENV_INSURANCE_ROOT_VAR, "").strip()
    if env_val:
        return env_val
    return DEFAULT_UNIVERSA_SOURCE_ROOT
