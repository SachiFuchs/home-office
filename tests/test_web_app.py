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
    assert "nav-toggle-level-1" in r_index.text
    assert "nav-toggle-level-2" in r_index.text
    assert "nav-banken" in r_index.text
    assert "nav-bank-sskm" in r_index.text
    assert "nav-sskm-umsaetze" in r_index.text
    assert "nav-bank-dkb" in r_index.text
    assert "nav-versicherungen" in r_index.text
    assert "nav-ins-group-kranken" in r_index.text
    assert "nav-ins-group-sach" in r_index.text
    assert "nav-ins-group-leben" in r_index.text
    assert "nav-ins-universa" in r_index.text
    assert "nav-universa-vertrag" in r_index.text
    assert "nav-ins-huk" in r_index.text
    assert "nav-ins-standard-life" in r_index.text
    assert "nav-ins-bmw-altersvorsorge" in r_index.text
    assert "nav-ins-allianz" in r_index.text
    assert "nav-ins-rentenversicherung-bfa" in r_index.text
    assert "nav-ins-landwirtschaftliche-bg" in r_index.text
    assert "nav-ins-bvv" in r_index.text
    assert "nav-aerzte-rechnungen" in r_index.text
    assert "nav-aerzte-rezepte" in r_index.text
    assert "nav-aerzte-befunde" in r_index.text
    assert "nav-aerzte-sonst" in r_index.text
    assert "nav-import-sskm" not in r_index.text
    assert "nav-import-universa" not in r_index.text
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


def test_versicherungen_menu_upload_scan_metadata_and_pdf_stream(tmp_path: Path) -> None:
    home = tmp_path / "home"
    source_dir = tmp_path / "universa_docs"
    source_dir.mkdir(parents=True)

    client = TestClient(create_app(home_dir=home))

    # Verify new menu items exist in index.html and static assets are cache-busted
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert r_index.headers.get("cache-control") == "no-store"
    assert "nav-ins-universa" in r_index.text
    assert "nav-universa-vertrag" in r_index.text
    assert "nav-universa-abrechnungen" in r_index.text
    assert "nav-universa-vertragsdokumente" in r_index.text
    assert "/static/app.js?v=" in r_index.text
    assert "/static/versicherungen.js?v=" in r_index.text

    r_app_js = client.get("/static/app.js")
    assert r_app_js.status_code == 200
    assert r_app_js.headers.get("cache-control") == "no-cache"

    # Configure uniVersa source root
    r_cfg = client.put("/api/versicherungen/config", json={"provider": "universa", "source_root": str(source_dir)})
    assert r_cfg.status_code == 200
    assert r_cfg.json()["exists"] is True

    # Upload same filename twice -> must not overwrite existing file
    pdf_a = b"%PDF-1.4\n%universa-abr-1\n"
    pdf_b = b"%PDF-1.4\n%universa-abr-2\n"
    r_up1 = client.post(
        "/api/versicherungen/upload",
        json={
            "provider": "universa",
            "target_category": "abrechnung",
            "filename": "abrechnung.pdf",
            "content_base64": base64.b64encode(pdf_a).decode("ascii"),
            "auto_scan": True,
        },
    )
    assert r_up1.status_code == 200
    assert r_up1.json()["subfolder"] == "Abrechnungen"
    assert r_up1.json()["filename"] == "abrechnung.pdf"

    r_up2 = client.post(
        "/api/versicherungen/upload",
        json={
            "provider": "universa",
            "target_category": "abrechnung",
            "filename": "abrechnung.pdf",
            "content_base64": base64.b64encode(pdf_b).decode("ascii"),
            "auto_scan": True,
        },
    )
    assert r_up2.status_code == 200
    assert r_up2.json()["filename"] == "abrechnung_2.pdf"

    # List Abrechnungen & update metadata
    r_list = client.get("/api/versicherungen/documents", params={"provider": "universa", "category": "abrechnung"})
    assert r_list.status_code == 200
    docs = r_list.json()["documents"]
    assert len(docs) == 2
    doc_id = docs[0]["doc_id"]

    r_put = client.put(
        f"/api/versicherungen/documents/{doc_id}",
        json={
            "category": "abrechnung",
            "title": "Leistungsabrechnung Zahnarzt",
            "needs_review": False,
            "settlement": {
                "settlement_number": "ABR-77",
                "submitted_amount": 300.0,
                "reimbursed_amount": 240.0,
                "status": "reimbursed",
            },
        },
    )
    assert r_put.status_code == 200
    assert r_put.json()["document"]["settlement"]["own_share"] == 60.0

    # Stream inline PDF read-only
    r_file = client.get(f"/api/versicherungen/documents/{doc_id}/file")
    assert r_file.status_code == 200
    assert r_file.headers["content-type"].startswith("application/pdf")

    # Verify uniVersa portal import state endpoint
    r_imp = client.get("/api/import/universa/state")
    assert r_imp.status_code == 200
    assert r_imp.json()["status"] == "idle"
    assert "kundenportal.universa.de" in r_imp.json()["current_url"]


