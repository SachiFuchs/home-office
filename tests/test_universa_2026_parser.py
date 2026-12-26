"""Unit and integration tests for deterministic uniVersa 2026+ parser and non-AI rules."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from core.command_handler import CommandHandler
from core.versicherungen.universa_rules import UniversaRules
from core.versicherungen.universa_settlement_parser import UniversaSettlementParser
from core.versicherungen.universa_table_reader import UniversaTableReader


def _draw_table_header(page: pymupdf.Page, title: str, y_title: float = 40.0) -> None:
    """Draw the exact uniVersa 2026+ landscape table header onto a PyMuPDF page."""
    if title:
        page.insert_text((57, y_title), title, fontsize=10)
    page.insert_text((635, 54), "Krankenversicherung: 03552252", fontsize=8)
    cols_row1 = [
        (61, "Beleg-"), (109, "Belegbezeichnung"), (204, "Behandlung/Bezug/"),
        (293, "Rechnungs-"), (361, "Tarif"), (406, "Rechnungs-"),
        (471, "korrigiert"), (531, "zurück-"), (580, "erstattungs-"),
        (641, "tariflicher"), (699, "Selbstbe-"), (751, "Erstattungs-"),
    ]
    cols_row2 = [
        (57, "nummer"), (223, "Zeitraum"), (302, "betrag"), (417, "anteil"),
        (531, "gestellt"), (592, "fähig"), (639, "Eigenanteil"), (699, "teiligung"), (760, "betrag"),
    ]
    for x, txt in cols_row1:
        page.insert_text((x, 81), txt, fontsize=7.5)
    for x, txt in cols_row2:
        page.insert_text((x, 90), txt, fontsize=7.5)


def _make_universa_pdf(
    path: Path,
    *,
    settlement_no: str,
    date_de: str,
    p1_lines: list[str],
    rows: list[list[tuple[float, str]]],
    bre_lines: list[str] | None = None,
) -> Path:
    """Create a synthetic uniVersa 2026+ PDF matching the real coordinate layout."""
    doc = pymupdf.open()
    p0 = doc.new_page(width=595.3, height=841.9)
    y = 120.0
    for ln in [
        f"Nürnberg, den {date_de}",
        f"Ihre Leistungsabrechnung {settlement_no} ist fertig",
        "Versicherungsnummer 03552252",
        *p1_lines,
        "Freundliche Grüße aus Nürnberg",
        "IBAN: DE44 7608 0040 0201 6965 00",
    ]:
        p0.insert_text((56, y), ln, fontsize=9)
        y += 14.0

    p1 = doc.new_page(width=841.9, height=595.3)
    _draw_table_header(p1, f"Detaillierte Erläuterung zur Leistungsabrechnung {settlement_no} vom {date_de}")
    p1.insert_text((56, 110), "Max Mustermann, geb. 01.08.1963", fontsize=8)
    y = 134.0
    for row in rows:
        for x, txt in row:
            p1.insert_text((x, y), txt, fontsize=7.5)
        y += 14.0
    p1.insert_text((349, 544), "Seite 1", fontsize=7.5)
    p1.insert_text((709, 544), "alle Beträge in EUR", fontsize=7.5)

    if bre_lines:
        p2 = doc.new_page(width=595.3, height=841.9)
        y = 92.0
        for ln in bre_lines:
            p2.insert_text((51, y), ln, fontsize=9)
            y += 14.0

    doc.save(str(path))
    doc.close()
    return path


def test_universa_parser_and_rules_deductible_and_annotations(tmp_path: Path) -> None:
    """Verify deterministic parsing of Selbstbeteiligung, soft hyphens, and 400/425/430 notes."""
    pdf_path = _make_universa_pdf(
        tmp_path / "20260403_Leistungsinformationen.pdf",
        settlement_no="R/26/9",
        date_de="2. April 2026",
        p1_lines=["Ihren Leistungsantrag haben wir bearbeitet."],
        rows=[
            [(56, "B/26/11"), (95, "Rezept/Quittung"), (247, "26.02.2026"), (318, "30,74"),
             (356, "uTP300"), (434, "30,74"), (605, "30,74"), (719, "30,74"), (783, "0,00")],
            [(95, "425:"), (123, "Tarifwechsel mit Wartezeiten.")],
            [(95, "430:"), (123, "Selbstbeteiligung bis zur im ur\u00ad")],
            [(123, "sprünglichen Tarif vereinbarten Höhe.")],
            [(56, "B/26/13"), (95, "Rezept/Quittung"), (247, "10.03.2026"), (318, "37,28"),
             (356, "uTP300"), (434, "37,28"), (605, "37,28"), (719, "37,28"), (783, "0,00")],
            [(95, "Information zur Position DEKRISTOL 20.000 I.E.")],
            [(95, "400:"), (123, "Für dieses Präparat gibt es ein Generikum.")],
            [(56, "Gesamtsumme für Max Mustermann"), (318, "68,02"), (665, "2026:"), (719, "68,02"), (783, "0,00")],
            [(56, "Gesamtsumme:"), (318, "68,02"), (575, "Leistung gemäß versicherter Tarife"), (783, "0,00")],
            [(575, "Auszahlungsbetrag")],
        ],
    )

    parsed = UniversaSettlementParser().parse_file(pdf_path)
    assert parsed is not None
    assert parsed["settlement_number"] == "R/26/9"
    assert parsed["doc_date"] == "2026-04-02"
    assert len(parsed["positions"]) == 2
    assert parsed["positions"][0]["annotations"][1]["text"] == "Selbstbeteiligung bis zur im ursprünglichen Tarif vereinbarten Höhe."
    assert parsed["positions"][1]["annotations"][0]["code"] == "400"
    assert parsed["positions"][1]["annotations"][0]["title"] == "Information zur Position DEKRISTOL 20.000 I.E."

    applied = UniversaRules().apply(parsed)
    s = applied["settlement"]
    assert s["status"] == "deductible"
    assert s["reconciled"] is True
    assert s["submitted_amount"] == 68.02
    assert s["reimbursed_amount"] == 0.0
    assert s["own_share"] == 68.02
    assert s["deductible_amount"] == 68.02
    assert "deductible_applied" in s["rule_flags"]
    assert "tariff_change_waiting_period" in s["rule_flags"]
    assert "generic_hint" in s["rule_flags"]
    assert applied["needs_review"] is False


def test_universa_storno_goae_direct_payout_and_bre_rules(tmp_path: Path) -> None:
    """Verify Storno+Nachbearbeitung own-share accuracy, GOAE correction, 485 direct payout, and BRE."""
    pdf_storno = _make_universa_pdf(
        tmp_path / "20260609_storno.pdf",
        settlement_no="R/26/13",
        date_de="8. Juni 2026",
        p1_lines=[
            "wir überweisen heute 2.849,39 EUR.",
            "IBAN: DE77XXXXXXXXXXXXXX5002 Mustermann, Max",
            "IBAN: DE55XXXXXXXXXXXXXX3508 Grillparzer Apotheke",
        ],
        rows=[
            [(56, "B/26/16"), (95, "T. Drosch"), (247, "20.04.2026"), (315, "-474,85"),
             (356, "uTP300"), (432, "-474,85"), (493, "-29,37"), (546, "-445,48"), (612, "0,00"), (783, "0,00")],
            [(95, "Storno und Nachbearbeitung")],
            [(123, "Der ursprüngliche Beleg wurde storniert und erneut bearbeitet.")],
            [(247, "20.04.2026"), (318, "474,85"), (356, "uTP300"), (434, "474,85"),
             (495, "29,37"), (605, "445,48"), (719, "24,96"), (775, "420,52")],
            [(95, "Zu Ihrer Information")],
            [(123, "Nummer 5140(A) Keine selbstständige Leistung.")],
            [(56, "B/26/18"), (95, "Rezept/Quittung"), (247, "14.04.2026"), (312, "2.428,87"),
             (356, "uTP300"), (428, "2.428,87"), (599, "2.428,87"), (770, "2.428,87")],
            [(95, "485:"), (123, "Dieser Betrag wurde direkt an den Rechnungssteller überwiesen.")],
            [(56, "Gesamtsumme für Max Mustermann"), (311, "2.903,72"), (665, "2026:"), (719, "24,96"), (769, "2.849,39")],
            [(56, "Gesamtsumme:"), (311, "2.903,72"), (575, "Leistung gemäß versicherter Tarife"), (769, "2.849,39")],
            [(575, "Auszahlungsbetrag"), (770, "2.849,39")],
        ],
    )
    applied = UniversaRules().apply(UniversaSettlementParser().parse_file(pdf_storno))
    s = applied["settlement"]
    assert s["reconciled"] is True
    assert s["status"] == "partial"
    assert s["own_share"] == 54.33
    assert len(s["positions"]) == 3
    assert s["positions"][0]["is_cancellation"] is True
    assert s["positions"][1]["is_continuation"] is True
    assert s["positions"][1]["receipt_number"] == "B/26/16"
    assert "direct_payout" in s["rule_flags"]
    assert "goae_correction" in s["rule_flags"]
    assert "cancellation_reprocessed" in s["rule_flags"]
    assert "Grillparzer Apotheke" in (applied["notes"] or "")
    assert applied["needs_review"] is True

    # BRE attachment test
    pdf_bre = _make_universa_pdf(
        tmp_path / "20260519_bre.pdf",
        settlement_no="R/26/11",
        date_de="18. Mai 2026",
        p1_lines=["Ihren Leistungsantrag haben wir bearbeitet."],
        rows=[
            [(56, "B/26/16"), (95, "T. Drosch"), (247, "20.04.2026"), (318, "474,85"),
             (356, "uTP300"), (434, "474,85"), (495, "29,37"), (548, "445,48"), (612, "0,00"), (783, "0,00")],
            [(95, "494:"), (123, "Bitte vergleichen Sie hierzu die Information zur Beitragsrückerstattung.")],
            [(56, "Gesamtsumme:"), (318, "474,85"), (575, "Leistung gemäß versicherter Tarife"), (783, "0,00")],
            [(575, "Auszahlungsbetrag")],
        ],
        bre_lines=[
            "Beitragsrückerstattung (BRE)",
            "Mögliche Erstattung 2026: 420,52 EUR",
            "Voraussichtliche BRE 2026: 2.164,93 EUR",
        ],
    )
    applied_bre = UniversaRules().apply(UniversaSettlementParser().parse_file(pdf_bre))
    assert applied_bre["settlement"]["status"] == "open"
    assert applied_bre["settlement"]["annotations"][0]["expected_bre"] == 2164.93


def test_core_scan_save_reparse_and_position_search(tmp_path: Path) -> None:
    """Verify INS_SCAN, position search in INS_LIST, INS_SAVE preservation, reparse, and VALIDATE."""
    src_dir = tmp_path / "readonly_universa" / "Posteingang"
    src_dir.mkdir(parents=True)
    _make_universa_pdf(
        src_dir / "20261216_03552252_Leistungsinformationen_6546111.pdf",
        settlement_no="R/26/36",
        date_de="15. Dezember 2026",
        p1_lines=["Wir haben einen offenen Betrag in Höhe von 247,41 EUR verrechnet."],
        rows=[
            [(56, "B/26/58"), (95, "F. Klauschen"), (226, "13.11.-05.12.2026"), (318, "247,41"),
             (356, "uTP300"), (434, "247,41"), (605, "247,41"), (775, "247,41")],
            [(56, "Gesamtsumme:"), (318, "247,41"), (575, "Leistung gemäß versicherter Tarife"), (775, "247,41")],
            [(575, "Offene Forderung"), (770, "- 247,41")],
            [(575, "Auszahlungsbetrag")],
        ],
    )

    home = tmp_path / "home"
    handler = CommandHandler(home_dir=home)
    handler.handle(json.dumps({"command": "INS_CONFIG_SAVE", "provider": "universa", "source_root": str(tmp_path / "readonly_universa")}))
    scan = json.loads(handler.handle(json.dumps({"command": "INS_SCAN", "provider": "universa"})))
    assert scan["ok"] is True and scan["inserted"] == 1

    # Search by position receipt number and description
    found = json.loads(handler.handle(json.dumps({"command": "INS_LIST", "provider": "universa", "query": "B/26/58"})))
    assert found["total"] == 1
    doc = found["documents"][0]
    assert doc["doc_date"] == "2026-12-15"
    assert doc["settlement"]["offset_amount"] == 247.41
    assert doc["settlement"]["payout_amount"] == 0.0
    assert doc["settlement"]["positions"][0]["treatment_date_from"] == "2026-11-13"
    assert doc["settlement"]["positions"][0]["treatment_date_to"] == "2026-12-05"

    # INS_SAVE must preserve positions & annotations when updating user links
    saved = json.loads(handler.handle(json.dumps({
        "command": "INS_SAVE",
        "doc_id": doc["doc_id"],
        "settlement": {"aerzte_doc_id": "doc_1111222233334444", "transaction_id": "txn_1111222233334444"},
    })))
    assert saved["ok"] is True
    assert len(saved["document"]["settlement"]["positions"]) == 1
    assert saved["document"]["settlement"]["aerzte_doc_id"] == "doc_1111222233334444"

    # Reparse must keep manual links intact
    rescan = json.loads(handler.handle(json.dumps({"command": "INS_SCAN", "provider": "universa", "reparse": True})))
    assert rescan["ok"] is True
    got = json.loads(handler.handle(json.dumps({"command": "INS_GET", "doc_id": doc["doc_id"]})))
    assert got["document"]["settlement"]["aerzte_doc_id"] == "doc_1111222233334444"
    assert got["document"]["settlement"]["transaction_id"] == "txn_1111222233334444"

    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True


def test_period_cross_year_parsing() -> None:
    """Verify treatment date ranges crossing a calendar year boundary (Dec -> Jan)."""
    assert UniversaTableReader.parse_period("28.12.-04.01.2026") == ("2025-12-28", "2026-01-04")
    assert UniversaTableReader.parse_period("15.09.2026") == ("2026-09-15", "2026-09-15")


def test_real_2026_universa_abrechnungen_reconcile() -> None:
    """Smoke-verify any real 2026 uniVersa Leistungsabrechnungen on disk reconcile 100%."""
    root = Path(r"D:\Users\Sachindra\Documents\Versicherungen\uniVersa")
    if not root.is_dir():
        pytest.skip("Lokaler uniVersa-Ordner nicht vorhanden")
    candidates = sorted(root.rglob("2026*_Leistungsinformationen_*.pdf"))
    if not candidates:
        pytest.skip("Keine lokalen 2026 Leistungsinformationen-PDFs vorhanden")
    parser = UniversaSettlementParser()
    rules = UniversaRules()
    parsed_2026 = []
    for pdf in candidates:
        res = parser.parse_file(pdf, min_year=2026)
        if res is not None:
            applied = rules.apply(res)
            assert applied["settlement"]["reconciled"] is True, f"Abweichung in {pdf.name}"
            assert len(applied["settlement"]["positions"]) >= 1
            parsed_2026.append(applied["settlement"]["settlement_number"])
    if not parsed_2026:
        pytest.skip("Keine tabellarischen 2026 uniVersa-Leistungsabrechnungen lokal vorhanden")
    assert all(num.startswith("R/26/") for num in parsed_2026 if num)
