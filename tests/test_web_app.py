"""Automated API tests for unified web.app (Banking + Aerzte/Documents)."""

from __future__ import annotations

import base64
import shutil
from pathlib import Path

from fastapi.testclient import TestClient

from web.app import create_app

REPO_ROOT = Path(__file__).resolve().parent.parent
SAMPLE_SSKM_CSV = REPO_ROOT / "data" / "sskm_umsaetze_2026-12-18.csv"


def _make_isolated_home(tmp_path: Path) -> Path:
    data_dir = tmp_path / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    if SAMPLE_SSKM_CSV.exists():
        shutil.copy2(SAMPLE_SSKM_CSV, data_dir / SAMPLE_SSKM_CSV.name)
    return tmp_path


def test_unified_frontend_and_status(tmp_path: Path) -> None:
    home = _make_isolated_home(tmp_path)
    client = TestClient(create_app(home_dir=home))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "Home-Office" in r_index.text
    assert "nav-import-sskm" in r_index.text
    assert "nav-aerzte-all" in r_index.text
    assert "aerzte-split" in r_index.text
    assert "aerzte-pdf-frame" in r_index.text

    r_status = client.get("/api/status")
    assert r_status.status_code == 200
    status = r_status.json()
    assert status["state"] == "ready"
    assert status["import_status"] == "idle"


def test_banking_etl_accounts_transactions_and_sums(tmp_path: Path) -> None:
    home = _make_isolated_home(tmp_path)
    client = TestClient(create_app(home_dir=home))

    r_dry = client.post("/api/import/sskm/etl", json={"dry_run": True, "include_pending": False})
    assert r_dry.status_code == 200
    dry_res = r_dry.json()["etl_result"]
    assert dry_res["inserted"] == 321
    assert dry_res["skipped_pending"] == 2

    r_imp = client.post("/api/import/sskm/etl", json={"dry_run": False, "include_pending": True})
    assert r_imp.status_code == 200
    assert r_imp.json()["etl_result"]["inserted"] == 323

    r_acc = client.get("/api/accounts")
    assert r_acc.status_code == 200
    acc_data = r_acc.json()
    assert acc_data["count"] == 1
    assert "total_balance" in acc_data
    first_acc = acc_data["accounts"][0]
    assert first_acc["last_updated"] is not None
    assert isinstance(first_acc["balance"], float)
    acc_id = first_acc["id"]

    r_upd = client.put(f"/api/accounts/{acc_id}", json={"name": "Privatgiro SSKM", "account_type": "checking"})
    assert r_upd.status_code == 200
    assert r_upd.json()["account"]["name"] == "Privatgiro SSKM"

    r_txns = client.get("/api/transactions", params={"account_id": acc_id, "limit": 50})
    assert r_txns.status_code == 200
    txns_data = r_txns.json()
    assert txns_data["total"] == 323
    assert txns_data["count"] == 50
    summary = txns_data["summary"]
    assert round(summary["income_total"] + summary["expense_total"], 2) == summary["net_total"]

    r_pending = client.get("/api/transactions", params={"status": "pending"})
    assert r_pending.status_code == 200
    assert r_pending.json()["total"] == 2

    first_id = txns_data["transactions"][0]["transaction_id"]
    assert client.get(f"/api/transactions/{first_id}").status_code == 200
    assert client.get("/api/transactions/txn_0000000000000000").status_code == 404


def test_sskm_script_state_and_csv_upload(tmp_path: Path) -> None:
    home = tmp_path / "fresh_home"
    home.mkdir(parents=True, exist_ok=True)
    client = TestClient(create_app(home_dir=home))

    r_script = client.get("/api/import/sskm/script")
    assert r_script.status_code == 200
    assert r_script.json()["script_path"] == "scripts/sskm_export.py"

    r_state = client.get("/api/import/sskm/state")
    assert r_state.status_code == 200
    assert r_state.json()["status"] == "idle"

    csv_bytes = SAMPLE_SSKM_CSV.read_bytes()
    r_upload = client.post(
        "/api/import/sskm/etl",
        json={
            "filename": "uploaded_sskm.csv",
            "content_base64": base64.b64encode(csv_bytes).decode("ascii"),
            "dry_run": True,
        },
    )
    assert r_upload.status_code == 200
    assert r_upload.json()["etl_result"]["inserted"] == 321


def test_aerzte_config_scan_metadata_update_and_readonly_pdf_stream(tmp_path: Path) -> None:
    home = tmp_path / "home"
    source_dir = tmp_path / "old_aerzte_docs"
    source_dir.mkdir(parents=True)
    pdf_path = source_dir / "labor_2026.pdf"
    pdf_bytes = b"%PDF-1.4\n%test-stream\n"
    pdf_path.write_bytes(pdf_bytes)

    client = TestClient(create_app(home_dir=home))

    r_cfg = client.put("/api/aerzte/config", json={"source_root": str(source_dir)})
    assert r_cfg.status_code == 200
    assert r_cfg.json()["exists"] is True

    r_scan = client.post("/api/aerzte/scan", json={})
    assert r_scan.status_code == 200
    assert r_scan.json()["inserted"] == 1
    assert list(source_dir.iterdir()) == [pdf_path]

    r_list = client.get("/api/aerzte/documents")
    assert r_list.status_code == 200
    docs = r_list.json()["documents"]
    assert len(docs) == 1
    doc_id = docs[0]["doc_id"]

    r_put = client.put(
        f"/api/aerzte/documents/{doc_id}",
        json={
            "doc_type": "invoice",
            "title": "Laborrechnung März",
            "issuer": {"name": "MVZ Labor München", "specialty": "Labor"},
            "needs_review": False,
            "invoice": {"invoice_number": "LAB-100", "amount_total": 88.50, "payment_status": "open"},
        },
    )
    assert r_put.status_code == 200
    assert r_put.json()["document"]["invoice"]["amount_total"] == 88.5

    r_file = client.get(f"/api/aerzte/documents/{doc_id}/file")
    assert r_file.status_code == 200
    assert r_file.headers["content-type"].startswith("application/pdf")
    assert r_file.content == pdf_bytes

    r_stats = client.get("/api/aerzte/stats")
    assert r_stats.status_code == 200
    assert r_stats.json()["invoices"]["open_total"] == 88.5
    assert list(source_dir.iterdir()) == [pdf_path]