def test_sskm_gui_expandable_steps_keystore_and_delta_info(tmp_path: Path) -> None:
    from web.windows_keystore import KeystoreError, _decode_credential_blob, read_windows_credential

    home = _make_isolated_home(tmp_path)
    client = TestClient(create_app(home_dir=home))

    # GUI markup: expandable steps, Keystore input, Delta date input, no "Weiter" button
    r_index = client.get("/")
    assert r_index.status_code == 200
    assert 'id="import-steps-details"' in r_index.text
    assert 'id="opt-keystore-name"' in r_index.text
    assert 'id="opt-delta-from"' in r_index.text
    assert 'id="sskm-loaded-until"' in r_index.text
    assert 'id="btn-sskm-continue"' not in r_index.text

    # Before ETL: delta_info has no loaded_until yet
    r_state_empty = client.get("/api/import/sskm/state")
    assert r_state_empty.status_code == 200
    st_empty = r_state_empty.json()
    assert st_empty["delta_info"]["loaded_until"] is None
    assert st_empty["delta_info"]["transaction_count"] == 0
    assert "can_continue" not in st_empty

    # After ETL: delta_info reflects latest booking date and transaction count
    r_etl = client.post("/api/import/sskm/etl", json={"dry_run": False, "include_pending": False})
    assert r_etl.status_code == 200
    r_state = client.get("/api/import/sskm/state")
    assert r_state.status_code == 200
    delta = r_state.json()["delta_info"]
    assert delta["loaded_until"] is not None
    assert delta["transaction_count"] == 321

    # Validation: invalid date_from -> 400
    r_bad_date = client.post("/api/import/sskm/start", json={"date_from": "20.12.2026"})
    assert r_bad_date.status_code == 400

    # Validation: nonexistent Windows Keystore entry -> 400
    r_bad_ks = client.post(
        "/api/import/sskm/start",
        json={"keystore_name": "__nonexistent_home_office_test_keystore_entry__"},
    )
    assert r_bad_ks.status_code == 400

    # Unit check on Windows keystore helper
    assert _decode_credential_blob("Geheim123!".encode("utf-16-le")) == "Geheim123!"
    try:
        read_windows_credential("   ")
        raise AssertionError("Expected KeystoreError for empty name")
    except KeystoreError:
        pass


