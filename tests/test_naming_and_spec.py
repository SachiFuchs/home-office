"""Tests for core.spec models and core.naming convention/normalizer."""

from datetime import UTC, date, datetime
from decimal import Decimal
from pathlib import Path

from core.naming.convention import format_canonical_filename, parse_existing_filename
from core.spec.document_types import DocType
from core.spec.models import HealthDocumentMeta, InvoiceDetails, InvoiceLineItem, Issuer


def test_canonical_naming_avoids_redundant_honorar_and_rezept():
    parsed = parse_existing_filename(Path("2025-07-25-Honorar-DrBernas.pdf"))
    assert parsed.doc_type == DocType.RECHNUNG
    assert parsed.doc_date == date(2025, 7, 25)
    assert parsed.issuer is not None and parsed.issuer.slug == "Dr-Bernas"
    assert format_canonical_filename(
        parsed.doc_date, parsed.doc_type, parsed.issuer, parsed.title, parsed.extension
    ) == "2025-07-25__Rechnung__Dr-Bernas.pdf"

    parsed_rx = parse_existing_filename(Path("2026-07-24-Dr Bermas-Rezept.pdf"))
    assert parsed_rx.doc_type == DocType.REZEPT
    assert parsed_rx.issuer is not None and parsed_rx.issuer.slug == "Dr-Bernas"
    assert format_canonical_filename(
        parsed_rx.doc_date, parsed_rx.doc_type, parsed_rx.issuer, parsed_rx.title, parsed_rx.extension
    ) == "2026-07-24__Rezept__Dr-Bernas.pdf"


def test_canonical_naming_keeps_meaningful_titles():
    parsed_med = parse_existing_filename(Path("2026-09-15-DrHundegger-Rezept Cortiment.pdf"))
    assert parsed_med.doc_type == DocType.REZEPT
    assert format_canonical_filename(
        parsed_med.doc_date, parsed_med.doc_type, parsed_med.issuer, parsed_med.title, parsed_med.extension
    ) == "2026-09-15__Rezept__Dr-Hundegger__Cortiment.pdf"

    parsed_mahnung = parse_existing_filename(Path("2019-11-28-Dr.Zenta-Mahnung.pdf"))
    assert parsed_mahnung.doc_type == DocType.RECHNUNG
    assert parsed_mahnung.doc_subtype == "mahnung"
    assert format_canonical_filename(
        parsed_mahnung.doc_date, parsed_mahnung.doc_type, parsed_mahnung.issuer, parsed_mahnung.title, parsed_mahnung.extension
    ) == "2019-11-28__Rechnung__Dr-Zenta__Mahnung.pdf"


def test_invalid_date_and_camera_filename_flagged_for_review():
    bad = parse_existing_filename(Path("1140-40-60-Arzt-Rechnung-Bauer.pdf"))
    assert bad.doc_date is None
    assert bad.date_precision == "unknown"
    assert any("invalid_date_prefix" in r for r in bad.review_reasons)
    assert format_canonical_filename(
        bad.doc_date, bad.doc_type, bad.issuer, bad.title, bad.extension
    ) == "0000-00-00__Rechnung__Dr-Bauer.pdf"

    cam = parse_existing_filename(Path("20260917_061151.jpg"), folder_hint="Rezepte")
    assert cam.doc_date == date(2026, 9, 17)
    assert cam.doc_type == DocType.REZEPT
    assert "camera_filename_needs_classification" in cam.review_reasons


def test_health_document_meta_json_roundtrip():
    meta = HealthDocumentMeta(
        doc_id="abc123def4567890",
        doc_type=DocType.RECHNUNG,
        doc_subtype="honorar",
        doc_date=date(2025, 7, 25),
        issuer=Issuer(name="Dr. Bernas", slug="Dr-Bernas"),
        source_relpath="2025-07-25-Honorar-DrBernas.pdf",
        canonical_filename="2025-07-25__Rechnung__Dr-Bernas.pdf",
        confidence=0.95,
        extracted_at=datetime(2026, 12, 5, 20, 0, tzinfo=UTC),
        invoice=InvoiceDetails(
            invoice_number="RE-2025-01",
            customer_number="KD-99",
            amount_total=Decimal("124.50"),
            line_items=[InvoiceLineItem(code="1", description="Beratung", factor=Decimal("2.3"), amount=Decimal("10.72"))],
        ),
    )
    raw = meta.model_dump_json()
    restored = HealthDocumentMeta.model_validate_json(raw)
    assert restored == meta
