"""Automated core tests for the Home-Office Index Client domain."""

from __future__ import annotations

import json
from pathlib import Path

import pymupdf
import pytest

from core.command_handler import CommandHandler


def _make_pdf(path: Path, text: str) -> Path:
    """Create a minimal PDF with embedded text (or empty image-only page if text is empty)."""
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _setup_env(tmp_path: Path) -> tuple[CommandHandler, Path, Path]:
    """Create isolated HOME_OFFICE_HOME with Scan/, Documents/, done/, deleted/."""
    home = tmp_path / "home"
    scan_root = tmp_path / "Scan"
    target_root = tmp_path / "Documents"
    backup_dir = scan_root / "done"
    trash_dir = scan_root / "deleted"

    for sub in (
        "Aerzte",
        "Arbeit/14 - BMW/Personal",
        "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser",
        "Wohnung/Reichenhall",
        "Kfz",
        "Scan",
        "Zoom",
    ):
        (target_root / sub).mkdir(parents=True, exist_ok=True)
    scan_root.mkdir(parents=True, exist_ok=True)

    handler = CommandHandler(home_dir=home)
    resp = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_CONFIG_SAVE",
                "config": {
                    "scan_root": str(scan_root),
                    "target_root": str(target_root),
                    "backup_dir": str(backup_dir),
                    "trash_dir": str(trash_dir),
                    "ignored_dates": ["1970-01-01"],
                },
            })
        )
    )
    assert resp["ok"] is True
    return handler, scan_root, target_root


def test_folder_scan_multilevel_and_exclusion(tmp_path: Path) -> None:
    """Multi-level folders up to depth 4 are returned while excluded system folders are hidden."""
    handler, _, target_root = _setup_env(tmp_path)
    res = json.loads(handler.handle(json.dumps({"command": "IDX_FOLDERS"})))
    assert res["exists"] is True
    assert "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser" in res["paths"]
    assert "Arbeit/14 - BMW/Personal" in res["paths"]
    assert "Zoom" not in res["paths"]
    assert "Scan" not in res["paths"]

    # Create a new 3rd-level subfolder safely
    created = json.loads(
        handler.handle(json.dumps({"command": "IDX_FOLDER_CREATE", "relpath": "Steuer/2026/Spenden"}))
    )
    assert created["ok"] is True
    assert created["created"] is True
    assert (target_root / "Steuer" / "2026" / "Spenden").is_dir()

    # Path traversal must be rejected
    bad = json.loads(handler.handle(json.dumps({"command": "IDX_FOLDER_CREATE", "relpath": "../evil"})))
    assert "error" in bad


def test_xlsm_rules_capture_stop_and_year_placeholder(tmp_path: Path) -> None:
    """Seeded XLSM + extended rules support capture groups, stop_rules, and {year}."""
    handler, _, _ = _setup_env(tmp_path)

    # BMW Verdienstnachweis -> 3rd-level folder + month capture group
    bmw = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_RULE_TEST",
                "text": "BMW GROUP Verdienstnachweis für November 2026",
                "doc_date": "2026-11-30",
            })
        )
    )
    assert bmw["matched"] is True
    assert bmw["best"]["target_relpath"] == "Arbeit/14 - BMW/Personal"
    assert bmw["best"]["doc_name"] == "Verdienstnachweis"
    assert bmw["best"]["doc_sub_name"] == "November"

    # Heidi Suri stop_rules overrides other keywords like Allianz
    heidi = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_RULE_TEST",
                "text": "Heidi Suri Allianz Versicherung Rechnung",
            })
        )
    )
    assert heidi["matched"] is True
    assert heidi["best"]["target_relpath"] == "Heidi"
    assert heidi["best"]["stop_rules"] is True

    # Dynamic {year} placeholder
    spende = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_RULE_TEST",
                "text": "Zuwendungsbestätigung für Ihre Spende",
                "doc_date": "2025-12-15",
            })
        )
    )
    assert spende["matched"] is True
    assert spende["best"]["target_relpath"] == "Steuer/2025/Spende"


