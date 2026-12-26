"""Unit and integration tests for the unified Home-Office core (Banking + Aerzte)."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from core.banking.sskm_csv_parser import SskmCsvParser
from core.cli.cli_app import CliApp
from core.command_handler import CommandHandler

CSV_HEADER = (
    '"Auftragskonto";"Buchungstag";"Valutadatum";"Buchungstext";"Verwendungszweck";'
    '"Glaeubiger ID";"Mandatsreferenz";"Kundenreferenz (End-to-End)";"Sammlerreferenz";'
    '"Lastschrift Ursprungsbetrag";"Auslagenersatz Ruecklastschrift";'
    '"Beguenstigter/Zahlungspflichtiger";"Kontonummer/IBAN";"BIC (SWIFT-Code)";'
    '"Betrag";"Waehrung";"Info"'
)


def _write_csv(path: Path, rows: list[str], encoding: str = "cp1252") -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    content = "\n".join([CSV_HEADER, *rows]) + "\n"
    path.write_bytes(content.encode(encoding))
    return path


def test_parser_handles_cp1252_german_numbers_and_dates(tmp_path: Path) -> None:
    """Verify cp1252 umlauts, thousands separator and 2-/4-digit German dates."""
    csv_path = _write_csv(
        tmp_path / "data" / "sskm_umsaetze_2026-12-18.csv",
        [
            (
                '"DE77 7015 0000 1006 7450 02";"18.12.26";"21.12.2026";"ÜBERWEISUNG";'
                '"Miete  Dezember";"";"";"";"";"";"";"Müller GmbH";"DE81300500000001078518";'
                '"WELADEDDXXX";"-1.234,56";"EUR";"Umsatz gebucht"'
            )
        ],
        encoding="cp1252",
    )
    rows, sha = SskmCsvParser().parse_file(csv_path)
    assert len(rows) == 1
    assert len(sha) == 64
    row = rows[0]
    assert row["account_iban"] == "DE77701500001006745002"
    assert row["booking_date"] == "2026-12-18"
    assert row["value_date"] == "2026-12-21"
    assert str(row["amount"]) == "-1234.56"
    assert row["counterparty_name"] == "Müller GmbH"
    assert row["purpose"] == "Miete Dezember"
    assert row["status"] == "booked"


def test_etl_preserves_two_identical_same_day_transactions_idempotently(tmp_path: Path) -> None:
    """Two identical bookings without E2E ref on the same day must both load and stay idempotent."""
    identical_row = (
        '"DE77701500001006745002";"15.12.26";"15.12.26";"KARTENZAHLUNG";"Bäcker";'
        '"";"";"";"";"";"";"Bäckerei Süd";"";"";"-4,50";"EUR";"Umsatz gebucht"'
    )
    _write_csv(tmp_path / "data" / "sskm_umsaetze_2026-12-18.csv", [identical_row, identical_row])

    handler = CommandHandler(home_dir=tmp_path)
    first = json.loads(handler.handle(json.dumps({"command": "ETL_SSKM"})))
    assert first["ok"] is True
    assert first["inserted"] == 2
    assert first["total_in_store"] == 2

    second = json.loads(handler.handle(json.dumps({"command": "ETL_SSKM"})))
    assert second["inserted"] == 0
    assert second["skipped_duplicate"] == 2
    assert second["total_in_store"] == 2


def test_etl_matches_renamed_account_by_iban(tmp_path: Path) -> None:
    """Renaming account_id in accounts.json must still match SSKM rows by IBAN."""
    handler = CommandHandler(home_dir=tmp_path)
    save_res = json.loads(
        handler.handle(
            json.dumps({
                "command": "ACCOUNT_SAVE",
                "account": {
                    "id": "sskm-giro",
                    "name": "Mein SSKM Giro",
                    "institution": "sskm",
                    "account_type": "checking",
                    "iban": "DE77701500001006745002",
                    "currency": "EUR",
                },
            })
        )
    )
    assert save_res["ok"] is True and save_res["created"] is True

    _write_csv(
        tmp_path / "data" / "sskm_umsaetze_2026-12-18.csv",
        [
            (
                '"DE77701500001006745002";"18.12.26";"18.12.26";"LOHN GEHALT";"Gehalt";'
                '"";"";"E2E-1";"";"";"";"Arbeitgeber AG";"";"";"2500,00";"EUR";"Umsatz gebucht"'
            )
        ],
    )
    etl_res = json.loads(handler.handle(json.dumps({"command": "ETL_SSKM"})))
    assert etl_res["auto_created_accounts"] == []
    assert etl_res["inserted"] == 1

    list_res = json.loads(handler.handle(json.dumps({"command": "TRANSACTIONS"})))
    assert list_res["transactions"][0]["account_id"] == "sskm-giro"


def test_aerzte_scan_stores_metadata_in_data_aerzte_and_keeps_source_readonly(tmp_path: Path) -> None:
    """DOCS_SCAN writes only to data/aerzte/ and never modifies or creates files in source_root."""
    source_dir = tmp_path / "external_aerzte"
    source_dir.mkdir()
    pdf_file = source_dir / "rechnung_zahnarzt.pdf"
    pdf_bytes = b"%PDF-1.4\n%fake-pdf-content\n"
    pdf_file.write_bytes(pdf_bytes)

    home_dir = tmp_path / "home"
    handler = CommandHandler(home_dir=home_dir)

    cfg = json.loads(handler.handle(json.dumps({"command": "DOCS_CONFIG_SAVE", "source_root": str(source_dir)})))
    assert cfg["ok"] is True and cfg["exists"] is True

    scan = json.loads(handler.handle(json.dumps({"command": "DOCS_SCAN"})))
    assert scan["ok"] is True
    assert scan["inserted"] == 1
    assert scan["total_in_store"] == 1

    # Strict read-only check on external folder
    assert list(source_dir.iterdir()) == [pdf_file]
    assert pdf_file.read_bytes() == pdf_bytes
    assert (home_dir / "data" / "aerzte" / "documents.jsonl").exists()

    # Save invoice metadata and verify idempotent rescan preserves user edits
    docs = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST"})))
    doc_id = docs["documents"][0]["doc_id"]
    assert docs["documents"][0]["source_path"] == str(pdf_file.resolve())

    saved = json.loads(
        handler.handle(
            json.dumps({
                "command": "DOCS_SAVE",
                "doc_id": doc_id,
                "doc_type": "invoice",
                "title": "Zahnarzt Rechnung 2026",
                "issuer": {"name": "Dr. Zahn", "specialty": "Zahnarzt"},
                "needs_review": False,
                "invoice": {"invoice_number": "RE-42", "amount_total": 149.95, "payment_status": "open"},
            })
        )
    )
    assert saved["ok"] is True
    assert saved["document"]["invoice"]["amount_total"] == 149.95

    rescan = json.loads(handler.handle(json.dumps({"command": "DOCS_SCAN"})))
    assert rescan["inserted"] == 0 and rescan["unchanged"] == 1

    got = json.loads(handler.handle(json.dumps({"command": "DOCS_GET", "doc_id": doc_id})))
    assert got["file_exists"] is True
    assert got["document"]["title"] == "Zahnarzt Rechnung 2026"
    assert got["document"]["invoice"]["invoice_number"] == "RE-42"

    stats = json.loads(handler.handle(json.dumps({"command": "DOCS_STATS"})))
    assert stats["invoices"]["open_count"] == 1
    assert stats["invoices"]["open_total"] == 149.95

    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True
    assert val["counts"]["documents"] == 1
    assert val["counts"]["open_invoices"] == 1


def test_cli_end_to_end_commands(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    """Verify CLI subcommands for Banking and Aerzte."""
    _write_csv(
        tmp_path / "data" / "sskm_umsaetze_2026-12-18.csv",
        [
            (
                '"DE77701500001006745002";"18.12.26";"18.12.26";"LOHN GEHALT";"Gehalt";'
                '"";"";"E2E-1";"";"";"";"BMW AG";"";"";"5000,00";"EUR";"Umsatz gebucht"'
            ),
            (
                '"DE77701500001006745002";"17.12.26";"17.12.26";"KARTENZAHLUNG";"Einkauf";'
                '"";"";"E2E-2";"";"";"";"EDEKA";"";"";"-50,25";"EUR";"Umsatz gebucht"'
            ),
            (
                '"DE77701500001006745002";"18.12.26";"21.12.26";"LASTSCHRIFT";"Abo";'
                '"";"";"E2E-3";"";"";"";"IONOS";"";"";"-10,00";"EUR";"Umsatz vorgemerkt"'
            ),
        ],
    )
    cli = CliApp()
    assert cli.run(["--home", str(tmp_path), "etl-sskm"]) == 0
    out_etl = capsys.readouterr().out
    assert "Neu importiert:   2" in out_etl
    assert "Vorgemerkt skip:  1" in out_etl

    assert cli.run(["--home", str(tmp_path), "validate"]) == 0
    assert "Validierung: OK" in capsys.readouterr().out

    assert cli.run(["--home", str(tmp_path), "stats", "--json"]) == 0
    stats_payload = json.loads(capsys.readouterr().out)
    assert stats_payload["by_currency"]["EUR"]["income_total"] == 5000.0
    assert stats_payload["by_currency"]["EUR"]["expense_total"] == -50.25
    assert stats_payload["by_currency"]["EUR"]["net_total"] == 4949.75

    assert cli.run(["--home", str(tmp_path), "list", "--query", "EDEKA"]) == 0
    assert "EDEKA" in capsys.readouterr().out

    assert cli.run(["--home", str(tmp_path), "accounts"]) == 0
    assert "sskm-de77701500001006745002" in capsys.readouterr().out


def test_versicherungen_scan_classify_save_stats_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """Verify uniVersa insurance scan, pre-classification, settlement/contract updates, and CLI."""
    src_dir = tmp_path / "readonly_universa"
    (src_dir / "Abrechnungen").mkdir(parents=True)
    (src_dir / "Vertragsdokumente").mkdir(parents=True)
    abr_pdf = src_dir / "Abrechnungen" / "erstattung_2026.pdf"
    ver_pdf = src_dir / "Vertragsdokumente" / "beitragsanpassung_2026.pdf"
    abr_pdf.write_bytes(b"%PDF-1.4\n%abr-test\n")
    ver_pdf.write_bytes(b"%PDF-1.4\n%ver-test\n")

    handler = CommandHandler(home_dir=tmp_path)
    cfg = json.loads(
        handler.handle(json.dumps({"command": "INS_CONFIG_SAVE", "provider": "universa", "source_root": str(src_dir)}))
    )
    assert cfg["ok"] is True and cfg["exists"] is True

    scan = json.loads(handler.handle(json.dumps({"command": "INS_SCAN", "provider": "universa"})))
    assert scan["ok"] is True and scan["inserted"] == 2
    assert sorted(p.name for p in src_dir.iterdir()) == ["Abrechnungen", "Vertragsdokumente"]

    listed = json.loads(handler.handle(json.dumps({"command": "INS_LIST", "provider": "universa"})))
    assert listed["total"] == 2
    assert listed["by_category"] == {"abrechnung": 1, "vertragsdokument": 1}

    abr_doc = next(d for d in listed["documents"] if d["category"] == "abrechnung")
    ver_doc = next(d for d in listed["documents"] if d["category"] == "vertragsdokument")
    assert ver_doc["doc_subtype"] == "beitragsanpassung"

    saved_abr = json.loads(
        handler.handle(
            json.dumps({
                "command": "INS_SAVE",
                "doc_id": abr_doc["doc_id"],
                "needs_review": False,
                "settlement": {
                    "settlement_number": "ABR-2026-1",
                    "submitted_amount": 250.00,
                    "reimbursed_amount": 200.00,
                    "status": "reimbursed",
                    "aerzte_doc_id": "doc_0123456789abcdef",
                    "transaction_id": "txn_0123456789abcdef",
                },
            })
        )
    )
    assert saved_abr["ok"] is True
    assert saved_abr["document"]["settlement"]["own_share"] == 50.0

    saved_ver = json.loads(
        handler.handle(
            json.dumps({
                "command": "INS_SAVE",
                "doc_id": ver_doc["doc_id"],
                "needs_review": False,
                "contract": {
                    "policy_number": "UV-998877",
                    "tariff": "uni-top|privat",
                    "effective_from": "2026-01-01",
                    "monthly_contribution": 650.50,
                    "employer_subsidy": 325.25,
                },
            })
        )
    )
    assert saved_ver["ok"] is True

    stats = json.loads(handler.handle(json.dumps({"command": "INS_STATS", "provider": "universa"})))
    assert stats["settlements"]["submitted_total"] == 250.0
    assert stats["settlements"]["reimbursed_total"] == 200.0
    assert stats["settlements"]["own_share_total"] == 50.0
    assert stats["contracts"]["latest_monthly_contribution"] == 650.5
    assert stats["contracts"]["annual_contribution"] == 7806.0

    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True
    assert val["counts"]["insurance_documents"] == 2
    assert val["counts"]["insurance_needs_review"] == 0

    cli = CliApp()
    assert cli.run(["--home", str(tmp_path), "ins-stats", "--provider", "universa", "--json"]) == 0
    cli_stats = json.loads(capsys.readouterr().out)
    assert cli_stats["contracts"]["latest_monthly_contribution"] == 650.5


def test_sync_meta_contract_info_and_aerzte_billing_groups(tmp_path: Path) -> None:
    """Verify SSKM sync_meta, uniVersa last_scan_at + contract_info, and Aerzte billing_status + group queries."""
    # 1. SSKM sync_meta updated even on 0-insert duplicate run
    row = (
        '"DE77701500001006745002";"18.12.26";"18.12.26";"KARTENZAHLUNG";"Test";'
        '"";"";"E2E-SYNC";"";"";"";"Shop";"";"";"-12,00";"EUR";"Umsatz gebucht"'
    )
    _write_csv(tmp_path / "data" / "sskm_umsaetze_2026-12-18.csv", [row])
    handler = CommandHandler(home_dir=tmp_path)

    r1 = json.loads(handler.handle(json.dumps({"command": "ETL_SSKM"})))
    assert r1["ok"] is True and r1["synced_at"] is not None
    sync_meta_path = tmp_path / "data" / "banken" / "sync_meta.json"
    assert sync_meta_path.exists()
    r2 = json.loads(handler.handle(json.dumps({"command": "ETL_SSKM"})))
    assert r2["inserted"] == 0 and r2["synced_at"] is not None

    # 2. uniVersa last_scan_at + contract_info persistence + derived values
    uv_dir = tmp_path / "uv_src"
    (uv_dir / "Vertragsdokumente").mkdir(parents=True)
    (uv_dir / "Vertragsdokumente" / "beitragsanpassung_2026.pdf").write_bytes(b"%PDF-1.4\n%uv\n")
    handler.handle(json.dumps({"command": "INS_CONFIG_SAVE", "provider": "universa", "source_root": str(uv_dir)}))
    scan = json.loads(handler.handle(json.dumps({"command": "INS_SCAN", "provider": "universa"})))
    assert scan["ok"] is True and scan["last_scan_at"] is not None

    cfg = json.loads(handler.handle(json.dumps({"command": "INS_CONFIG", "provider": "universa"})))
    assert cfg["last_scan_at"] is not None

    ver_doc = json.loads(handler.handle(json.dumps({"command": "INS_LIST", "provider": "universa"})))["documents"][0]
    handler.handle(
        json.dumps({
            "command": "INS_SAVE",
            "doc_id": ver_doc["doc_id"],
            "contract": {"policy_number": "UV-4711", "tariff": "uni-top", "monthly_contribution": 510.0},
        })
    )
    saved_ci = json.loads(
        handler.handle(
            json.dumps({
                "command": "INS_CONTRACT_SAVE",
                "provider": "universa",
                "policy_number": "UV-4711",
                "policyholder": "Max Mustermann",
                "tariff": "uni-top|privat",
                "contract_start": "2020-01-01",
                "monthly_contribution": 510.0,
                "employer_subsidy": 255.0,
                "deductible": 600.0,
                "payment_interval": "monthly",
            })
        )
    )
    assert saved_ci["ok"] is True
    assert saved_ci["contract_info"]["policy_number"] == "UV-4711"

    got_ci = json.loads(handler.handle(json.dumps({"command": "INS_CONTRACT_GET", "provider": "universa"})))
    assert got_ci["contract_info"]["policyholder"] == "Max Mustermann"
    assert got_ci["derived"]["latest_monthly_contribution"] == 510.0
    assert got_ci["derived"]["document_count"] == 1

    # 3. Aerzte multi-type filter, by_group counts, and billing_status
    aerzte_dir = tmp_path / "aerzte_src"
    aerzte_dir.mkdir()
    for name in ("rechnung.pdf", "rezept.pdf", "labor.pdf", "brief.pdf", "sonstiges.pdf"):
        (aerzte_dir / name).write_bytes(f"%PDF-1.4\n%{name}\n".encode("ascii"))
    handler.handle(json.dumps({"command": "DOCS_CONFIG_SAVE", "source_root": str(aerzte_dir)}))
    handler.handle(json.dumps({"command": "DOCS_SCAN"}))

    all_docs = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST"})))["documents"]
    by_name = {d["filename"]: d["doc_id"] for d in all_docs}
    handler.handle(json.dumps({"command": "DOCS_SAVE", "doc_id": by_name["rechnung.pdf"], "doc_type": "invoice", "billing_status": "submitted", "billing_reference": "ABR-1"}))
    handler.handle(json.dumps({"command": "DOCS_SAVE", "doc_id": by_name["rezept.pdf"], "doc_type": "prescription", "billing_status": "not_submitted"}))
    handler.handle(json.dumps({"command": "DOCS_SAVE", "doc_id": by_name["labor.pdf"], "doc_type": "lab_result"}))
    handler.handle(json.dumps({"command": "DOCS_SAVE", "doc_id": by_name["brief.pdf"], "doc_type": "report"}))

    befunde = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST", "doc_type": "report,lab_result"})))
    assert befunde["total"] == 2
    assert befunde["by_group"] == {"rechnungen": 1, "rezepte": 1, "befunde": 2, "sonst": 1}

    sonst = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST", "doc_type": "other,certificate,insurance_letter,unset"})))
    assert sonst["total"] == 1 and sonst["documents"][0]["filename"] == "sonstiges.pdf"

    submitted = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST", "billing_status": "submitted"})))
    assert submitted["total"] == 1 and submitted["documents"][0]["billing_reference"] == "ABR-1"

    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True