def test_navigation_restructure_api_endpoints(tmp_path: Path) -> None:
    home = _make_isolated_home(tmp_path)
    uv_dir = tmp_path / "uv_docs"
    uv_dir.mkdir(parents=True)
    (uv_dir / "police.pdf").write_bytes(b"%PDF-1.4\n%police\n")
    aerzte_dir = tmp_path / "aerzte_docs"
    aerzte_dir.mkdir(parents=True)
    (aerzte_dir / "rezept_1.pdf").write_bytes(b"%PDF-1.4\n%rezept\n")
    (aerzte_dir / "labor_1.pdf").write_bytes(b"%PDF-1.4\n%labor\n")

    client = TestClient(create_app(home_dir=home))

    # 1. /api/banks: SSKM & DKB both active; SSKM stale before ETL, fresh after ETL
    r_banks_before = client.get("/api/banks")
    assert r_banks_before.status_code == 200
    banks_before = {b["id"]: b for b in r_banks_before.json()["banks"]}
    assert banks_before["sskm"]["implemented"] is True
    assert banks_before["sskm"]["is_stale"] is True
    assert banks_before["dkb"]["implemented"] is True
    assert banks_before["dkb"]["is_stale"] is True

    assert client.post("/api/import/sskm/etl", json={"dry_run": False}).status_code == 200
    r_banks_after = client.get("/api/banks")
    banks_after = {b["id"]: b for b in r_banks_after.json()["banks"]}
    assert banks_after["sskm"]["is_stale"] is False
    assert banks_after["sskm"]["transaction_count"] == 321

    # 2. /api/versicherungen/providers & /api/versicherungen/contract
    r_prov_before = client.get("/api/versicherungen/providers")
    assert r_prov_before.status_code == 200
    provs_before = {p["id"]: p for p in r_prov_before.json()["providers"]}
    assert provs_before["universa"]["is_stale"] is True
    assert provs_before["huk"]["implemented"] is True
    assert provs_before["bvv"]["implemented"] is False

    assert client.put("/api/versicherungen/config", json={"provider": "universa", "source_root": str(uv_dir)}).status_code == 200
    assert client.post("/api/versicherungen/scan", json={"provider": "universa"}).status_code == 200

    r_prov_after = client.get("/api/versicherungen/providers")
    provs_after = {p["id"]: p for p in r_prov_after.json()["providers"]}
    assert provs_after["universa"]["is_stale"] is False
    assert provs_after["universa"]["document_count"] == 1

    r_put_c = client.put(
        "/api/versicherungen/contract",
        json={
            "provider": "universa",
            "policy_number": "UV-12345",
            "tariff": "uni-top|privat",
            "monthly_contribution": 599.90,
            "employer_subsidy": 299.95,
        },
    )
    assert r_put_c.status_code == 200
    r_get_c = client.get("/api/versicherungen/contract", params={"provider": "universa"})
    assert r_get_c.status_code == 200
    assert r_get_c.json()["contract_info"]["policy_number"] == "UV-12345"
    assert r_get_c.json()["contract_info"]["monthly_contribution"] == 599.9

    # 3. /api/aerzte/documents: billing_status & multi-type group filter
    assert client.put("/api/aerzte/config", json={"source_root": str(aerzte_dir)}).status_code == 200
    assert client.post("/api/aerzte/scan", json={}).status_code == 200
    docs = {d["filename"]: d["doc_id"] for d in client.get("/api/aerzte/documents").json()["documents"]}

    r_upd_rz = client.put(
        f"/api/aerzte/documents/{docs['rezept_1.pdf']}",
        json={"doc_type": "prescription", "billing_status": "reimbursed", "billing_reference": "ABR-99"},
    )
    assert r_upd_rz.status_code == 200
    assert r_upd_rz.json()["document"]["billing_status"] == "reimbursed"
    assert client.put(f"/api/aerzte/documents/{docs['labor_1.pdf']}", json={"doc_type": "lab_result"}).status_code == 200

    r_bef = client.get("/api/aerzte/documents", params={"doc_type": "report,lab_result"})
    assert r_bef.status_code == 200
    assert r_bef.json()["total"] == 1
    assert r_bef.json()["by_group"] == {"rechnungen": 0, "rezepte": 1, "befunde": 1, "sonst": 0}

    r_reimb = client.get("/api/aerzte/documents", params={"billing_status": "reimbursed"})
    assert r_reimb.status_code == 200
    assert r_reimb.json()["total"] == 1
    assert r_reimb.json()["documents"][0]["filename"] == "rezept_1.pdf"


