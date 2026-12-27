"""API tests for the Dienstleister / EVF endpoints."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from web.app import create_app


def _seed_evf_home(tmp_path: Path) -> tuple[Path, Path]:
    docs_root = tmp_path / "evf_source"
    docs_root.mkdir()
    sample_pdf = docs_root / "2026-11-18-EVF-Preisanpassung 2027.pdf"
    sample_pdf.write_bytes(b"%PDF-1.4\n%fake\n")
    other_pdf = docs_root / "2022-05-01-EVF-Preisliste.pdf"
    other_pdf.write_bytes(b"%PDF-1.4\n%old\n")

    dl_dir = tmp_path / "data" / "dienstleister"
    dl_dir.mkdir(parents=True)
    (dl_dir / "evf_overview.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider": "evf",
                "name": "EVF",
                "full_name": "Energieversorgung Filstal GmbH & Co. KG",
                "service_types": ["Strom", "Internet / VDSL"],
                "source_root": str(docs_root),
                "contracts": [
                    {"id": "evf-strom", "category": "strom", "name": "EVF Strom", "monthly_cost_eur": 40.0},
                    {"id": "evf-internet", "category": "internet", "name": "EVF VDSL", "monthly_cost_eur": 31.99},
                ],
                "planned_updates": [],
            }
        ),
        encoding="utf-8",
    )
    (dl_dir / "evf_documents.json").write_text(
        json.dumps(
            {
                "schema_version": 1,
                "provider": "evf",
                "source_root": str(docs_root),
                "updated_at": "2026-12-27T12:00:00+00:00",
                "documents": [
                    {
                        "doc_id": "dl_evf_111111111111",
                        "filename": sample_pdf.name,
                        "source_path": str(sample_pdf),
                        "api_url": f"/api/dienstleister/evf/file/{sample_pdf.name}",
                        "doc_date": "2026-11-18",
                        "category": "strom",
                        "doc_type": "preisanpassung",
                        "important": True,
                        "title": "Preisanpassung 2027",
                        "notes": "",
                    },
                    {
                        "doc_id": "dl_evf_222222222222",
                        "filename": other_pdf.name,
                        "source_path": str(other_pdf),
                        "api_url": f"/api/dienstleister/evf/file/{other_pdf.name}",
                        "doc_date": "2022-05-01",
                        "category": "strom",
                        "doc_type": "info",
                        "important": False,
                        "title": "Alte Preisliste",
                        "notes": "",
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    return tmp_path, docs_root


def test_dienstleister_evf_endpoints(tmp_path: Path) -> None:
    home_dir, docs_root = _seed_evf_home(tmp_path)
    app = create_app(home_dir=home_dir)
    client = TestClient(app)

    # 1. Provider list (EVF, SWM, Telekom & handyvertrag.de configured)
    r = client.get("/api/dienstleister")
    assert r.status_code == 200
    body = r.json()
    assert body["count"] == 4
    assert body["monthly_total_eur"] == 71.99
    assert body["important_documents"] == 1
    assert body["total_documents"] == 2
    by_id = {p["id"]: p for p in body["providers"]}
    assert "evf" in by_id and "swm" in by_id and "telekom" in by_id and "handyvertrag" in by_id

    # 2. EVF overview
    r = client.get("/api/dienstleister/evf")
    assert r.status_code == 200
    assert r.json()["source_exists"] is True
    assert r.json()["important_documents"] == 1

    # 3. Documents filter (important_only)
    r = client.get("/api/dienstleister/evf/documents?important_only=true")
    assert r.status_code == 200
    docs = r.json()["documents"]
    assert len(docs) == 1
    assert docs[0]["doc_id"] == "dl_evf_111111111111"
    assert docs[0]["file_exists"] is True

    # 4. Patch important & notes
    r = client.patch(
        "/api/dienstleister/evf/documents/dl_evf_222222222222",
        json={"important": True, "notes": "Referenz"},
    )
    assert r.status_code == 200
    assert r.json()["document"]["important"] is True
    assert r.json()["document"]["notes"] == "Referenz"

    # 5. Read-only rescan picks up newly added file without touching existing files
    new_pdf = docs_root / "2026-12-20-EVF-Neu.pdf"
    new_pdf.write_bytes(b"%PDF-1.4\n%new\n")
    r = client.post("/api/dienstleister/evf/documents/rescan")
    assert r.status_code == 200
    assert r.json()["inserted"] == 1
    assert r.json()["total_count"] == 3

    # 6. File streaming + missing file 404
    r = client.get("/api/dienstleister/evf/file/2026-11-18-EVF-Preisanpassung%202027.pdf")
    assert r.status_code == 200
    assert r.content.startswith(b"%PDF-1.4")

    r = client.get("/api/dienstleister/evf/file/does-not-exist.pdf")
    assert r.status_code == 404
