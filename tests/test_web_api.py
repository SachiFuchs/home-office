"""Tests for FastAPI web backend (web.api.main)."""

from pathlib import Path

from fastapi.testclient import TestClient

from core.extraction.pipeline import process_directory
from web.api.main import create_app


def test_web_api_list_get_update_and_file(tmp_path: Path):
    pdf_path = tmp_path / "1140-40-60-Arzt-Rechnung-Bauer.pdf"
    pdf_path.write_bytes(b"%PDF-1.4 test")

    process_directory(tmp_path, extract_text=False, write_json_dir=tmp_path / ".json")

    client = TestClient(create_app(docs_root=tmp_path))

    # Index HTML
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "Health Docs" in r_index.text

    # List docs
    r_list = client.get("/api/docs")
    assert r_list.status_code == 200
    data = r_list.json()
    assert data["total"] == 1
    assert data["needs_review_count"] == 1
    doc_id = data["items"][0]["doc_id"]

    # Update doc (fix date & invoice info)
    r_upd = client.put(
        f"/api/docs/{doc_id}",
        json={
            "doc_type": "rechnung",
            "doc_date": "2024-05-10",
            "issuer_name": "Dr. Bauer",
            "invoice_number": "RE-42",
            "amount_total": "98.50",
            "payment_status": "paid",
            "needs_review": False,
        },
    )
    assert r_upd.status_code == 200
    updated = r_upd.json()
    assert updated["canonical_filename"] == "2024-05-10__Rechnung__Dr-Bauer.pdf"
    assert updated["needs_review"] is False
    assert updated["invoice"]["amount_total"] == "98.50"
    assert (tmp_path / ".json" / "2024-05-10__Rechnung__Dr-Bauer.json").exists()
    assert not (tmp_path / ".json" / "0000-00-00__Rechnung__Dr-Bauer.json").exists()

    # File preview
    r_file = client.get(f"/api/docs/{doc_id}/file")
    assert r_file.status_code == 200
    assert r_file.content.startswith(b"%PDF-1.4")
