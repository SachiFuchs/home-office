"""Tests for Volksbank Göppingen eG endpoints (multi-account overview, read-only documents, rescan & file streaming)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from web.app import create_app


def test_volksbank_endpoints_end_to_end(tmp_path: Path) -> None:
    """All Volksbank endpoints work against an isolated home_dir without modifying original files."""
    home = tmp_path / "home"
    src_dir = tmp_path / "voba_docs"
    src_dir.mkdir(parents=True)

    pdf_ov = src_dir / "DE55610605000521102006_27-12-2026_16_12.pdf"
    pdf_ov.write_bytes(b"%PDF-1.4\n%overview\n")
    csv_spar = src_dir / "Umsaetze_DE27610605000521102413_2026.12.27.csv"
    csv_spar.write_bytes(b"Bezeichnung Auftragskonto;Betrag\nKapitalSparen;566,00\n")
    csv_loan = src_dir / "Umsaetze_DE61610605000473927209_2026.12.27.csv"
    csv_loan.write_bytes(b"Bezeichnung Auftragskonto;Betrag\nWunschkredit;700,00\n")

    data_dir = home / "data" / "banken"
    data_dir.mkdir(parents=True)
    (data_dir / "volksbank_overview.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "bank_id": "volksbank",
                "name": "Volksbank",
                "full_name": "Volksbank Göppingen eG",
                "bic": "GENODES1VGP",
                "source_root": str(src_dir),
                "as_of_date": "2026-12-27",
                "last_booking_date": "2026-12-23",
                "summary": {
                    "total_balance_eur": -13189.20,
                    "assets_balance_eur": 19710.80,
                    "liabilities_balance_eur": -32900.00,
                    "account_count": 3,
                    "card_count": 2,
                },
                "accounts": [
                    {
                        "id": "volksbank-giroaktiv-0521102006",
                        "name": "GIROaktiv",
                        "short_name": "GIROaktiv",
                        "account_type": "checking",
                        "iban": "DE55 6106 0500 0521 1020 06",
                        "iban_compact": "DE55610605000521102006",
                        "account_number": "0521102006",
                        "balance_eur": 13973.85,
                        "last_booking_date": "2026-12-21",
                        "cards": [
                            {
                                "id": "voba-card-665",
                                "card_type": "girocard",
                                "co_badge": "Visa Debit",
                                "card_id_masked": "XXXXXXXX665",
                                "valid_until": "12/2030",
                                "status": "Aktiv",
                            }
                        ],
                    },
                    {
                        "id": "volksbank-kapitalsparen-0521102413",
                        "name": "KapitalSparen",
                        "short_name": "KapitalSparen",
                        "account_type": "savings",
                        "iban": "DE27 6106 0500 0521 1024 13",
                        "iban_compact": "DE27610605000521102413",
                        "account_number": "0521102413",
                        "balance_eur": 5736.95,
                        "last_booking_date": "2026-12-23",
                    },
                    {
                        "id": "volksbank-wunschkredit-0473927209",
                        "name": "Wunschkredit Immobilieneigentümer nachh.",
                        "short_name": "Wunschkredit",
                        "account_type": "loan",
                        "iban": "DE61 6106 0500 0473 9272 09",
                        "iban_compact": "DE61610605000473927209",
                        "account_number": "0473927209",
                        "balance_eur": -32900.00,
                        "last_booking_date": "2026-11-30",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    client = TestClient(create_app(home_dir=home))

    # 1. /api/banks includes Volksbank with 3 accounts
    r_banks = client.get("/api/banks")
    assert r_banks.status_code == 200
    banks_by_id = {b["id"]: b for b in r_banks.json()["banks"]}
    assert "volksbank" in banks_by_id
    assert banks_by_id["volksbank"]["implemented"] is True
    assert banks_by_id["volksbank"]["kind"] == "multi_account"
    assert banks_by_id["volksbank"]["account_count"] == 3
    assert banks_by_id["volksbank"]["total_balance"] == -13189.20

    # 2. /api/banks/volksbank overview
    r_ov = client.get("/api/banks/volksbank")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["source_exists"] is True
    assert len(ov["accounts"]) == 3
    assert ov["accounts"][0]["cards"][0]["co_badge"] == "Visa Debit"

    # 3. Rescan discovers the 3 files and maps accounts by IBAN
    r_scan = client.post("/api/banks/volksbank/documents/rescan")
    assert r_scan.status_code == 200
    scan = r_scan.json()
    assert scan["ok"] is True
    assert scan["added"] == 3
    assert scan["total_count"] == 3

    # 4. Account filter works
    r_spar = client.get(
        "/api/banks/volksbank/documents",
        params={"account_id": "volksbank-kapitalsparen-0521102413"},
    )
    assert r_spar.status_code == 200
    spar_docs = r_spar.json()["documents"]
    assert len(spar_docs) == 1
    assert spar_docs[0]["filename"] == csv_spar.name

    # 5. Patch metadata (important + notes)
    target_doc_id = spar_docs[0]["doc_id"]
    r_patch = client.patch(
        f"/api/banks/volksbank/documents/{target_doc_id}",
        json={"important": True, "notes": "Mieteinnahmen 2026"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["important_count"] == 1
    assert r_patch.json()["document"]["notes"] == "Mieteinnahmen 2026"

    # 6. File streaming works read-only and blocks path traversal
    r_pdf = client.get(f"/api/banks/volksbank/file/{pdf_ov.name}")
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF-1.4")

    r_csv = client.get(f"/api/banks/volksbank/file/{csv_spar.name}")
    assert r_csv.status_code == 200
    assert b"KapitalSparen" in r_csv.content

    r_trav = client.get("/api/banks/volksbank/file/..%2Fvolksbank_overview.json")
    assert r_trav.status_code in (400, 404)

    # Original files untouched
    assert pdf_ov.read_bytes() == b"%PDF-1.4\n%overview\n"
