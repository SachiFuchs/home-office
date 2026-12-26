"""FastAPI web API tests for the Home-Office Index Client endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pymupdf
from fastapi.testclient import TestClient

from web.app import create_app


def _make_pdf(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    doc = pymupdf.open()
    page = doc.new_page()
    if text:
        page.insert_text((50, 72), text, fontsize=11)
    doc.save(str(path))
    doc.close()
    return path


def _setup_client(tmp_path: Path) -> tuple[TestClient, Path, Path]:
    home = tmp_path / "home"
    scan_root = tmp_path / "Scan"
    target_root = tmp_path / "Documents"
    (target_root / "Aerzte").mkdir(parents=True, exist_ok=True)
    (target_root / "Wohnung" / "Goeppingen Weingaerten" / "Wasser, Abwasser").mkdir(parents=True, exist_ok=True)
    scan_root.mkdir(parents=True, exist_ok=True)

    app = create_app(home_dir=home)
    client = TestClient(app)

    r = client.put(
        "/api/index/config",
        json={
            "scan_root": str(scan_root),
            "target_root": str(target_root),
            "backup_dir": str(scan_root / "done"),
            "trash_dir": str(scan_root / "deleted"),
            "auto_ocr_enabled": True,
        },
    )
    assert r.status_code == 200
    assert r.json()["ok"] is True

    # Point Aerzte source_root to isolated temp folder so auto-rescan never touches real disk
    client.put("/api/aerzte/config", json={"source_root": str(target_root / "Aerzte")})
    return client, scan_root, target_root


def test_index_web_endpoints_full_flow(tmp_path: Path, monkeypatch: Any) -> None:
    """Test inbox, analyze, PDF streaming, AI prompt config, execute, history, undo, and rules CRUD."""
    client, scan_root, target_root = _setup_client(tmp_path)
    _make_pdf(
        scan_root / "scan_01.pdf",
        "Dr. Salomon Arztpraxis\nRechnung Nr. R-991\nDatum: 03.12.2026\nGesamtbetrag: 85,00 EUR",
    )

    # Index HTML exposes the new Index Client views
    html = client.get("/").text
    assert "list-view-index-inbox" in html
    assert "/static/index_client.js" in html

    # Config exposes default AI prompt template
    cfg = client.get("/api/index/config").json()
    assert "{text_excerpt}" in cfg["defaults"]["ai_prompt_template"]

    # Inbox list + PDF stream + analyze
    inbox = client.get("/api/index/inbox").json()
    assert inbox["count"] == 1
    pdf_resp = client.get("/api/index/inbox/scan_01.pdf/file")
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")

    an = client.get("/api/index/inbox/scan_01.pdf/analyze").json()
    assert an["proposal"]["target_relpath"] == "Aerzte"
    assert an["proposal"]["doc_sub_name"] == "Salomon"

    # AI suggest without key returns graceful setup message (no 500)
    monkeypatch.delenv("GEMINI_API_KEY", raising=False)
    monkeypatch.delenv("GOOGLE_API_KEY", raising=False)
    ai_resp = client.post("/api/index/inbox/scan_01.pdf/ai-suggest", json={}).json()
    assert ai_resp["ok"] is False
    assert ai_resp["configured"] is False

    # Execute move into Aerzte -> triggers automatic Aerzte domain rescan
    exec_resp = client.post(
        "/api/index/execute",
        json={
            "filename": "scan_01.pdf",
            "target_relpath": "Aerzte",
            "doc_date": "2026-12-03",
            "doc_name": "Honorar",
            "doc_sub_name": "Salomon",
            "extracted_metadata": an["extracted_metadata"],
        },
    ).json()
    assert exec_resp["ok"] is True
    assert exec_resp["rescan_domain"] == "aerzte"
    assert (target_root / "Aerzte" / "2026-12-03-Honorar-Salomon.pdf").is_file()

    # History & Undo
    hist = client.get("/api/index/history").json()
    assert hist["total"] == 1
    idx_id = hist["documents"][0]["index_id"]
    undo_resp = client.post(f"/api/index/undo/{idx_id}").json()
    assert undo_resp["ok"] is True
    assert (scan_root / "scan_01.pdf").is_file()

    # Rules CRUD + Test console
    created_rule = client.post(
        "/api/index/rules",
        json={
            "name": "Test Stadtwerke",
            "target_relpath": "Wohnung/Reichenhall",
            "conditions": [{"pattern": "Stadtwerke Test", "is_regex": False}],
            "doc_name": "Stadtwerke",
        },
    ).json()
    assert created_rule["ok"] is True
    rid = created_rule["rule"]["id"]

    tested = client.post("/api/index/rules/test", json={"text": "Rechnung Stadtwerke Test GmbH"}).json()
    assert tested["matched"] is True
    assert tested["best"]["rule_id"] == rid

    deleted = client.delete(f"/api/index/rules/{rid}").json()
    assert deleted["ok"] is True


def test_auto_ocr_triggers_for_image_only_pdf(tmp_path: Path, monkeypatch: Any) -> None:
    """When an inbox PDF has no text layer, analyze triggers OCR conversion automatically."""
    client, scan_root, _ = _setup_client(tmp_path)
    img_pdf = _make_pdf(scan_root / "no_text.pdf", "")

    calls: list[Path] = []

    def _fake_ocr(src_path: Path, **_kwargs: Any) -> dict[str, Any]:
        calls.append(src_path)
        _make_pdf(src_path, "Stadtwerke Bad Reichenhall Rechnung 04.12.2026 Gesamtbetrag 99,00 EUR")
        return {"file": str(src_path), "status": "converted", "pages_ocrd": 1, "words_inserted": 9}

    monkeypatch.setattr("web.routers.index_client.convert_pdf_to_searchable", _fake_ocr)

    resp = client.get("/api/index/inbox/no_text.pdf/analyze").json()
    assert len(calls) == 1
    assert calls[0].resolve() == img_pdf.resolve()
    assert resp["ocr_result"]["status"] == "converted"
    assert resp["has_text_layer"] is True
    assert resp["proposal"]["target_relpath"] == "Wohnung/Reichenhall"


def test_ai_learning_notes_corrections_and_full_folders(tmp_path: Path) -> None:
    """Verify full folder list (>180), AI learning notes endpoint, and correction feedback."""
    from web.ai_suggester import AiDocumentSuggester

    # 1. All folders beyond 180 are rendered in prompt + legacy templates get learning_context
    folders = [f"Folder_{i:03d}/Sub" for i in range(500)]
    ctx = AiDocumentSuggester.build_learning_context(
        ai_notes=["Heidi Suri Dokumente immer nach Heidi"],
        correction_examples=[
            {
                "target_relpath": "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser",
                "doc_name": "Wasser",
                "doc_sub_name": "Weingaerten",
                "extracted_metadata": {"sender": "Stadtwerke GP"},
                "ai_feedback": {
                    "suggested_target_relpath": "Banken",
                    "corrected": True,
                },
            }
        ],
        similar_examples=[
            {
                "confidence": 0.72,
                "target_relpath": "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser",
                "doc_name": "Wasser",
                "doc_sub_name": "2025",
                "extracted_metadata": {"sender": "Stadtwerke GP"},
            }
        ],
    )
    legacy_tmpl = "Datei: {filename}\nOrdner:\n{folders}\nTextauszug:\n{text_excerpt}"
    rendered = AiDocumentSuggester.render_prompt(
        legacy_tmpl,
        "scan.pdf",
        "Stadtwerke GP Wasserabrechnung",
        folders,
        "2026-12-01",
        learning_context=ctx,
    )
    assert "Folder_499/Sub" in rendered
    assert "Heidi Suri Dokumente immer nach Heidi" in rendered
    assert "KI-Vorschlag 'Banken' war FALSCH" in rendered
    assert "Ähnlich (72 %" in rendered

    # 2. API endpoint POST /api/index/ai-notes + ai_feedback persistence in execute
    client, scan_root, _ = _setup_client(tmp_path)
    r1 = client.post("/api/index/ai-notes", json={"note": "Rechnungen von Firma X -> Wohnung/Reichenhall"})
    assert r1.status_code == 200
    assert r1.json()["added"] is True
    r2 = client.post("/api/index/ai-notes", json={"note": "Rechnungen von Firma X -> Wohnung/Reichenhall"})
    assert r2.status_code == 200
    assert r2.json()["added"] is False
    assert len(r2.json()["ai_notes"]) == 1

    _make_pdf(scan_root / "corr_01.pdf", "Stadtwerke GP Wasserabrechnung Weingärten 2026")
    ex = client.post(
        "/api/index/execute",
        json={
            "filename": "corr_01.pdf",
            "target_relpath": "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser",
            "doc_date": "2026-12-01",
            "doc_name": "Wasser",
            "ai_feedback": {
                "model": "gemini-helium",
                "suggested_target_relpath": "Banken",
                "corrected": True,
            },
        },
    ).json()
    assert ex["ok"] is True
    assert ex["record"]["ai_feedback"]["corrected"] is True
    assert ex["record"]["ai_feedback"]["suggested_target_relpath"] == "Banken"
