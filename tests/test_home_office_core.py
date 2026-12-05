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
