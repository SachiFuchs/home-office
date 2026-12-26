"""Tests for PayPal CSV parser/ETL and 1-click Downloads folder CSV import."""

from __future__ import annotations

import base64
from pathlib import Path

from fastapi.testclient import TestClient

from core.banking.paypal_etl import PaypalEtl
from web.app import create_app
from web.core_bridge import CoreBridge

SAMPLE_PAYPAL_CSV_DE = (
    '"Datum","Uhrzeit","Zeitzone","Name","Typ","Status","Währung","Brutto","Gebühr","Netto",'
    '"Absender E-Mail-Adresse","Empfänger E-Mail-Adresse","Transaktionscode","Artikelbezeichnung"\n'
    '"18.12.2026","14:22:01","MEZ","Spotify AB","Abbuchung im Einzugsverfahren","Abgeschlossen",'
    '"EUR","-10,99","0,00","-10,99","user@example.com","billing@spotify.com","TXN-PP-001","Spotify Premium"\n'
    '"19.12.2026","09:10:00","MEZ","Max Mustermann","Zahlung erhalten","Abgeschlossen",'
    '"EUR","25,00","0,00","25,00","max@example.com","user@example.com","TXN-PP-002","Abendessen"\n'
    '"20.12.2026","11:00:00","MEZ","Shop XYZ","Express-Kaufzahlung","Ausstehend",'
    '"EUR","-49,90","0,00","-49,90","user@example.com","shop@xyz.de","TXN-PP-003","Bestellung 123"\n'
    '"20.12.2026","11:05:00","MEZ","Shop XYZ","Express-Kaufzahlung","Storniert",'
    '"EUR","-12,00","0,00","-12,00","user@example.com","shop@xyz.de","TXN-PP-004","Storniert"\n'
)

SAMPLE_DKB_CSV = (
    '"Girokonto";"DE12120300001020304050"\n'
    '"Zeitraum:";"01.12.2026 - 20.12.2026"\n'
    '"Kontostand vom 20.12.2026:";"1.234,56 €"\n'
    "\n"
    '"Buchungsdatum";"Wertstellung";"Status";"Zahlungspflichtige*r";"Zahlungsempfänger*in";'
    '"Verwendungszweck";"Umsatztyp";"IBAN";"Betrag (€)";"Gläubiger-ID";"Mandatsreferenz";"Kundenreferenz"\n'
    '"19.12.2026";"19.12.2026";"Gebucht";"Ich";"Bäckerei Müller";"Brötchen";"Ausgang";'
    '"DE99701500000000000099";"-4,80";"";"";"EREF-DKB-1"\n'
)


def test_paypal_csv_etl_and_idempotency(tmp_path: Path) -> None:
    csv_file = tmp_path / "Download.CSV"
    csv_file.write_text(SAMPLE_PAYPAL_CSV_DE, encoding="utf-8-sig")

    etl = PaypalEtl(tmp_path)
    res1 = etl.run(input_path=str(csv_file), include_pending=False)
    assert res1["ok"] is True
    assert res1["source"] == "paypal"
    assert res1["inserted"] == 2
    assert res1["skipped_pending"] == 1
    assert res1["skipped_duplicate"] == 0
    assert len(res1["auto_created_accounts"]) == 1

    # Second run must be idempotent
    res2 = etl.run(input_path=str(csv_file), include_pending=False)
    assert res2["inserted"] == 0
    assert res2["skipped_duplicate"] == 2
    assert res2["skipped_pending"] == 1


def test_downloads_folder_classification_and_import(tmp_path: Path) -> None:
    downloads = tmp_path / "Downloads"
    downloads.mkdir()
    (downloads / "Umsatzliste_2026.csv").write_text(SAMPLE_DKB_CSV, encoding="utf-8-sig")
    (downloads / "Download_PayPal.csv").write_text(SAMPLE_PAYPAL_CSV_DE, encoding="utf-8-sig")
    (downloads / "unrelated.csv").write_text("col1,col2\n1,2\n", encoding="utf-8")

    bridge = CoreBridge(home_dir=tmp_path)
    dkb_files = bridge.list_downloads_csvs("dkb", downloads_dir=downloads)
    pp_files = bridge.list_downloads_csvs("paypal", downloads_dir=downloads)
    sskm_files = bridge.list_downloads_csvs("sskm", downloads_dir=downloads)

    assert [f["name"] for f in dkb_files] == ["Umsatzliste_2026.csv"]
    assert [f["name"] for f in pp_files] == ["Download_PayPal.csv"]
    assert sskm_files == []

    pp_res = bridge.import_from_downloads("paypal", downloads_dir=downloads)
    assert pp_res["inserted"] == 2
    assert pp_res["source"] == "paypal"

    dkb_res = bridge.import_from_downloads("dkb", downloads_dir=downloads)
    assert dkb_res["inserted"] == 1
    assert dkb_res["source"] == "dkb"


def test_paypal_direct_upload_endpoint(tmp_path: Path) -> None:
    client = TestClient(create_app(home_dir=tmp_path))
    encoded = base64.b64encode(SAMPLE_PAYPAL_CSV_DE.encode("utf-8")).decode("ascii")

    resp = client.post(
        "/api/import/paypal/etl",
        json={
            "filename": "paypal_export.csv",
            "content_base64": encoded,
            "include_pending": False,
            "dry_run": False,
        },
    )
    assert resp.status_code == 200
    body = resp.json()
    assert body["etl_result"]["inserted"] == 2
    assert body["etl_result"]["source"] == "paypal"
