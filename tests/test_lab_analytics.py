"""Tests for Aerzte lab analytics (canonicalization, pivot matrix, and API endpoint)."""

from __future__ import annotations

import json
from pathlib import Path

from fastapi.testclient import TestClient

from core.aerzte.lab_analytics import build_lab_matrix, canonicalize_parameter
from web.app import create_app


def test_canonicalize_parameter_synonyms_and_units() -> None:
    assert canonicalize_parameter("C-reaktives Protein (CRP)", "mg/L", "Entzündung") == ("CRP", "Entzündung")
    assert canonicalize_parameter("CRP", "mg/l", "Entzündung") == ("CRP", "Entzündung")
    assert canonicalize_parameter("Alanin-Aminotransferase (ALT/GPT)", "U/L", "Leber") == ("GPT (ALT)", "Leber")
    assert canonicalize_parameter("ALAT (GPT)", "U/l", "Leber") == ("GPT (ALT)", "Leber")
    assert canonicalize_parameter("Gamma-GT", "U/l", "Leber") == ("GGT", "Leber")
    assert canonicalize_parameter("HbA1c (immunologisch)", "%", "Stoffwechsel") == ("HbA1c (%)", "Stoffwechsel")
    assert canonicalize_parameter("HbA1c (IFCC)", "mmol/mol", "Stoffwechsel") == ("HbA1c (IFCC, mmol/mol)", "Stoffwechsel")
    assert canonicalize_parameter("Lymphozyten", "%", "Differentialblutbild") == ("Lymphozyten (%)", "Differentialblutbild")
    assert canonicalize_parameter("Lymphozyten absolut", "G/l", "Differentialblutbild") == (
        "Lymphozyten (absolut)",
        "Differentialblutbild",
    )


def test_build_lab_matrix_pivot_dedup_and_filters(tmp_path: Path) -> None:
    lab_path = tmp_path / "lab_values.jsonl"
    docs_path = tmp_path / "documents.jsonl"

    docs = [
        {"doc_id": "doc_1", "doc_type": "lab_result", "filename": "2024-01-10-Labor.pdf", "title": "Labor Jan 2024"},
        {"doc_id": "doc_2", "doc_type": "report", "filename": "2024-06-15-Arztbrief.pdf", "title": "Arztbrief Jun 2024"},
    ]
    docs_path.write_text("\n".join(json.dumps(d) for d in docs) + "\n", encoding="utf-8")

    labs = [
        {
            "lab_id": "l1",
            "doc_id": "doc_1",
            "date": "2024-01-10",
            "parameter": "C-reaktives Protein (CRP)",
            "value": "12.4",
            "numeric_value": 12.4,
            "unit": "mg/l",
            "reference_range": "< 5.0",
            "flag": "high",
            "category": "Entzündung",
            "doc_filename": "2024-01-10-Labor.pdf",
        },
        {
            "lab_id": "l2",
            "doc_id": "doc_2",
            "date": "2024-06-15",
            "parameter": "CRP",
            "value": "1.8",
            "numeric_value": 1.8,
            "unit": "mg/l",
            "reference_range": "< 5.0",
            "flag": "normal",
            "category": "Entzündung",
            "doc_filename": "2024-06-15-Arztbrief.pdf",
        },
        # Duplicate date/parameter where one is OCR text and one is numeric -> numeric must win
        {
            "lab_id": "l3",
            "doc_id": "doc_1",
            "date": "2024-01-10",
            "parameter": "TSH-basal",
            "value": "im Referenzbereich (OCR)",
            "numeric_value": None,
            "unit": "mU/l",
            "reference_range": "",
            "flag": "normal",
            "category": "Schilddrüse",
            "doc_filename": "2024-01-10-Labor.pdf",
        },
        {
            "lab_id": "l4",
            "doc_id": "doc_2",
            "date": "2024-01-10",
            "parameter": "Thyreotropin (TSH)",
            "value": "1.86",
            "numeric_value": 1.86,
            "unit": "mIU/L",
            "reference_range": "0.27 - 4.20",
            "flag": "normal",
            "category": "Schilddrüse",
            "doc_filename": "2024-06-15-Arztbrief.pdf",
        },
    ]
    lab_path.write_text("\n".join(json.dumps(r) for r in labs) + "\n", encoding="utf-8")

    matrix = build_lab_matrix(lab_path, docs_path, group_synonyms=True)
    assert [c["date"] for c in matrix["columns"]] == ["2024-01-10", "2024-06-15"]
    rows_by_param = {r["parameter"]: r for r in matrix["rows"]}
    assert set(rows_by_param.keys()) == {"CRP", "TSH"}
    assert rows_by_param["CRP"]["cells"]["2024-01-10"]["value"] == "12.4"
    assert rows_by_param["CRP"]["cells"]["2024-06-15"]["value"] == "1.8"
    assert rows_by_param["CRP"]["abnormal_count"] == 1
    assert rows_by_param["TSH"]["cells"]["2024-01-10"]["value"] == "1.86"

    # Filter on abnormal only
    abn = build_lab_matrix(lab_path, docs_path, group_synonyms=True, flag="abnormal")
    assert [r["parameter"] for r in abn["rows"]] == ["CRP"]

    # Filter on specific parameter
    only_tsh = build_lab_matrix(lab_path, docs_path, group_synonyms=True, parameters=["TSH"])
    assert [r["parameter"] for r in only_tsh["rows"]] == ["TSH"]
    assert [c["date"] for c in only_tsh["columns"]] == ["2024-01-10"]


def test_web_app_lab_matrix_endpoint_and_ui(tmp_path: Path) -> None:
    client = TestClient(create_app(home_dir=tmp_path))

    r_index = client.get("/")
    assert r_index.status_code == 200
    assert "nav-aerzte-labor-auswertung" in r_index.text
    assert "list-view-aerzte-labor" in r_index.text
    assert "details-view-aerzte-labor" in r_index.text
    assert "/static/lab_analytics.js" in r_index.text

    r_matrix = client.get("/api/aerzte/lab-matrix")
    assert r_matrix.status_code == 200
    data = r_matrix.json()
    assert "columns" in data
    assert "rows" in data
    assert "summary" in data
    assert data["summary"]["unique_dates"] >= 1
    assert data["summary"]["unique_parameters"] >= 1