def test_standard_life_overview_snapshot_and_portal_state(tmp_path: Path) -> None:
    import json

    home = _make_isolated_home(tmp_path)
    vers_dir = home / "data" / "versicherungen"
    vers_dir.mkdir(parents=True, exist_ok=True)
    snap = {
        "schema_version": 1,
        "provider": "standard-life",
        "captured_at": "2026-12-20T20:47:11+00:00",
        "source_url": "https://my.standardlife.de/slcontroller/home/page.home.xhtml",
        "contract": {
            "heading": "Vertrag 20055210",
            "policy_number": "20055210",
            "fields": {"Produktname": "Airbag", "Ablaufdatum": "30.06.2039"},
        },
        "values": {
            "as_of_date": "20.12.2026",
            "surrender_value_eur": 142254.26,
            "avg_annual_return_percent": 3.64,
            "guaranteed_maturity_value_eur": 257188.0,
            "guaranteed_call_date_value_eur": 151387.0,
        },
        "history": [{"effective_date": "01.07.2026", "reason": "jährliche planmäßige Erhöhung"}],
    }
    (vers_dir / "standard_life_2026-12-20.json").write_text(json.dumps(snap), encoding="utf-8")

    client = TestClient(create_app(home_dir=home))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "/static/standard_life.js?v=" in r_index.text
    assert "list-view-standard-life" in r_index.text
    assert "list-view-import-standard-life" in r_index.text

    r_sl = client.get("/api/versicherungen/standard-life")
    assert r_sl.status_code == 200
    body = r_sl.json()
    assert body["snapshot_count"] == 1
    assert body["latest"]["contract"]["policy_number"] == "20055210"
    assert body["latest"]["values"]["surrender_value_eur"] == 142254.26

    r_provs = client.get("/api/versicherungen/providers")
    assert r_provs.status_code == 200
    provs = {p["id"]: p for p in r_provs.json()["providers"]}
    assert provs["standard-life"]["implemented"] is True
    assert provs["standard-life"]["policy_number"] == "20055210"
    assert provs["standard-life"]["surrender_value_eur"] == 142254.26

    r_state = client.get("/api/import/standard-life/state")
    assert r_state.status_code == 200
    assert r_state.json()["status"] == "idle"
    assert "my.standardlife.de" in r_state.json()["current_url"]


def test_allianz_overview_snapshot_and_provider_entry(tmp_path: Path) -> None:
    import json

    home = _make_isolated_home(tmp_path)
    vers_dir = home / "data" / "versicherungen"
    vers_dir.mkdir(parents=True, exist_ok=True)
    snap = {
        "schema_version": 1,
        "provider": "allianz",
        "captured_at": "2026-03-01T00:00:00+00:00",
        "contract": {
            "heading": "Allianz Direktversicherung Nr. 6/722228/2211",
            "policy_number": "6/722228/2211",
            "product_name": "Allianz Direktversicherung (bAV)",
            "fields": {"Versicherungsnehmer": "BMW AG", "Ablaufdatum": "01.12.2028"},
        },
        "values": {
            "as_of_date": "01.01.2026",
            "guaranteed_capital_eur": 80874.0,
            "accumulated_surplus_eur": 4699.93,
            "guaranteed_maturity_value_eur": 85573.93,
            "possible_maturity_value_eur": 88703.13,
            "surrender_value_eur": 73402.81,
        },
        "standmitteilungen": [
            {"year": 2026, "as_of_date": "01.01.2026", "guaranteed_maturity_value_eur": 85573.93},
            {"year": 2018, "as_of_date": "01.01.2018", "guaranteed_maturity_value_eur": 83891.5},
        ],
    }
    (vers_dir / "allianz_2026-01-01.json").write_text(json.dumps(snap), encoding="utf-8")

    client = TestClient(create_app(home_dir=home))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "/static/allianz.js?v=" in r_index.text
    assert "list-view-allianz" in r_index.text
    assert "details-view-allianz" in r_index.text

    r_az = client.get("/api/versicherungen/allianz")
    assert r_az.status_code == 200
    body = r_az.json()
    assert body["snapshot_count"] == 1
    assert body["latest"]["contract"]["policy_number"] == "6/722228/2211"
    assert body["latest"]["values"]["guaranteed_maturity_value_eur"] == 85573.93
    assert len(body["latest"]["standmitteilungen"]) == 2

    r_provs = client.get("/api/versicherungen/providers")
    assert r_provs.status_code == 200
    provs = {p["id"]: p for p in r_provs.json()["providers"]}
    assert provs["allianz"]["implemented"] is True
    assert provs["allianz"]["policy_number"] == "6/722228/2211"
    assert provs["allianz"]["guaranteed_maturity_value_eur"] == 85573.93
    assert provs["allianz"]["surrender_value_eur"] == 73402.81


