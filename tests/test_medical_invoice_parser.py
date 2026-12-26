"""Unit and integration tests for deterministic medical invoice parser, rules and Dokumenttyp."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest
from fastapi.testclient import TestClient

from core.aerzte.document_classifier import DocumentClassifier
from core.aerzte.medical_invoice_parser import MedicalInvoiceParser
from core.aerzte.medical_invoice_rules import MedicalInvoiceRules
from core.aerzte.medical_text_normalizer import MedicalTextNormalizer
from core.command_handler import CommandHandler
from web.app import create_app


def _make_pdf(path: Path, lines: list[tuple[float, float, str]]) -> Path:
    """Create a synthetic single-page PDF with exact (x, y, text) coordinates."""
    doc = pymupdf.open()
    page = doc.new_page(width=595.0, height=842.0)
    for x, y, txt in lines:
        page.insert_text((x, y), txt, fontsize=9)
    doc.save(str(path))
    doc.close()
    return path


def test_text_normalizer_dates_amounts_iban_repair_and_bic() -> None:
    """Verify German dates, amounts, factors, Mod-97 IBAN OCR repair and BIC cleanup."""
    assert MedicalTextNormalizer.parse_de_date("09.07.2026") == "2026-07-09"
    assert MedicalTextNormalizer.parse_de_date("22.05.2 6") == "2026-05-22"
    assert str(MedicalTextNormalizer.parse_amount("1.234,56 €")) == "1234.56"
    assert str(MedicalTextNormalizer.parse_amount("2 6.81")) == "26.81"
    assert MedicalTextNormalizer.parse_factor("2,300") == 2.3

    # Mod-97 valid IBAN & deterministic OCR repairs ('0E'/'SS'/'DEAO'/'AI')
    assert MedicalTextNormalizer.extract_and_repair_iban("IBAN: 0E31 SS04 0022 020S 4831 00") == (
        "DE31550400220205483100",
        True,
    )
    assert MedicalTextNormalizer.extract_and_repair_iban("IBAN DEAO 6105 0000 0049 0990 27") == (
        "DE40610500000049099027",
        True,
    )
    assert MedicalTextNormalizer.clean_bic("G0PSDE6GXXX") == "GOPSDE6GXXX"


def test_synthetic_medical_invoice_full_extraction_and_rules(tmp_path: Path) -> None:
    """Verify full extraction of Arzt, Bank, Patienten-/Rechnungsnr., Positionen, Diagnose & Regeln."""
    pdf = _make_pdf(
        tmp_path / "2026-09-17-Honorar-Beispiel.pdf",
        [
            (55, 40, "Dr. med. Maria Muster"),
            (55, 55, "Hautarztpraxis"),
            (55, 70, "Musterstr. 12, 80335 München"),
            (55, 110, "Patient: Max Mustermann, geb.: 01.08.1963"),
            (55, 125, "Patientennummer: PAT-4711"),
            (360, 110, "Rechnungsnummer: 2026-9001"),
            (360, 125, "Rechnungsdatum: 17.09.2026"),
            (55, 160, "Diagnose(n): Nävuszellnävi; Hautkrebsvorsorge"),
            (55, 200, "Datum"), (120, 200, "Anz."), (160, 200, "Ziffer"),
            (210, 200, "Bezeichnung"), (430, 200, "Faktor"), (500, 200, "Betrag"),
            (55, 220, "14.07.26"), (125, 220, "1"), (160, 220, "1"),
            (210, 220, "Beratung, auch mittels Fernsprecher"), (430, 220, "3,500"), (500, 220, "16,32"),
            (125, 236, "1"), (160, 236, "7"),
            (210, 236, "Untersuchung Organsystem Haut"), (430, 236, "2,300"), (500, 236, "21,45"),
            (210, 258, "Zu zahlender Betrag:"), (480, 258, "EUR"), (505, 258, "37,77"),
            (55, 290, "Bitte überweisen Sie innerhalb von 30 Tagen."),
            (55, 760, "Bankverbindung: Dr. med. Maria Muster"),
            (55, 774, "Kreissparkasse München Starnberg Ebersberg (BIC BYLADEM1KMS)"),
            (55, 788, "IBAN: DE97 7025 0150 0028 0337 28"),
        ],
    )

    parsed = MedicalInvoiceParser().parse_file(pdf)
    applied = MedicalInvoiceRules().apply(parsed, fallback_stem=pdf.stem)

    assert applied["doc_type"] == "invoice"
    assert applied["doc_date"] == "2026-09-17"
    assert applied["needs_review"] is False
    assert applied["issuer"]["name"] == "Dr. med. Maria Muster"
    assert applied["issuer"]["address"] == "Musterstr. 12, 80335 München"
    assert applied["issuer"]["iban"] == "DE97702501500028033728"
    assert applied["issuer"]["bic"] == "BYLADEM1KMS"
    assert applied["issuer"]["bank_name"] == "Kreissparkasse München Starnberg Ebersberg"

    inv = applied["invoice"]
    assert inv["patient_number"] == "PAT-4711"
    assert inv["invoice_number"] == "2026-9001"
    assert inv["invoice_date"] == "2026-09-17"
    assert inv["due_date"] == "2026-10-17"
    assert inv["amount_total"] == 37.77
    assert inv["reconciled"] is True
    assert inv["diagnoses"] == ["Nävuszellnävi", "Hautkrebsvorsorge"]
    assert len(inv["positions"]) == 2
    assert inv["positions"][0]["date"] == "2026-07-14"
    assert inv["positions"][0]["factor"] == 3.5
    assert inv["positions"][1]["date"] == "2026-07-14"  # carried down from row 1
    assert "elevated_factor" in inv["rule_flags"]
    assert "due_date_estimated" in inv["rule_flags"]


def test_classifier_doc_types_and_ocr_missing_scan(tmp_path: Path) -> None:
    """Verify Dokumenttyp detection across invoices, prescriptions, lab results, reports and empty scans."""
    classifier = DocumentClassifier()
    empty_inv = tmp_path / "2026-10-16-DR Schmid-Honorar.pdf"
    doc = pymupdf.open()
    doc.new_page()
    doc.save(str(empty_inv))
    doc.close()

    res_empty = classifier.classify(empty_inv, empty_inv.name)
    assert res_empty["doc_type"] == "invoice"
    assert res_empty["needs_review"] is True
    assert "ocr_required" in res_empty["invoice"]["rule_flags"]

    rezept = tmp_path / "Rezepte" / "2026-05-02-DrHundegger-Rezept.pdf"
    rezept.parent.mkdir()
    _make_pdf(rezept, [(50, 50, "Privatrezept Rp. Cortiment")])
    assert classifier.classify(rezept, "Rezepte/2026-05-02-DrHundegger-Rezept.pdf")["doc_type"] == "prescription"

    labor_befund = tmp_path / "2026-10-15-Hundegger-Labordaten.pdf"
    _make_pdf(labor_befund, [(50, 50, "Laborbefund Endbefund CRP < 0,5 mg/dl")])
    assert classifier.classify(labor_befund, labor_befund.name)["doc_type"] == "lab_result"

    arztbrief = tmp_path / "2026-09-18-Dr Hundegger-Arztbrief.pdf"
    _make_pdf(arztbrief, [(50, 50, "Sehr geehrte Kollegin, wir berichten über unseren Patienten.")])
    assert classifier.classify(arztbrief, arztbrief.name)["doc_type"] == "report"


def test_core_scan_reparse_search_and_web_api_flow(tmp_path: Path) -> None:
    """Verify DOCS_SCAN, search by diagnosis/position, DOCS_SAVE, reparse preservation & Web API."""
    src_dir = tmp_path / "readonly_aerzte"
    src_dir.mkdir()
    pdf_path = _make_pdf(
        src_dir / "2026-06-18-Dr Hundegger-Rechung.pdf",
        [
            (50, 30, "Calcumed GmbH"),
            (50, 50, "Rechnungsstellung erfolgt im Auftrag von"),
            (50, 64, "Dr. med. Katja Hundegger"),
            (50, 78, "Gastroenterologin"),
            (50, 92, "Am Harras 2"),
            (50, 106, "81373 München"),
            (400, 64, "Datum: 18.06.2026"),
            (400, 78, "Rechnung-Nr: 550-696/26"),
            (50, 140, "Diagnosen:"),
            (50, 154, "Colitis ulcerosa"),
            (50, 180, "Datum"), (125, 180, "Ziffer"), (170, 180, "Beschreibung"),
            (450, 180, "Faktor"), (510, 180, "Betrag"),
            (50, 198, "11.02.2026"), (125, 198, "A275"), (170, 198, "Infusion mit monoklonalen Antikörpern"),
            (450, 198, "2,300"), (510, 198, "48,26 €"),
            (125, 214, "56"), (170, 214, "Verweilgebühr, je 30 min."),
            (450, 214, "1,800"), (510, 214, "18,89 €"),
            (400, 240, "Rechnungsbetrag:"), (510, 240, "67,15 €"),
            (50, 760, "Dr. med. Katja Hundegger, IBAN: DE36 7004 0041 0255 4830 00, Commerzbank München"),
        ],
    )
    orig_bytes = pdf_path.read_bytes()

    home = tmp_path / "home"
    handler = CommandHandler(home_dir=home)
    handler.handle(json.dumps({"command": "DOCS_CONFIG_SAVE", "source_root": str(src_dir)}))
    scan = json.loads(handler.handle(json.dumps({"command": "DOCS_SCAN"})))
    assert scan["ok"] is True and scan["inserted"] == 1
    assert list(src_dir.iterdir()) == [pdf_path] and pdf_path.read_bytes() == orig_bytes

    # Query by diagnosis and by GOAE position name
    by_diag = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST", "query": "Colitis ulcerosa"})))
    assert by_diag["total"] == 1
    by_pos = json.loads(handler.handle(json.dumps({"command": "DOCS_LIST", "query": "Verweilgebühr"})))
    assert by_pos["total"] == 1
    doc = by_pos["documents"][0]
    assert doc["doc_type"] == "invoice"
    assert doc["issuer"]["name"] == "Dr. med. Katja Hundegger"
    assert doc["issuer"]["billing_service"] == "Calcumed GmbH"
    assert doc["invoice"]["reconciled"] is True

    # User updates payment_status & billing_status -> positions must remain intact
    saved = json.loads(handler.handle(json.dumps({
        "command": "DOCS_SAVE",
        "doc_id": doc["doc_id"],
        "billing_status": "submitted",
        "invoice": {"payment_status": "paid", "transaction_id": "txn_1111222233334444"},
    })))
    assert saved["ok"] is True
    assert len(saved["document"]["invoice"]["positions"]) == 2
    assert saved["document"]["invoice"]["payment_status"] == "paid"

    # Web API reparse must keep user workflow edits
    client = TestClient(create_app(home_dir=home))
    r_reparse = client.post("/api/aerzte/scan", json={"reparse": True})
    assert r_reparse.status_code == 200
    r_doc = client.get(f"/api/aerzte/documents/{doc['doc_id']}")
    assert r_doc.status_code == 200
    got_doc = r_doc.json()["document"]
    assert got_doc["billing_status"] == "submitted"
    assert got_doc["invoice"]["payment_status"] == "paid"
    assert got_doc["invoice"]["transaction_id"] == "txn_1111222233334444"

    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True


@pytest.mark.parametrize(
    ("relpath", "expected_doctor", "expected_inv_no", "expected_total", "min_positions", "expect_diag"),
    [
        ("2026-07-09-DR Schmid-Honorar.pdf", "Schmid", "17070-247907", 497.16, 15, False),
        ("2026-03-20-DrSchmid-Honorar Zahnreinigung.pdf", "Schmid", "17070-244058", 257.37, 7, False),
        ("2025-09-16-Honorar-Salomon.pdf", "Salomon", "19408", 148.07, 3, True),
        ("2026-09-17-Honorar-Salomon.pdf", "Salomon", "20261179", 148.08, 3, True),
        ("2026-04-29-Honorar-DrStaber.pdf", "Staber", "26MUP0044843", 38.80, 4, False),
        ("2026-09-23-Dr Staber-Labor.pdf", "Staber", "26MUP0094808", 22.71, 2, False),
        ("2026-06-18-Dr Hundegger-Rechung.pdf", "Hundegger", "550-696/26", 287.53, 35, True),
        ("2026-07-27-Dr Hundegger-Rechnung.pdf", "Hundegger", "550-871/26", 147.08, 15, True),
        ("2026-06-19-DrBernas-Rechnung.pdf", "Bernas", "416/26", 160.48, 10, True),
        ("2026-07-24-Dr Bernas-Rechnung.pdf", "Bernas", "530/26", 88.92, 6, True),
        ("2026-03-24-Eckstein-Rechnung.pdf", "Eckstein", "2026/93", 23.77, 3, True),
        ("2026-04-20-Honorar-DrFrank.pdf", "DOC-da!", "RE-246-2026", 474.85, 12, True),
        ("2026-10-15-LMU-Labor.pdf", "LMU", "E-26-027218", 432.33, 3, False),
    ],
)
def test_real_2025_2026_preferred_invoices_reconcile(
    relpath: str,
    expected_doctor: str,
    expected_inv_no: str,
    expected_total: float,
    min_positions: int,
    expect_diag: bool,
) -> None:
    """Verify real 2025/2026 preferred doctor invoices extract & reconcile 100% read-only."""
    pdf = Path(r"D:\Users\Sachindra\Documents\Aerzte") / relpath
    if not pdf.is_file():
        pytest.skip(f"Lokale Testrechnung nicht vorhanden: {relpath}")

    res = DocumentClassifier().classify(pdf, relpath)
    assert res["doc_type"] == "invoice"
    assert expected_doctor.lower() in str((res.get("issuer") or {}).get("name") or "").lower()
    assert (res.get("issuer") or {}).get("iban") is not None
    inv = res["invoice"]
    assert inv["invoice_number"] == expected_inv_no
    assert inv["amount_total"] == expected_total
    assert inv["reconciled"] is True
    assert len(inv["positions"]) >= min_positions
    if expect_diag:
        assert inv["diagnosis"]
