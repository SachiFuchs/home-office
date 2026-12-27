"""Tests for ADAC Kreditkarte endpoints (overview, read-only documents, rescan & file streaming)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from web.app import create_app


def test_adac_endpoints_end_to_end(tmp_path: Path) -> None:
    """All ADAC endpoints work against an isolated home_dir without modifying original files."""
    home = tmp_path / "home"
    src_dir = tmp_path / "adac_docs"
    src_dir.mkdir(parents=True)

    pdf_visa = src_dir / "2026-11-01-ABAC-VISA Card.pdf"
    pdf_visa.write_bytes(b"%PDF-1.4\n%visa\n")
    pdf_letter = src_dir / "2026-10-22-ADAC-Kredikarte.pdf"
    pdf_letter.write_bytes(b"%PDF-1.4\n%letter\n")
    csv_old = src_dir / "Kreditkartenabrechnung-2014-10-16.csv"
    csv_old.write_bytes(b"Datum;Betrag\n2014-10-16;-10,00\n")

    data_dir = home / "data" / "banken"
    data_dir.mkdir(parents=True)
    (data_dir / "adac_overview.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "bank_id": "adac",
                "name": "ADAC Kreditkarte",
                "full_name": "ADAC Karten-Service (Solaris SE)",
                "source_root": str(src_dir),
                "as_of_date": "2026-12-17",
                "last_booking_date": "2026-11-16",
                "holder": {
                    "name": "Sachindra Andreas Suri",
                    "customer_number": "7923486871",
                },
                "account": {
                    "id": "adac-kartenkonto-7923486871",
                    "name": "ADAC Kartenkonto (Goldkartendoppel)",
                    "iban_masked": "DE4X 1101 0101 XXXX XX64 75",
                    "currency": "EUR",
                    "balance_eur": 98.00,
                    "credit_limit_eur": 3000.00,
                },
                "bonus": {"current_points": 1307, "target_points": 3000},
                "cards": [
                    {
                        "id": "adac-visa-6140",
                        "brand": "Visa Credit",
                        "card_number_masked": "4363 38** **** 6140",
                        "valid_until": "11/31",
                        "status": "Aktiv",
                        "security_limits": {
                            "online_payment": True,
                            "in_store_payment": False,
                            "worldwide": False,
                            "europe": False,
                            "germany": False,
                        },
                    },
                    {
                        "id": "adac-mastercard-6074",
                        "brand": "Mastercard Credit",
                        "card_number_masked": "5448 88** **** 6074",
                        "valid_until": "11/31",
                        "status": "Aktiv",
                    },
                ],
                "recent_transactions": [
                    {
                        "booking_date": "2026-11-16",
                        "category": "Sonstiges",
                        "merchant": "Korrekturbuchung",
                        "amount_eur": 49.00,
                        "kind": "credit",
                    },
                    {
                        "booking_date": "2026-11-14",
                        "category": "Sonstiges",
                        "merchant": "Korrekturbuchung",
                        "amount_eur": 49.00,
                        "kind": "credit",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )

    client = TestClient(create_app(home_dir=home))

    # 1. /api/banks includes ADAC with credit_card kind & +98.00 balance
    r_banks = client.get("/api/banks")
    assert r_banks.status_code == 200
    banks_by_id = {b["id"]: b for b in r_banks.json()["banks"]}
    assert "adac" in banks_by_id
    assert banks_by_id["adac"]["implemented"] is True
    assert banks_by_id["adac"]["kind"] == "credit_card"
    assert banks_by_id["adac"]["total_balance"] == 98.00
    assert banks_by_id["adac"]["transaction_count"] == 2

    # 2. /api/banks/adac overview
    r_ov = client.get("/api/banks/adac")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["source_exists"] is True
    assert len(ov["cards"]) == 2
    assert ov["cards"][0]["security_limits"]["online_payment"] is True
    assert ov["cards"][0]["security_limits"]["in_store_payment"] is False

    # 3. Rescan discovers the 3 files read-only
    r_scan = client.post("/api/banks/adac/documents/rescan")
    assert r_scan.status_code == 200
    scan = r_scan.json()
    assert scan["ok"] is True
    assert scan["added"] == 3
    assert scan["total_count"] == 3

    # 4. Patch metadata (important + notes) and filter important_only
    all_docs = client.get("/api/banks/adac/documents").json()["documents"]
    visa_doc = next(d for d in all_docs if d["filename"] == pdf_visa.name)
    r_patch = client.patch(
        f"/api/banks/adac/documents/{visa_doc['doc_id']}",
        json={"important": True, "notes": "Aktuelle Visa Gold"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["important_count"] == 1

    r_imp = client.get("/api/banks/adac/documents", params={"important_only": "true"})
    assert r_imp.status_code == 200
    assert len(r_imp.json()["documents"]) == 1
    assert r_imp.json()["documents"][0]["filename"] == pdf_visa.name

    # 5. File streaming works read-only and blocks path traversal
    r_pdf = client.get(f"/api/banks/adac/file/{pdf_visa.name}")
    assert r_pdf.status_code == 200
    assert r_pdf.content.startswith(b"%PDF-1.4")

    r_trav = client.get("/api/banks/adac/file/..%2Fadac_overview.json")
    assert r_trav.status_code in (400, 404)

    # Original files untouched
    assert pdf_visa.read_bytes() == b"%PDF-1.4\n%visa\n"