def test_analyze_execute_single_json_collision_and_undo(tmp_path: Path) -> None:
    """End-to-end analyze -> move to 3rd level -> single JSON -> collision _2 -> undo."""
    handler, scan_root, target_root = _setup_env(tmp_path)
    pdf_text = (
        "EVF Energieversorgung Filstal GmbH\n"
        "Rechnungsnummer: RE-2026-8812\n"
        "Kundennummer: KD-44901\n"
        "Datum: 18. November 2026\n"
        "Objekt: Weingärten Göppingen Wasser & Abwasser\n"
        "1. Grundpreis Wasser 1 Stk 45,00 €\n"
        "2. Verbrauch Frischwasser 120,50 €\n"
        "Gesamtbetrag: 165,50 EUR\n"
        "Fällig am: 05.12.2026\n"
        "IBAN: DE89 3704 0044 0532 0130 00\n"
    )
    _make_pdf(scan_root / "2026-11-20-scan1.pdf", pdf_text)

    analyzed = json.loads(
        handler.handle(json.dumps({"command": "IDX_ANALYZE", "filename": "2026-11-20-scan1.pdf"}))
    )
    assert analyzed["ok"] is True
    assert analyzed["default_date"] == "2026-11-18"
    assert analyzed["proposal"]["target_relpath"] == "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser"

    meta = analyzed["extracted_metadata"]
    assert meta["invoice_number"] == "RE-2026-8812"
    assert meta["customer_number"] == "KD-44901"
    assert meta["amount_total"] == pytest.approx(165.50)
    assert meta["due_date"] == "2026-12-05"
    assert meta["iban"] == "DE89370400440532013000"
    assert len(meta["line_items"]) >= 2

    # Execute move to 3rd-level folder
    moved = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_EXECUTE",
                "filename": "2026-11-20-scan1.pdf",
                "target_relpath": "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser",
                "doc_date": "2026-11-18",
                "doc_name": "EVF",
                "doc_sub_name": "Wasser",
                "tags": ["evf", "wasser"],
                "suggestion_source": "rule",
                "matched_rule_id": analyzed["proposal"]["matched_rule_id"],
                "extracted_metadata": meta,
            })
        )
    )
    assert moved["ok"] is True
    rec = moved["record"]
    expected_pdf = target_root / "Wohnung" / "Goeppingen Weingaerten" / "Wasser, Abwasser" / "2026-11-18-EVF-Wasser.pdf"
    assert expected_pdf.is_file()
    assert not (scan_root / "2026-11-20-scan1.pdf").exists()
    assert (scan_root / "done" / "2026-11-20-scan1.pdf").is_file()

    # Individual JSON file exists under data/index_client/documents/
    meta_file = tmp_path / "home" / "data" / "index_client" / "documents" / rec["meta_file"]
    assert meta_file.is_file()
    saved_json = json.loads(meta_file.read_text(encoding="utf-8"))
    assert saved_json["extracted_metadata"]["invoice_number"] == "RE-2026-8812"

    # Second identical target filename must resolve collision with _2
    _make_pdf(scan_root / "2026-11-20-scan2.pdf", pdf_text + " Kopie")
    moved2 = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_EXECUTE",
                "filename": "2026-11-20-scan2.pdf",
                "target_relpath": "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser",
                "doc_date": "2026-11-18",
                "doc_name": "EVF",
                "doc_sub_name": "Wasser",
            })
        )
    )
    assert moved2["record"]["collision_renamed"] is True
    assert moved2["record"]["target_filename"] == "2026-11-18-EVF-Wasser_2.pdf"

    # Undo first file -> restored to Scan/
    undone = json.loads(handler.handle(json.dumps({"command": "IDX_UNDO", "index_id": rec["index_id"]})))
    assert undone["ok"] is True
    assert undone["record"]["status"] == "undone"
    assert (scan_root / "2026-11-20-scan1.pdf").is_file()
    assert not expected_pdf.exists()


def test_similarity_learning_and_validate(tmp_path: Path) -> None:
    """After indexing one unknown document, a similar new PDF gets a similarity suggestion."""
    handler, scan_root, _ = _setup_env(tmp_path)
    _make_pdf(
        scan_root / "luchra_1.pdf",
        "LUCHRA Grundbesitz Verwaltung GmbH\nNebenkostenabrechnung Objekt Nord\nDatum: 10.10.2026",
    )
    res_exec = json.loads(
        handler.handle(
            json.dumps({
                "command": "IDX_EXECUTE",
                "filename": "luchra_1.pdf",
                "target_relpath": "Wohnung/Reichenhall",
                "doc_date": "2026-10-10",
                "doc_name": "Luchra",
                "doc_sub_name": "Nebenkosten",
            })
        )
    )
    assert res_exec["ok"] is True

    _make_pdf(
        scan_root / "luchra_2.pdf",
        "LUCHRA Grundbesitz Verwaltung GmbH\nNebenkostenabrechnung Objekt Nord\nDatum: 20.11.2026",
    )
    analyzed = json.loads(handler.handle(json.dumps({"command": "IDX_ANALYZE", "filename": "luchra_2.pdf"})))
    assert analyzed["proposal"]["source"] == "similarity"
    assert analyzed["proposal"]["target_relpath"] == "Wohnung/Reichenhall"
    assert analyzed["proposal"]["doc_name"] == "Luchra"

    # Global VALIDATE includes index client counts cleanly
    val = json.loads(handler.handle(json.dumps({"command": "VALIDATE"})))
    assert val["ok"] is True
    assert val["counts"]["index_inbox"] == 1
    assert val["counts"]["index_documents"] == 1
    assert val["counts"]["index_rules"] >= 45