def test_bmw_altersvorsorge_overview_snapshot_and_provider_entry(tmp_path: Path) -> None:
    import json

    home = _make_isolated_home(tmp_path)
    vers_dir = home / "data" / "versicherungen"
    vers_dir.mkdir(parents=True, exist_ok=True)
    snap = {
        "schema_version": 1,
        "provider": "bmw-altersvorsorge",
        "captured_at": "2026-01-31T00:00:00+00:00",
        "contract": {
            "heading": "BMW Altersvorsorge · Personalnr. 00359781",
            "personal_number": "00359781",
            "vifa_policy_number": "70000401.359781.1",
            "product_name": "BMW Betriebliche Altersvorsorge",
            "fields": {"Personalnummer": "00359781", "Arbeitgeber": "BMW AG"},
        },
        "values": {
            "as_of_date": "31.12.2025",
            "total_balance_eur": 44234.3,
            "total_contributions_eur": 37751.8,
            "total_performance_eur": 6482.5,
            "total_guaranteed_eur": 39847.15,
        },
        "accounts": [
            {"id": "alterskapital", "name": "BMW Alterskapital", "balance_eur": 29840.17},
            {"id": "zusatzvorsorge", "name": "BMW Zusatzvorsorge", "balance_eur": 11262.92},
            {"id": "vifa-avwl", "name": "VIFA Pensionsfonds (BML AVWL)", "balance_eur": 3131.21},
        ],
        "kontoauszuege": [
            {"year": 2025, "account": "BMW Alterskapital", "balance_eur": 29840.17},
            {"year": 2015, "account": "BMW Alterskapital", "balance_eur": 2277.43},
        ],
    }
    (vers_dir / "bmw_altersvorsorge_2025-12-31.json").write_text(json.dumps(snap), encoding="utf-8")

    client = TestClient(create_app(home_dir=home))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "/static/bmw_altersvorsorge.js?v=" in r_index.text
    assert "list-view-bmw-altersvorsorge" in r_index.text
    assert "details-view-bmw-altersvorsorge" in r_index.text

    r_bmw = client.get("/api/versicherungen/bmw-altersvorsorge")
    assert r_bmw.status_code == 200
    body = r_bmw.json()
    assert body["snapshot_count"] == 1
    assert body["latest"]["contract"]["personal_number"] == "00359781"
    assert body["latest"]["values"]["total_balance_eur"] == 44234.3
    assert len(body["latest"]["accounts"]) == 3
    assert len(body["latest"]["kontoauszuege"]) == 2

    r_provs = client.get("/api/versicherungen/providers")
    assert r_provs.status_code == 200
    provs = {p["id"]: p for p in r_provs.json()["providers"]}
    assert provs["bmw-altersvorsorge"]["implemented"] is True
    assert provs["bmw-altersvorsorge"]["personal_number"] == "00359781"
    assert provs["bmw-altersvorsorge"]["total_balance_eur"] == 44234.3
    assert provs["bmw-altersvorsorge"]["total_guaranteed_eur"] == 39847.15


