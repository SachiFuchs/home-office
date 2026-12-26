"""Unit, ETL, CLI, and FastAPI tests for the DKB importer."""

from __future__ import annotations

import base64
import json
from decimal import Decimal
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from core.banking.dkb_csv_parser import DkbCsvParser
from core.cli.cli_app import CliApp
from core.command_handler import CommandHandler
from web.app import create_app

DKB_HEADER = (
    '"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";'
    '"Zahlungsempfänger*in";"Verwendungszweck";"Umsatztyp";"IBAN";'
    '"Betrag (€)";"Gläubiger-ID";"Mandatsreferenz";"Kundenreferenz"'
)


def _write_dkb_csv(
    path: Path,
    rows: list[str],
    *,
    iban: str = "DE30120300000012306759",
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    lines = [
        f'"Girokonto";"{iban}"',
        '"Zeitraum:";"23.06.2026 - 20.12.2026"',
        '"Kontostand vom 20.12.2026:";"-700,51\xa0€"',
        '""',
        DKB_HEADER,
        *rows,
    ]
    path.write_bytes(("\n".join(lines) + "\n").encode("utf-8-sig"))
    return path


def test_dkb_csv_parser_parses_prologue_amounts_counterparty_and_status(tmp_path: Path) -> None:
    """DkbCsvParser parses own IBAN, 2-digit dates, German amounts, Ausgang/Eingang, and status."""
    csv_path = _write_dkb_csv(
        tmp_path / "data" / "dkb_umsaetze_2026-12-20.csv",
        [
            '"18.12.26";"18.12.26";"Gebucht";"ISSUER";"Corner.17/Stuttgart";"VISA Debitkartenumsatz vom 17.12.2026";"Ausgang";"DE96120300009005290904";"-4,5";"";"";"486351342499377"',
            '"15.12.26";"15.12.26";"Gebucht";"Arbeitgeber GmbH";"Max Mustermann";"Gehalt Dez";"Eingang";"DE07512108001095000911";"1.000";"DE93ZZZ00000078611";"MANDAT-1";"REF-1"',
            '"21.12.26";"";"Vorgemerkt";"ISSUER";"Baeckerei";"Kartenzahlung";"Ausgang";"";"-3";"";"";""',
        ],
    )

    rows, sha = DkbCsvParser().parse_file(csv_path)
    assert len(sha) == 64
    assert len(rows) == 3

    # Row 1: Ausgang -> payee as counterparty, -4,5 -> Decimal('-4.50')
    assert rows[0]["account_iban"] == "DE30120300000012306759"
    assert rows[0]["booking_date"] == "2026-12-18"
    assert rows[0]["value_date"] == "2026-12-18"
    assert rows[0]["amount"] == Decimal("-4.50")
    assert rows[0]["currency"] == "EUR"
    assert rows[0]["status"] == "booked"
    assert rows[0]["booking_type"] == "Ausgang"
    assert rows[0]["counterparty_name"] == "Corner.17/Stuttgart"
    assert rows[0]["counterparty_iban"] == "DE96120300009005290904"
    assert rows[0]["end_to_end"] == "486351342499377"

    # Row 2: Eingang -> payer as counterparty, 1.000 -> Decimal('1000.00')
    assert rows[1]["amount"] == Decimal("1000.00")
    assert rows[1]["counterparty_name"] == "Arbeitgeber GmbH"
    assert rows[1]["creditor_id"] == "DE93ZZZ00000078611"
    assert rows[1]["mandate_id"] == "MANDAT-1"

    # Row 3: Vorgemerkt -> pending, empty Wertstellung -> None, -3 -> Decimal('-3.00')
    assert rows[2]["status"] == "pending"
    assert rows[2]["value_date"] is None
    assert rows[2]["amount"] == Decimal("-3.00")


def test_dkb_csv_parser_rejects_missing_iban_or_header(tmp_path: Path) -> None:
    """DkbCsvParser raises ValueError when prologue IBAN or header is missing."""
    bad_csv = tmp_path / "bad.csv"
    bad_csv.write_text('"Girokonto";"KEINE-IBAN"\n' + DKB_HEADER + "\n", encoding="utf-8-sig")
    with pytest.raises(ValueError, match="IBAN"):
        DkbCsvParser().parse_file(bad_csv)

    no_header = tmp_path / "no_header.csv"
    no_header.write_text('"Girokonto";"DE30120300000012306759"\n"foo";"bar"\n', encoding="utf-8")
    with pytest.raises(ValueError, match="Buchungsdatum"):
        DkbCsvParser().parse_file(no_header)


def test_dkb_etl_command_idempotency_and_cli(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    """ETL_DKB auto-creates DKB account, deduplicates idempotently, and works via CLI."""
    _write_dkb_csv(
        tmp_path / "data" / "dkb_umsaetze_2026-12-20.csv",
        [
            '"18.12.26";"18.12.26";"Gebucht";"ISSUER";"Corner.17";"Kaffee";"Ausgang";"DE96120300009005290904";"-4,5";"";"";"REF1"',
            '"21.12.26";"";"Vorgemerkt";"ISSUER";"Baeckerei";"Brezel";"Ausgang";"";"-3";"";"";""',
        ],
    )

    handler = CommandHandler(home_dir=tmp_path)

    # Dry-run writes nothing
    dry = json.loads(handler.handle(json.dumps({"command": "ETL_DKB", "dry_run": True})))
    assert dry["ok"] is True
    assert dry["source"] == "dkb"
    assert dry["inserted"] == 1
    assert dry["skipped_pending"] == 1
    assert not (tmp_path / "data" / "banken" / "transactions.jsonl").exists()

    # First real run
    first = json.loads(handler.handle(json.dumps({"command": "ETL_DKB"})))
    assert first["ok"] is True
    assert first["inserted"] == 1
    assert first["skipped_pending"] == 1
    assert first["auto_created_accounts"] == ["dkb-de30120300000012306759"]
    assert first["synced_at"]

    # Second run is idempotent
    second = json.loads(handler.handle(json.dumps({"command": "ETL_DKB"})))
    assert second["inserted"] == 0
    assert second["skipped_duplicate"] == 1

    # Validation passes
    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True

    # CLI etl-dkb works
    cli = CliApp()
    assert cli.run(["--home", str(tmp_path), "etl-dkb", "--include-pending"]) == 0
    out = capsys.readouterr().out
    assert "dkb" in out.lower() or "neu" in out.lower()


def test_web_dkb_endpoints_and_base64_upload(tmp_path: Path) -> None:
    """FastAPI DKB endpoints (/api/import/dkb/* and /api/banks) work end-to-end."""
    csv_path = _write_dkb_csv(
        tmp_path / "data" / "dkb_umsaetze_2026-12-20.csv",
        [
            '"18.12.26";"18.12.26";"Gebucht";"ISSUER";"Shop A";"Einkauf";"Ausgang";"DE96120300009005290904";"-12,35";"";"";"R1"',
            '"15.12.26";"15.12.26";"Gebucht";"Kunde B";"Ich";"Honorar";"Eingang";"DE07512108001095000911";"500";"";"";"R2"',
        ],
    )

    client = TestClient(create_app(home_dir=tmp_path))

    # Index exposes DKB nav branch
    r_idx = client.get("/")
    assert r_idx.status_code == 200
    assert "nav-bank-dkb" in r_idx.text
    assert "nav-dkb-umsaetze" in r_idx.text

    # Script & state endpoints
    r_script = client.get("/api/import/dkb/script")
    assert r_script.status_code == 200
    assert r_script.json()["script_path"] == "scripts/dkb_export.py"
    assert len(r_script.json()["steps"]) == 7

    r_state = client.get("/api/import/dkb/state")
    assert r_state.status_code == 200
    assert r_state.json()["status"] == "idle"

    # Base64 CSV upload ETL
    r_etl = client.post(
        "/api/import/dkb/etl",
        json={
            "filename": "dkb_upload.csv",
            "content_base64": base64.b64encode(csv_path.read_bytes()).decode("ascii"),
            "dry_run": False,
        },
    )
    assert r_etl.status_code == 200
    etl = r_etl.json()["etl_result"]
    assert etl["source"] == "dkb"
    assert etl["inserted"] == 2

    # /api/banks reflects active, fresh DKB bank with balance 487.65
    r_banks = client.get("/api/banks")
    assert r_banks.status_code == 200
    dkb = {b["id"]: b for b in r_banks.json()["banks"]}["dkb"]
    assert dkb["implemented"] is True
    assert dkb["is_stale"] is False
    assert dkb["account_count"] == 1
    assert dkb["transaction_count"] == 2
    assert dkb["total_balance"] == pytest.approx(487.65)
