"""Tests for core.extraction pipeline and PDF invoice hint parsing."""

from decimal import Decimal
from pathlib import Path

from core.extraction.pdf_reader import extract_invoice_hints
from core.extraction.pipeline import iter_source_entries, process_directory


def test_extract_invoice_hints_parses_german_fields():
    sample = """
    Praxis Dr. Bernas
    Rechnungsnummer: 2025-4412
    Kunden-Nr.: K-88321
    Gesamtbetrag: EUR 1.234,56
    """
    hints = extract_invoice_hints(sample)
    assert hints["invoice_number"] == "2025-4412"
    assert hints["customer_number"] == "K-88321"
    assert hints["amount_total"] == Decimal("1234.56")


def test_pipeline_skips_zip_and_treats_dicom_as_unit(tmp_path: Path):
    (tmp_path / "2025-07-25-Honorar-DrBernas.pdf").write_bytes(b"%PDF-1.4 dummy")
    (tmp_path / "Rezepte.zip").write_bytes(b"PK\x03\x04")
    mrt_dir = tmp_path / "MRT DrZenta Archillessehne"
    (mrt_dir / "viewer").mkdir(parents=True)
    (mrt_dir / "viewer" / "index.html").write_text("<html></html>", encoding="utf-8")

    entries = iter_source_entries(tmp_path)
    names = [e.name for e in entries]
    assert "Rezepte.zip" not in names
    assert "2025-07-25-Honorar-DrBernas.pdf" in names
    assert "MRT DrZenta Archillessehne" in names
    assert len(entries) == 2

    json_out = tmp_path / ".json"
    metas = process_directory(tmp_path, extract_text=False, write_json_dir=json_out)
    assert len(metas) == 2
    assert (json_out / "2025-07-25__Rechnung__Dr-Bernas.json").exists()
