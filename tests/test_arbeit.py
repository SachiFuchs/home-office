"""Tests for Arbeit · BMW AG endpoints (overview, read-only important-doc scan, metadata & file streaming)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from web.app import create_app


def _make_fake_bmw_root(tmp_path: Path) -> Path:
    bmw_root = tmp_path / "14 - BMW"
    bmw_root.mkdir(parents=True)
    personal = bmw_root / "Personal"
    personal.mkdir()
    ecap = bmw_root / "ECAP"
    ecap.mkdir()

    # Important documents
    (bmw_root / "2023-09-04-Alterteilzeitvertrag-Bestaetigung.pdf").write_bytes(b"%PDF-1.4 ATZ")
    (bmw_root / "2025-04-01-BMW-Entgeltzusammensetzung.pdf").write_bytes(b"%PDF-1.4 ENTGELT")
    (bmw_root / "2025-10-30-Verdienstbescheinigung-Okt25.pdf").write_bytes(b"%PDF-1.4 PAYSLIP25")
    (bmw_root / "2018-04-16-Verdienstnachweis-April 2018.pdf").write_bytes(b"%PDF-1.4 PAYSLIP18")
    (personal / "2014-09-08-Arbeitsvertrag-Sachindra.pdf").write_bytes(b"%PDF-1.4 CONTRACT")
    (personal / "2026-11-16-Verdienstnachweis-November.pdf").write_bytes(b"%PDF-1.4 PAYSLIP26")

    # Non-important noise files (must be skipped)
    (bmw_root / "2019-10-26-Spiegel-Motorschaden.pdf").write_bytes(b"%PDF-1.4 NOISE")
    (bmw_root / "2023-06-21 BMW Jubilaeumstage - Tickets.pdf").write_bytes(b"%PDF-1.4 TICKET")
    (bmw_root / "Rezept.docx").write_bytes(b"DOCX")
    (ecap / "2023-09-04-Altersteilzeit-fake.pdf").write_bytes(b"%PDF-1.4 SUBFOLDER")
    return bmw_root


def test_bmw_rescan_filters_important_and_stays_readonly(tmp_path: Path) -> None:
    home = tmp_path / "home"
    bmw_root = _make_fake_bmw_root(tmp_path)
    (home / "data" / "arbeit").mkdir(parents=True)
    (home / "data" / "arbeit" / "bmw_overview.json").write_text(
        json.dumps({"schema_version": 1, "employer_id": "bmw", "name": "BMW AG", "source_root": str(bmw_root)}),
        encoding="utf-8",
    )

    before_files = sorted(str(p.relative_to(bmw_root)) for p in bmw_root.rglob("*"))

    app = create_app(home_dir=home)
    client = TestClient(app)

    res = client.post("/api/arbeit/bmw/documents/rescan")
    assert res.status_code == 200
    body = res.json()
    assert body["ok"] is True
    assert body["added"] == 6
    assert body["skipped"] == 3
    assert body["total_count"] == 6
    assert body["important_count"] == 5  # 2018 payslip is kept but important=False

    # Source folder completely untouched (strictly read-only)
    after_files = sorted(str(p.relative_to(bmw_root)) for p in bmw_root.rglob("*"))
    assert before_files == after_files

    # Overview reflects counts
    ov = client.get("/api/arbeit/bmw")
    assert ov.status_code == 200
    ov_data = ov.json()
    assert ov_data["total_documents"] == 6
    assert ov_data["important_documents"] == 5
    assert ov_data["by_category"]["altersteilzeit"] == 1
    assert ov_data["by_category"]["vertrag"] == 1
    assert ov_data["by_category"]["entgelt"] == 1
    assert ov_data["by_category"]["gehaltsabrechnung"] == 3


def test_bmw_documents_filter_patch_and_file_stream(tmp_path: Path) -> None:
    home = tmp_path / "home"
    bmw_root = _make_fake_bmw_root(tmp_path)
    (home / "data" / "arbeit").mkdir(parents=True)
    (home / "data" / "arbeit" / "bmw_overview.json").write_text(
        json.dumps({"schema_version": 1, "employer_id": "bmw", "name": "BMW AG", "source_root": str(bmw_root)}),
        encoding="utf-8",
    )

    app = create_app(home_dir=home)
    client = TestClient(app)
    assert client.post("/api/arbeit/bmw/documents/rescan").status_code == 200

    # Category filter
    atz_res = client.get("/api/arbeit/bmw/documents", params={"category": "altersteilzeit"})
    assert atz_res.status_code == 200
    atz_docs = atz_res.json()["documents"]
    assert len(atz_docs) == 1
    doc_id = atz_docs[0]["doc_id"]

    # Patch metadata
    patch_res = client.patch(
        f"/api/arbeit/bmw/documents/{doc_id}",
        json={"title": "Mein ATZ-Vertrag", "notes": "Freizeitphase ab 01.06.2027"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["document"]["title"] == "Mein ATZ-Vertrag"

    # Stream file from Personal/ subfolder
    file_res = client.get("/api/arbeit/bmw/file/Personal/2014-09-08-Arbeitsvertrag-Sachindra.pdf")
    assert file_res.status_code == 200
    assert file_res.content == b"%PDF-1.4 CONTRACT"

    # Reject path traversal
    bad_res = client.get("/api/arbeit/bmw/file/..%2F..%2Fsecret.txt")
    assert bad_res.status_code in (400, 404)