def test_rentenversicherung_bfa_overview_snapshot_and_provider_entry(tmp_path: Path) -> None:
    import json

    home = _make_isolated_home(tmp_path)
    vers_dir = home / "data" / "versicherungen"
    vers_dir.mkdir(parents=True, exist_ok=True)
    snap = {
        "schema_version": 1,
        "provider": "rentenversicherung-bfa",
        "captured_at": "2026-09-11T00:00:00+00:00",
        "contract": {
            "heading": "Deutsche Rentenversicherung Bayern Süd · VSNR 54 010863 S 061",
            "insurance_number": "54 010863 S 061",
            "insurer": "Deutsche Rentenversicherung Bayern Süd",
            "product_name": "Gesetzliche Rentenversicherung (DRV / ehem. BfA)",
            "fields": {"Versicherungsnummer": "54 010863 S 061", "Beginn der Regelaltersrente": "01.06.2030"},
        },
        "values": {
            "as_of_date": "31.12.2025",
            "statement_date": "11.09.2026",
            "regular_retirement_date": "01.06.2030",
            "full_disability_pension_eur": 2848.96,
            "current_pension_entitlement_eur": 2757.29,
            "projected_pension_eur": 3118.77,
            "projected_pension_1pct_eur": 3210.0,
            "projected_pension_2pct_eur": 3300.0,
            "earnings_points": 64.847,
            "current_pension_value_eur": 42.52,
            "contributions_total_eur": 410199.15,
        },
        "renteninformationen": [
            {
                "year": 2026,
                "as_of_date": "31.12.2025",
                "statement_date": "11.09.2026",
                "projected_pension_eur": 3118.77,
                "pdf_filename": "2026-09-11-Renteninformation-Sachindra.pdf",
            },
        ],
    }
    (vers_dir / "rentenversicherung_bfa_2026-09-11.json").write_text(json.dumps(snap), encoding="utf-8")

    client = TestClient(create_app(home_dir=home))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "/static/rentenversicherung_bfa.js?v=" in r_index.text
    assert "list-view-rentenversicherung-bfa" in r_index.text
    assert "details-view-rentenversicherung-bfa" in r_index.text

    r_rv = client.get("/api/versicherungen/rentenversicherung-bfa")
    assert r_rv.status_code == 200
    body = r_rv.json()
    assert body["snapshot_count"] == 1
    assert body["latest"]["contract"]["insurance_number"] == "54 010863 S 061"
    assert body["latest"]["values"]["projected_pension_eur"] == 3118.77
    assert body["latest"]["values"]["current_pension_entitlement_eur"] == 2757.29
    assert len(body["latest"]["renteninformationen"]) == 1

    r_provs = client.get("/api/versicherungen/providers")
    assert r_provs.status_code == 200
    provs = {p["id"]: p for p in r_provs.json()["providers"]}
    assert provs["rentenversicherung-bfa"]["implemented"] is True
    assert provs["rentenversicherung-bfa"]["insurance_number"] == "54 010863 S 061"
    assert provs["rentenversicherung-bfa"]["projected_pension_eur"] == 3118.77
    assert provs["rentenversicherung-bfa"]["current_pension_entitlement_eur"] == 2757.29
    assert provs["rentenversicherung-bfa"]["earnings_points"] == 64.847


