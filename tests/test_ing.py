"""Tests for ING Baufinanzierung endpoints (overview, read-only documents, rescan & file streaming)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from web.app import create_app


def test_ing_endpoints_end_to_end(tmp_path: Path) -> None:
    """All ING endpoints work against an isolated home_dir without touching original files."""
    home = tmp_path / "home"
    src_dir = tmp_path / "ing_docs"
    src_dir.mkdir(parents=True)

    pdf_contract = src_dir / "2022-11-28-Vertragsangebot.pdf"
    pdf_contract.write_bytes(b"%PDF-1.4\n%contract\n")
    pdf_dup = src_dir / "2022-12-06-Duplikat.pdf"
    pdf_dup.write_bytes(b"%PDF-1.4\n%dup\n")
    docx_acc = src_dir / "2022-12-14-Annahme.docx"
    docx_acc.write_bytes(b"PK\x03\x04dummy-docx")

    data_dir = home / "data" / "banken"
    data_dir.mkdir(parents=True)
    (data_dir / "ing_overview.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "bank_id": "ing",
                "name": "ING",
                "full_name": "ING-DiBa AG (Baufinanzierung)",
                "source_root": str(src_dir),
                "as_of_date": "2026-12-27",
                "last_booking_date": "2026-11-30",
                "loan": {
                    "account_number": "2010885408",
                    "iban": "DE41 5001 0517 2010 8854 08",
                    "original_amount_eur": 77000.0,
                    "current_balance_eur": -54006.14,
                    "current_monthly_rate_eur": 598.03,
                },
                "recent_payments": [
                    {
                        "booking_date": "2026-11-30",
                        "value_date": "2026-11-30",
                        "rate_eur": 598.03,
                        "interest_eur": 150.65,
                        "repayment_eur": 447.38,
                        "balance_after_eur": -54006.14,
                    }
                ],
            }
        ),
        encoding="utf-8",
    )

    client = TestClient(create_app(home_dir=home))

    # 1. /api/banks includes ING as active loan bank
    r_banks = client.get("/api/banks")
    assert r_banks.status_code == 200
    banks_by_id = {b["id"]: b for b in r_banks.json()["banks"]}
    assert "ing" in banks_by_id
    assert banks_by_id["ing"]["implemented"] is True
    assert banks_by_id["ing"]["kind"] == "loan"
    assert banks_by_id["ing"]["total_balance"] == -54006.14

    # 2. /api/banks/ing overview
    r_ov = client.get("/api/banks/ing")
    assert r_ov.status_code == 200
    ov = r_ov.json()
    assert ov["source_exists"] is True
    assert ov["loan"]["current_balance_eur"] == -54006.14

    # 3. Rescan discovers the 3 files read-only
    r_scan = client.post("/api/banks/ing/documents/rescan")
    assert r_scan.status_code == 200
    scan = r_scan.json()
    assert scan["ok"] is True
    assert scan["added"] == 3
    assert scan["total_count"] == 3
    assert scan["important_count"] == 0

    # 4. List documents & mark one important + add note
    r_docs = client.get("/api/banks/ing/documents")
    assert r_docs.status_code == 200
    docs = r_docs.json()["documents"]
    assert len(docs) == 3
    contract_doc = next(d for d in docs if d["filename"] == "2022-11-28-Vertragsangebot.pdf")

    r_patch = client.patch(
        f"/api/banks/ing/documents/{contract_doc['doc_id']}",
        json={"important": True, "notes": "Hauptvertrag"},
    )
    assert r_patch.status_code == 200
    assert r_patch.json()["important_count"] == 1
    assert r_patch.json()["document"]["notes"] == "Hauptvertrag"

    # 5. Filter important_only=true returns only the marked document
    r_imp = client.get("/api/banks/ing/documents", params={"important_only": True})
    assert r_imp.status_code == 200
    assert r_imp.json()["filtered_count"] == 1
    assert r_imp.json()["documents"][0]["doc_id"] == contract_doc["doc_id"]

    # 6. File streaming works read-only and blocks path traversal
    r_file = client.get("/api/banks/ing/file/2022-11-28-Vertragsangebot.pdf")
    assert r_file.status_code == 200
    assert r_file.content.startswith(b"%PDF-1.4")

    r_docx = client.get("/api/banks/ing/file/2022-12-14-Annahme.docx")
    assert r_docx.status_code == 200
    assert "attachment" in r_docx.headers.get("content-disposition", "")

    r_trav = client.get("/api/banks/ing/file/..%2Fing_overview.json")
    assert r_trav.status_code in (400, 404)

    # Original files untouched
    assert pdf_contract.read_bytes() == b"%PDF-1.4\n%contract\n"
