---
name: home-office-core
description: Home-Office Core. Unified banking & finance ETL plus read-only medical/document metadata management (Aerzte). Stores normalized banking data in data/banken/ and medical document metadata in data/aerzte/ (linking original documents read-only without ever modifying them), exposed through a unified JSON command interface and CLI.
usage: home-office-core
arguments: []
examples:
  - home-office-core
---

# Home-Office core – unified banking & medical documents core

> **This is a non-code program.** This prompt *is* the program: the agent reads it and does the work with its tools.
> This file contains **no source code** and **no model data** – only the description and the instructions for creating the code.
> Code is allowed **only** for the items in the **Exception list**. The agent generates that code from the
> specification, stores it in the **code folder** (`core\` of the project), and reuses it – it is never written into this prompt.

## Documentation

| | |
|---|---|
| **Purpose** | Unified core for personal Home-Office data: (1) Banking & finance ETL (`ETL_SSKM`), multi-bank storage, validation, queries & statistics; (2) Medical/document metadata management (`Aerzte`) with strictly read-only links to original files on disk; (3) Insurance document metadata management (`Versicherungen`, multi-provider, initial `universa` Krankenversicherung) for Abrechnungen and Vertragsdokumente (Beitrag). |
| **Data** | Outside this prompt under `data\`:<br>• `data\banken\accounts.json` & `data\banken\transactions.jsonl` (banking)<br>• `data\aerzte\config.json` & `data\aerzte\documents.jsonl` (medical/document metadata)<br>• `data\versicherungen\config.json` & `data\versicherungen\documents.jsonl` (insurance metadata)<br>Raw CSV exports (`data\sskm_umsaetze_YYYY-MM-DD.csv`) and original document folders (e.g. `D:\Users\Sachindra\Documents\Aerzte`, `D:\Users\Sachindra\Documents\Versicherungen\uniVersa`) are **strictly read-only** during scans and are never modified, renamed, or polluted with sidecar files. |
| **Naming** | Keys, ids, folder names, enums and commands in English; human-readable messages and labels in German. Account ids kebab-case `^[a-z0-9]+(-[a-z0-9]+)*$`. Transaction ids `^txn_[0-9a-f]{16}$`. Document ids `^doc_[0-9a-f]{16}$`. Insurance document ids `^ins_[0-9a-f]{16}$`. |
| **References** | Transactions reference accounts via `account_id`. Documents reference original files via read-only `source_path` (absolute path) and `source_relpath`, and may optionally reference a bank booking via `invoice.transaction_id`. |
| **Interface** | One function `handle(command_json: str) -> str` – JSON command in, JSON answer out – plus CLI (`python -m core <subcommand>`). No HTTP, no web server. |
| **Used by** | CLI (`core.cli`), tests, and unified web UI (`web\`). |
| **Tools** | Shell (PowerShell), file `write`, Python 3 (standard library; optional `pymupdf` only for reading PDF header metadata during `DOCS_SCAN`). |
| **Limitations** | Banking v1 implements `ETL_SSKM` (SSKM CAMT V8 CSV). Browser download (`scripts\sskm_export.py`) stays outside the core and is only invoked as an optional subprocess by the CLI `--fetch` flag. |

## Exception list (code allowed)
| # | Item | Why code is needed | Created from | Code file |
|---|---|---|---|---|
| 1 | Unified Home-Office core package | CLI, tests and unified web UI call it unattended | **Core specification** | `core\` (Python package) |

- Anything not in this list is done with tools, not with new code.

## Code folder
- Location: `<folder of this prompt>\core\` – single unified package (no separate `code\` folder); the hash goes to `core\.hash\home_office_core.sha256`.
- Package `core\` plus `.hash\home_office_core.sha256` = SHA-256 of the **Core specification** section (from its `## ` heading up to the next `## ` heading or end of file, UTF-8, line endings normalized to `\n`).
- Reuse when the hash matches; regenerate when the file or hash is missing or the hash differs. The cache may be deleted at any time.
- Changing **data** files never changes the hash – the module reads the data at runtime.

## Hard rules
- Code files for the core live exclusively in `core\`. Never write code or data into this prompt.
- Never write hash files into the project root. The code hash lives in `core\.hash\home_office_core.sha256`.
- `HOME_OFFICE_HOME` points to the project root (default: parent directory of `core\` if unset).
- At runtime the core package **reads** `<HOME_OFFICE_HOME>\data\banken\*`, `<HOME_OFFICE_HOME>\data\aerzte\*`, `<HOME_OFFICE_HOME>\data\versicherungen\*`, source CSV files under `<HOME_OFFICE_HOME>\data\`, and configured document source folders (strictly read-only).
- At runtime the core package **writes only** inside `<HOME_OFFICE_HOME>\data\banken\` (`accounts.json`, `transactions.jsonl`), `<HOME_OFFICE_HOME>\data\aerzte\` (`config.json`, `documents.jsonl`), and `<HOME_OFFICE_HOME>\data\versicherungen\` (`config.json`, `documents.jsonl`) – always atomically via temp file + `os.replace`, UTF-8, `ensure_ascii=False`, final newline. It **never** modifies, renames, moves, or creates sidecar files inside original document folders or raw export files.
- The core package starts no servers and makes no network requests. Only the CLI `--fetch` option may invoke `<HOME_OFFICE_HOME>\scripts\sskm_export.py` as a subprocess.

## Step 1 – Check the cache
```powershell
$md = Get-Content -Raw '<this prompt>'; $spec = [regex]::Match($md, '(?s)\n## Core specification.*?(?=\n## |\z)').Value -replace "`r`n","`n"; $sha = [Security.Cryptography.SHA256]::Create(); $h = [BitConverter]::ToString($sha.ComputeHash([Text.Encoding]::UTF8.GetBytes($spec))).Replace('-','').ToLower(); $f = "$(Split-Path '<this prompt>')\core\__init__.py"; $hf = "$(Split-Path '<this prompt>')\core\.hash\home_office_core.sha256"; if ((Test-Path $f) -and (Test-Path $hf) -and ((Get-Content $hf).Trim() -eq $h)) { "cache=hit $h" } else { "cache=miss $h" }
```
- `cache=hit`: run the smoke test of Step 2.4 only if asked, then report. `cache=miss`: Step 2.

## Step 2 – Create the code (only on cache miss)
1. Generate the package `core\` fulfilling **every** point of the **Core specification** (including **Code structure**) – nothing more.
2. Write the package to `<folder of this prompt>\core\` (create folders if missing).
3. `python -m compileall -q core`; on error fix and retry (max 3), then stop and report. Check the size limits of **Code structure** (every file ≤ 256 lines, every function/method ≤ 80 lines).
4. Run the smoke test (`python scripts\smoke_home_office_core.py`) in an isolated temp `HOME_OFFICE_HOME` using a copy of `data\sskm_umsaetze_2026-12-18.csv` and a temp read-only document folder:
   - Banking checks: `ETL_SSKM` dry-run, first run, idempotent second run, `include_pending=True`, `VALIDATE`, `STATS`, `TRANSACTIONS`, `ACCOUNT_SAVE`, error cases.
   - Aerzte/Documents checks: `DOCS_CONFIG_SAVE`, `DOCS_SCAN` (verifying original folder has zero new/modified files), `DOCS_LIST`, `DOCS_GET`, `DOCS_SAVE`, `DOCS_STATS`, `VALIDATE`.
5. Write the hash from Step 1 to `core\.hash\home_office_core.sha256` (create `.hash` if missing).

## Step 3 – Report
```
Home-Office core: cache=<hit|regenerated>  package=<folder of this prompt>\core  smoke=<OK|skipped>  validate=<ok|n errors>
```

## Core specification
Exception #1. Python 3 package `core`, structured as in **Code structure** (end of this section). Entry point `handle(command_json: str) -> str`, importable directly as `import core` from the project root. Thread-safe (one lock around store reads/writes). Monetary sums computed with `decimal.Decimal` and returned as floats rounded to 2 decimals.

**Commands** – request `{"command": <name>, ...}`; answer JSON; errors → `{"error": <text>}` (invalid JSON, unknown command, missing or invalid argument).

| Command | Request | Answer |
|---|---|---|
| `ETL_SSKM` | `{input_path?: str, include_pending?: bool, dry_run?: bool}` | `{ok, source: "sskm", input_file, dry_run, total_rows, inserted, skipped_duplicate, skipped_pending, total_in_store, auto_created_accounts, warnings}` |
| `VALIDATE` | `{}` | `{ok, errors: [{where, message}], warnings: [{where, message}], counts: {accounts, transactions, booked, pending, documents, open_invoices, insurance_documents, insurance_needs_review}}` |
| `TRANSACTIONS` | `{source?, account_id?, date_from?, date_to?, query?, min_amount?, max_amount?, limit?, offset?}` | `{total, count, transactions: [...]}` |
| `STATS` | `{source?, account_id?, date_from?, date_to?}` | `{total_count, first_date, last_date, by_currency: {<cur>: {count, income_total, expense_total, net_total}}, accounts: [{account_id, name, institution, account_type, count, first_date, last_date, by_currency}]}` |
| `ACCOUNTS` | `{}` | `{count, accounts: [...]}` |
| `ACCOUNT_SAVE` | `{account: {id, name, institution, account_type, iban?, account_number?, currency?}}` | `{ok, created, account}` |
| `DOCS_CONFIG` | `{}` | `{source_root, exists, allowed_extensions}` |
| `DOCS_CONFIG_SAVE` | `{source_root: str}` | `{ok, source_root, exists}` |
| `DOCS_SCAN` | `{source_root?: str, dry_run?: bool, reparse?: bool}` | `{ok, source_root, dry_run, reparse, scanned_files, inserted, updated, reparsed, unchanged, missing_on_disk, total_in_store, warnings}` |
| `DOCS_LIST` | `{doc_type?, payment_status?, needs_review?, query?, date_from?, date_to?, limit?, offset?}` | `{total, count, needs_review_count, open_invoices_count, open_invoices_total, by_type: {...}, documents: [...]}` |
| `DOCS_GET` | `{doc_id: str}` | `{ok, document: {...}, file_exists: bool}` |
| `DOCS_SAVE` | `{doc_id: str, doc_type?, doc_subtype?, doc_date?, date_precision?, title?, issuer?, recipient?, needs_review?, notes?, invoice?}` | `{ok, document: {...}}` |
| `DOCS_STATS` | `{}` | `{total_count, needs_review_count, by_type: {...}, invoices: {count, open_count, paid_count, open_total, paid_total, total_amount, currency}}` |
| `INS_CONFIG` | `{provider?: str}` | `{provider, name, insurance_type, source_root, exists, providers: {...}, allowed_extensions}` |
| `INS_CONFIG_SAVE` | `{provider?: str, source_root: str, name?: str, insurance_type?: str}` | `{ok, provider, name, insurance_type, source_root, exists}` |
| `INS_SCAN` | `{provider?: str, source_root?: str, dry_run?: bool, reparse?: bool}` | `{ok, provider, source_root, dry_run, reparse, scanned_files, inserted, updated, reparsed, unchanged, missing_on_disk, total_in_store, last_scan_at, warnings}` |
| `INS_LIST` | `{provider?, category?, status?, needs_review?, query?, date_from?, date_to?, limit?, offset?}` | `{total, count, needs_review_count, by_category: {...}, summary: {...}, documents: [...]}` |
| `INS_GET` | `{doc_id: str}` | `{ok, document: {...}, file_exists: bool}` |
| `INS_SAVE` | `{doc_id: str, category?, doc_subtype?, doc_date?, date_precision?, title?, needs_review?, notes?, settlement?, contract?}` | `{ok, document: {...}}` |
| `INS_STATS` | `{provider?: str}` | `{total_count, needs_review_count, by_category: {...}, settlements: {...}, contracts: {...}, by_provider: {...}}` |

---

### Domain 1: Banking (`<HOME_OFFICE_HOME>\data\banken\`)

- **`accounts.json`**:
  `{"schema_version": 1, "accounts": [{id, name, institution, account_type, iban, account_number, currency, auto_created}]}`
  - `id`: kebab-case `^[a-z0-9]+(-[a-z0-9]+)*$`, unique.
  - `institution`: lowercase identifier (`sskm`, `dkb`, `adac`, `paypal`, …).
  - `account_type`: one of `checking`, `savings`, `credit_card`, `payment_service`.
  - `iban`: normalized uppercase string without spaces or `null`.
  - `account_number`: string or `null`.
  - `currency`: 3-letter uppercase ISO-4217 code (default `"EUR"`).
  - `auto_created`: boolean (`true` when auto-registered by an ETL, `false` once saved/edited via `ACCOUNT_SAVE`).
  - Lookup priority during ETL: match by `(institution, iban)` if IBAN is present, else `(institution, account_number)`. If not found, auto-register a new account with id `<institution>-<normalized_iban_or_number_lower>`, name `<INSTITUTION_UPPER> Konto (<masked>)`, default `account_type` (`checking` for `sskm`/`dkb`, `credit_card` for `adac`, `payment_service` for `paypal`), `auto_created: true`, and emit a German warning in the ETL result.
- **`transactions.jsonl`**:
  - UTF-8, one compact JSON object per line (`ensure_ascii=False`), sorted deterministically by `(booking_date, transaction_id)`.
  - Each record has schema version `1`:
    ```json
    {
      "schema_version": 1,
      "transaction_id": "txn_<16-hex>",
      "source": "sskm",
      "account_id": "<account.id>",
      "booking_date": "YYYY-MM-DD",
      "value_date": "YYYY-MM-DD or null",
      "amount": -12.34,
      "currency": "EUR",
      "status": "booked",
      "booking_type": "KARTENZAHLUNG",
      "counterparty": {"name": "...", "iban": null, "bic": null},
      "purpose": "...",
      "references": {"end_to_end": null, "mandate_id": null, "creditor_id": null, "batch_ref": null},
      "category": null,
      "import_meta": {"imported_at": "ISO-8601", "source_file": "...", "source_sha256": "..."},
      "raw": {}
    }
    ```
- **Deterministic `transaction_id` (`TransactionFingerprint`)**:
  - `"txn_" + sha256(canonical_string).hexdigest()[:16]` joining with `"\x1f"`:
    `[source, canonical_account_key, booking_date, value_date or "", str(amount_cents), currency, counterparty_name, counterparty_iban or "", purpose, booking_type, end_to_end or "", str(occurrence_index)]`.
  - `canonical_account_key` is normalized IBAN (or account number); `amount_cents` is `int((Decimal(amount) * 100).to_integral_value())`; `occurrence_index` starts at `0` per duplicate base key within the same source file.
- **`ETL_SSKM`**:
  - Input resolution: explicit `input_path` (relative to `HOME_OFFICE_HOME`) or newest `sskm_umsaetze_*.csv` in `<HOME_OFFICE_HOME>\data\`.
  - Encoding `utf-8-sig` fallback `cp1252`, delimiter `;`, required SSKM CAMT V8 columns.
  - German dates (`DD.MM.YY` / `DD.MM.YYYY` → ISO), German amounts (`1.234,56` → `Decimal`), `Info` `"Umsatz vorgemerkt"` → `status="pending"` else `"booked"`.
  - Skip `pending` unless `include_pending=True`, match/auto-create account, deduplicate by `transaction_id`, respect `dry_run`.
- **`TRANSACTIONS` & `STATS`**:
  - `TRANSACTIONS`: filter by `source`, `account_id`, `date_from`, `date_to`, `min_amount`, `max_amount`, `query`; sorted `(booking_date, transaction_id)` descending; `offset` (0), `limit` (50, `<= 0` = all).
  - `STATS`: `Decimal`-accurate sums per currency globally and per `account_id`.

---

### Domain 2: Medical & Documents / Ärzte (`<HOME_OFFICE_HOME>\data\aerzte\`)

- **Strict Read-Only Source Principle**:
  - Original document files under `source_root` (default `D:\Users\Sachindra\Documents\Aerzte`, overrideable via `HEALTH_DOCS_ROOT` env var or `data\aerzte\config.json`) are **never modified, moved, renamed, or accompanied by sidecar files**.
  - All metadata lives exclusively in `<HOME_OFFICE_HOME>\data\aerzte\`.
- **`config.json`**:
  `{"schema_version": 1, "source_root": "D:\\Users\\Sachindra\\Documents\\Aerzte"}`
- **`documents.jsonl`**:
  - UTF-8, one compact JSON object per line (`ensure_ascii=False`), sorted deterministically by `(doc_date or "", doc_id)`.
  - Allowed document extensions: `.pdf`, `.png`, `.jpg`, `.jpeg`, `.tif`, `.tiff`, `.doc`, `.docx`, `.txt` (ignores hidden folders, `.json`, `.git`, `__pycache__`, archives, `desktop.ini`, `thumbs.db`).
  - Allowed `doc_type` values: `invoice`, `lab_result`, `report`, `prescription`, `insurance_letter`, `certificate`, `other` (or `null` when unclassified).
  - Each record has schema version `1`:
    ```json
    {
      "schema_version": 1,
      "doc_id": "doc_<16-hex>",
      "source_path": "D:\\Users\\Sachindra\\Documents\\Aerzte\\...",
      "source_relpath": "2026/rechnung.pdf",
      "filename": "rechnung.pdf",
      "file_size": 123456,
      "file_extension": ".pdf",
      "file_created_at": "ISO-8601",
      "file_modified_at": "ISO-8601",
      "doc_type": "invoice",
      "doc_subtype": null,
      "doc_date": "YYYY-MM-DD",
      "date_precision": "day",
      "title": "...",
      "issuer": {"name": "Dr. Muster", "specialty": null, "address": null, "iban": null, "bic": null, "bank_name": null, "account_holder": null, "billing_service": null},
      "recipient": null,
      "needs_review": false,
      "notes": null,
      "invoice": {
        "format_version": "medical_invoice_v1",
        "invoice_number": null,
        "patient_number": null,
        "customer_number": null,
        "invoice_date": null,
        "due_date": null,
        "treatment_date_from": null,
        "treatment_date_to": null,
        "amount_total": null,
        "subtotal_honorarium": null,
        "material_costs": null,
        "positions_sum": null,
        "currency": "EUR",
        "payment_status": "unknown",
        "is_reminder": false,
        "is_copy": false,
        "diagnosis": null,
        "diagnoses": [],
        "ordered_by": null,
        "positions": [],
        "reconciled": null,
        "rule_flags": [],
        "transaction_id": null
      },
      "imported_at": "ISO-8601",
      "updated_at": "ISO-8601"
    }
    ```
- **Deterministic `doc_id` (`DocumentScanner`)**:
  - `"doc_" + sha256(file_bytes).hexdigest()[:16]` for files ≤ 50 MB; stat-based fallback (`f"{relpath}|{file_size}|{mtime_ns}"`) above 50 MB.
- **`DOCS_SCAN`, `DocumentClassifier`, `MedicalInvoiceParser` & `MedicalInvoiceRules`**:
  - Walks `source_root` read-only. For each allowed file:
    - Computes `doc_id`, OS timestamps, and (if `.pdf` and `pymupdf` is available) reads PDF header metadata and classifies `doc_type` deterministically (`DocumentClassifier`).
    - For medical invoice PDFs (`doc_type == "invoice"`), deterministically extracts doctor identity/address/bank details (`MedicalIssuerExtractor`), patient/invoice numbers, dates, diagnoses, and GOÄ/GOZ line-item positions (`MedicalTableReader` + `MedicalInvoiceParser`), then applies zero-AI rules (`MedicalInvoiceRules`: Decimal position-to-total reconciliation, Mod-97 IBAN validation & OCR repair, elevated factor detection, reminder/copy/third-party-billing/OCR-missing flags, `needs_review` trigger, German title & notes).
    - If `doc_id` (or normalized `source_relpath`) already exists in `documents.jsonl`: preserves all user-edited metadata (`payment_status`, `billing_status`, `billing_reference`, `transaction_id`, manual notes) and only updates link fields unless `reparse: true` is passed to refresh deterministic parsed fields.
    - Counts existing records whose `source_path` no longer exists on disk (`missing_on_disk`) without deleting them.
- **`DOCS_LIST`, `DOCS_GET`, `DOCS_SAVE`, `DOCS_STATS`**:
  - `DOCS_LIST`: filters by `doc_type`, `payment_status` (`unknown`, `open`, `paid`), `needs_review`, `date_from`, `date_to`, `query` (case-insensitive substring match against `title`, `filename`, `source_relpath`, `issuer.name`, `notes`, `invoice.invoice_number`). Sorted `(doc_date or "", doc_id)` descending. Returns `total`, `count`, `needs_review_count`, `open_invoices_count`, `open_invoices_total`, `by_type`, `documents`.
  - `DOCS_GET`: returns single document by `doc_id` plus `file_exists` boolean.
  - `DOCS_SAVE`: validates and updates editable metadata fields (`doc_type`, `doc_subtype`, `doc_date`, `date_precision`, `title`, `issuer`, `recipient`, `needs_review`, `notes`, `invoice`) in `data\aerzte\documents.jsonl` atomically. Never touches `source_path`.
  - `DOCS_STATS`: `Decimal`-accurate counts by `doc_type` and invoice totals (`open_total`, `paid_total`, `total_amount`).

---

### Domain 3: Versicherungen (`<HOME_OFFICE_HOME>\data\versicherungen\`)

- **Multi-Provider & Read-Only Scan Principle**:
  - Original document files under a provider's `source_root` (default for `universa`: `D:\Users\Sachindra\Documents\Versicherungen\uniVersa`, overrideable via `INSURANCE_DOCS_ROOT` env var or `data\versicherungen\config.json`) are **strictly read-only during `INS_SCAN`** and never modified or polluted with sidecar files.
  - All metadata lives exclusively in `<HOME_OFFICE_HOME>\data\versicherungen\`.
- **`config.json`**:
  `{"schema_version": 1, "providers": {"universa": {"name": "uniVersa", "insurance_type": "krankenversicherung", "source_root": "D:\\Users\\Sachindra\\Documents\\Versicherungen\\uniVersa"}}}`
- **`documents.jsonl`**:
  - UTF-8, one compact JSON object per line (`ensure_ascii=False`), sorted deterministically by `(doc_date or "", doc_id)`.
  - Deterministic ID: `"ins_" + sha256(file_bytes).hexdigest()[:16]` (≤ 50 MB) or stat fallback.
  - Categories (`category`): `abrechnung`, `vertragsdokument` (or `null` when unclassified).
  - Subtypes (`doc_subtype`): `beitragsanpassung`, `police`, `nachtrag`, `steuerbescheinigung`, `sonstiges` (or `null`).
  - `settlement` object (for `abrechnung`): `{settlement_number, policy_number?, format_version?, submitted_amount, reimbursed_amount, tariff_benefit_amount?, own_share, deductible_amount?, offset_amount?, payout_amount?, payout_recipients?, currency, status, reconciled?, rule_flags?, annotations?, positions?, aerzte_doc_id, transaction_id}` with `status` in `unknown|open|reimbursed|partial|deductible|rejected`. Each `positions` item stores the 12 uniVersa 2026+ table columns (`receipt_number`, `insured_person`, `description`, `treatment_period`, `treatment_date_from`, `treatment_date_to`, `invoice_amount`, `tariff`, `invoice_share`, `corrected_amount`, `deferred_amount`, `reimbursable_amount`, `tariff_own_share`, `deductible_amount`, `reimbursed_amount`, `is_cancellation`, `is_continuation`, `annotations`, `rule_flags`).
  - `contract` object (for `vertragsdokument`): `{policy_number, tariff, effective_from, monthly_contribution, employer_subsidy, currency}`.
- **`INS_SCAN`, `InsuranceClassifier`, `UniversaSettlementParser` & `UniversaRules`**:
  - Walks the provider's `source_root` read-only. For uniVersa 2026+ Leistungsabrechnung PDFs (`Detaillierte Erläuterung zur Leistungsabrechnung`), deterministically parses all table positions, position/document annotations, payout recipients, BRE notices and offsets via PyMuPDF coordinates (`UniversaTableReader` + `UniversaSettlementParser`) and applies zero-AI business rules (`UniversaRules`: status, Decimal own-share, reconciliation check, rule flags, `needs_review` trigger, German summary notes). For other files, falls back to path/filename heuristics plus lightweight `pymupdf` text inspection (`needs_review: true`). Existing user edits and manual links (`aerzte_doc_id`, `transaction_id`) are preserved; optional `reparse: true` refreshes deterministic uniVersa 2026+ settlement fields.
- **`INS_LIST`, `INS_GET`, `INS_SAVE`, `INS_STATS`**:
  - `INS_LIST`: filters by `provider`, `category`, `status`, `needs_review`, `date_from`, `date_to`, `query`. Sorted newest-first. Returns summary aggregates (`by_category`, settlement sums, latest monthly/annual contribution).
  - `INS_GET`, `INS_SAVE`: read/update metadata atomically without touching `source_path`.
  - `INS_STATS`: `Decimal`-accurate settlement sums (`submitted_total`, `reimbursed_total`, `own_share_total`, `open_count`) and latest contract contribution (`latest_monthly_contribution`, `annual_contribution`, `latest_effective_from`, `latest_tariff`).

---

### Validation (`VALIDATE`)
- Validates `data\banken\accounts.json` and `data\banken\transactions.jsonl` (schema, unique IDs, valid ISO dates, amounts, currencies, status, account references, sort order).
- Validates `data\aerzte\documents.jsonl` (if present: valid JSON, `schema_version == 1`, valid `doc_id` pattern, unique `doc_id`, valid `doc_type` if set, valid ISO dates, numeric `invoice.amount_total` if set, valid `payment_status`, warning if `source_path` does not exist on disk).
- Validates `data\versicherungen\documents.jsonl` (if present: valid JSON, `schema_version == 1`, valid `ins_<16-hex>` pattern, unique `doc_id`, valid `category`/`status`/dates/amounts, warning if `source_path` does not exist on disk).
- `ok` is `len(errors) == 0`.

---

### CLI (`python -m core <subcommand>`)
- Global options: `--home <dir>`, `--json`.
- Banking subcommands: `etl-sskm`, `validate`, `list`, `stats`, `accounts`, `account-save`.
- Aerzte/Documents subcommands: `docs-config`, `docs-scan [--source PATH] [--dry-run] [--reparse]`, `docs-list [--type T] [--status S] [--query Q] [--needs-review]`, `docs-stats`.
- Versicherungen subcommands: `ins-config [--provider P]`, `ins-scan [--provider P] [--source PATH] [--dry-run] [--reparse]`, `ins-list [--provider P] [--category C] [--status S] [--query Q] [--needs-review]`, `ins-stats [--provider P]`.
- Exit code `0` on success, `1` on error.

---

### Code structure – Clean Code rules
- Classes wherever possible, **one class per module**, module named after the class in `snake_case`. Module-level code only for constants, `handle` / `main` entry points and package re-exports.
- Limits: every module ≤ 256 lines, every function / method ≤ 80 lines (including docstring).
- Every module has a module docstring and `logger = logging.getLogger(__name__)`; core library configures no handlers and prints nothing (only `CliApp` prints to `stdout`/`stderr`).
- Every class and public method has a docstring and complete type hints.
- Package layout:

| Folder | Modules (class) | Responsibility |
|---|---|---|
| `core\` | `__init__.py`, `__main__.py`, `constants.py`, `command_handler.py` (`CommandHandler`, plus `handle`) | patterns, fixed tables, package entry points and unified JSON command dispatch |
| `core\banking\` | `account_store.py` (`AccountStore`), `transaction_store.py` (`TransactionStore`), `transaction_fingerprint.py` (`TransactionFingerprint`), `sskm_csv_parser.py` (`SskmCsvParser`), `sskm_etl.py` (`SskmEtl`), `bank_validator.py` (`BankValidator`), `transaction_query.py` (`TransactionQuery`), `bank_stats.py` (`BankStats`) | banking storage, SSKM ETL, validation, queries and statistics (stdlib-only) |
| `core\aerzte\` | `document_store.py` (`DocumentStore`), `document_classifier.py` (`DocumentClassifier`), `document_scanner.py` (`DocumentScanner`), `document_query.py` (`DocumentQuery`), `document_stats.py` (`DocumentStats`), `document_validator.py` (`DocumentValidator`), `medical_text_normalizer.py` (`MedicalTextNormalizer`), `medical_table_reader.py` (`MedicalTableReader`), `medical_issuer_extractor.py` (`MedicalIssuerExtractor`), `medical_invoice_parser.py` (`MedicalInvoiceParser`), `medical_invoice_rules.py` (`MedicalInvoiceRules`) | read-only document scanning, deterministic Dokumenttyp classification, medical invoice parser & zero-AI rule engine, `data\aerzte\` JSONL/config storage, filtering, statistics and validation |
| `core\versicherungen\` | `insurance_store.py` (`InsuranceStore`), `insurance_classifier.py` (`InsuranceClassifier`), `insurance_scanner.py` (`InsuranceScanner`), `insurance_query.py` (`InsuranceQuery`), `insurance_stats.py` (`InsuranceStats`), `insurance_validator.py` (`InsuranceValidator`), `universa_table_reader.py` (`UniversaTableReader`), `universa_settlement_parser.py` (`UniversaSettlementParser`), `universa_rules.py` (`UniversaRules`) | multi-provider insurance read-only scanning, deterministic uniVersa 2026+ settlement parser & zero-AI rule engine, `data\versicherungen\` storage, queries, statistics and validation |
| `core\cli\` | `cli_app.py` (`CliApp`, plus `main`), `table_formatter.py` (`TableFormatter`) | `argparse` CLI, optional `--fetch` subprocess runner, human-readable table output |