def test_huk_overview_documents_patch_and_rescan(tmp_path: Path) -> None:
    import json

    home = _make_isolated_home(tmp_path)
    huk_docs_dir = tmp_path / "huk_docs"
    huk_docs_dir.mkdir(parents=True)
    (huk_docs_dir / "rechnung_2027.pdf").write_bytes(b"%PDF-1.4\n%huk2027\n")
    (huk_docs_dir / "alt_2024.pdf").write_bytes(b"%PDF-1.4\n%alt2024\n")

    vers_dir = home / "data" / "versicherungen"
    vers_dir.mkdir(parents=True, exist_ok=True)
    overview = {
        "schema_version": 1,
        "provider_id": "huk",
        "name": "HUK24 (KFZ)",
        "full_name": "HUK24 AG – Kraftfahrtversicherung",
        "status": "Aktiv",
        "source_root": str(huk_docs_dir),
        "as_of_date": "2026-11-18",
        "valid_from": "2027-01-01",
        "updated_at": "2026-12-27T15:05:00+00:00",
        "vehicle": {"make": "BMW", "license_plate": "M-DC 8303"},
        "contract": {
            "policy_number": "668/186930-Z",
            "annual_contribution_eur": 507.48,
            "sf_liability_2027": "SF 18",
            "sf_kasko_2027": "SF 29",
            "telematik_bonus_pct": 16,
        },
        "contribution_history": [],
        "planned_updates": [],
    }
    docs_payload = {
        "schema_version": 1,
        "provider_id": "huk",
        "provider_name": "HUK24 (KFZ)",
        "source_root": str(huk_docs_dir),
        "updated_at": "2026-12-27T15:05:00+00:00",
        "documents": [
            {
                "doc_id": "huk_doc_1",
                "filename": "rechnung_2027.pdf",
                "source_path": str(huk_docs_dir / "rechnung_2027.pdf"),
                "doc_date": "2026-11-18",
                "category": "beitragsrechnung",
                "doc_type": "beitragsrechnung",
                "important": True,
                "title": "Beitragsrechnung 2027",
                "summary": "507,48 EUR",
                "notes": "",
            },
            {
                "doc_id": "huk_doc_2",
                "filename": "alt_2024.pdf",
                "source_path": str(huk_docs_dir / "alt_2024.pdf"),
                "doc_date": "2024-11-01",
                "category": "altvertrag",
                "doc_type": "beitragsrechnung",
                "important": False,
                "title": "Altrechnung 2024",
                "summary": "Altvertrag",
                "notes": "",
            },
        ],
    }
    (vers_dir / "huk_overview.json").write_text(json.dumps(overview), encoding="utf-8")
    (vers_dir / "huk_documents.json").write_text(json.dumps(docs_payload), encoding="utf-8")

    client = TestClient(create_app(home_dir=home))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "/static/huk.js?v=" in r_index.text
    assert "list-view-ins-huk" in r_index.text
    assert "list-view-huk-dokumente" in r_index.text
    assert "list-view-huk-update" in r_index.text

    r_ov = client.get("/api/versicherungen/huk")
    assert r_ov.status_code == 200
    assert r_ov.json()["contract"]["policy_number"] == "668/186930-Z"
    assert r_ov.json()["important_documents"] == 1
    assert r_ov.json()["total_documents"] == 2

    r_imp = client.get("/api/versicherungen/huk/documents", params={"important_only": "true"})
    assert r_imp.status_code == 200
    assert r_imp.json()["filtered_count"] == 1
    assert r_imp.json()["documents"][0]["doc_id"] == "huk_doc_1"

    r_patch = client.patch("/api/versicherungen/huk/documents/huk_doc_2", json={"important": True, "notes": "geprüft"})
    assert r_patch.status_code == 200
    assert r_patch.json()["important_count"] == 2

    (huk_docs_dir / "nachtrag_2027.pdf").write_bytes(b"%PDF-1.4\n%nachtrag\n")
    r_scan = client.post("/api/versicherungen/huk/documents/rescan")
    assert r_scan.status_code == 200
    assert r_scan.json()["added"] == 1
    assert r_scan.json()["total_count"] == 3

    r_file = client.get("/api/versicherungen/huk/file/rechnung_2027.pdf")
    assert r_file.status_code == 200
    assert r_file.content.startswith(b"%PDF-1.4")

    r_provs = client.get("/api/versicherungen/providers")
    provs = {p["id"]: p for p in r_provs.json()["providers"]}
    assert provs["huk"]["implemented"] is True
    assert provs["huk"]["annual_contribution_eur"] == 507.48
    assert provs["huk"]["license_plate"] == "M-DC 8303"

