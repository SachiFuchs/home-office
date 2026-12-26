"""Smoke test for the unified Home-Office core (Banking + Aerzte + Clean Code checks)."""

from __future__ import annotations

import ast
import json
import os
import shutil
import sys
import tempfile
from pathlib import Path

ROOT_DIR = Path(__file__).resolve().parent.parent
PKG_DIR = ROOT_DIR / "core"
SAMPLE_CSV = ROOT_DIR / "data" / "sskm_umsaetze_2026-12-18.csv"

MAX_FILE_LINES = 256
MAX_FUNC_LINES = 80


def check_size_limits() -> None:
    """Verify Clean Code file and function length limits across core/."""
    violations: list[str] = []
    py_files = sorted(PKG_DIR.rglob("*.py"))
    for py_file in py_files:
        lines = py_file.read_text(encoding="utf-8").splitlines()
        rel = py_file.relative_to(ROOT_DIR)
        if len(lines) > MAX_FILE_LINES:
            violations.append(f"{rel}: {len(lines)} Zeilen (Limit {MAX_FILE_LINES})")
        tree = ast.parse("\n".join(lines), filename=str(py_file))
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end_line = node.end_lineno or node.lineno
                length = end_line - node.lineno + 1
                if length > MAX_FUNC_LINES:
                    violations.append(f"{rel}:{node.name}: {length} Zeilen (Limit {MAX_FUNC_LINES})")
    if violations:
        raise AssertionError("Clean-Code-Limit verletzt:\n" + "\n".join(violations))
    print(f"[OK] Clean-Code-Größenlimits eingehalten ({len(py_files)} Module)")


def call_core(command: dict) -> dict:
    """Send a command dict to core.handle and parse JSON response."""
    import core

    return json.loads(core.handle(json.dumps(command, ensure_ascii=False)))


def run_smoke() -> None:
    """Execute end-to-end smoke checks in an isolated temporary HOME_OFFICE_HOME."""
    if str(ROOT_DIR) not in sys.path:
        sys.path.insert(0, str(ROOT_DIR))

    check_size_limits()
    assert SAMPLE_CSV.exists(), f"Beispieldatei fehlt: {SAMPLE_CSV}"

    old_env = os.environ.get("HOME_OFFICE_HOME")
    try:
        with tempfile.TemporaryDirectory(prefix="home_office_smoke_") as tmp_str:
            tmp_home = Path(tmp_str) / "home"
            src_docs = Path(tmp_str) / "readonly_aerzte"
            (tmp_home / "data").mkdir(parents=True, exist_ok=True)
            src_docs.mkdir(parents=True, exist_ok=True)
            shutil.copy2(SAMPLE_CSV, tmp_home / "data" / SAMPLE_CSV.name)
            sample_pdf = src_docs / "arzt_rechnung.pdf"
            sample_pdf.write_bytes(b"%PDF-1.4\n%smoke-test\n")
            os.environ["HOME_OFFICE_HOME"] = str(tmp_home)

            # Banking checks
            dry = call_core({"command": "ETL_SSKM", "dry_run": True})
            assert dry["ok"] is True and dry["inserted"] == 321 and dry["skipped_pending"] == 2
            first = call_core({"command": "ETL_SSKM"})
            assert first["ok"] is True and first["inserted"] == 321
            second = call_core({"command": "ETL_SSKM"})
            assert second["ok"] is True and second["inserted"] == 0 and second["skipped_duplicate"] == 321
            pending = call_core({"command": "ETL_SSKM", "include_pending": True})
            assert pending["ok"] is True and pending["total_in_store"] == 323
            print("[OK] Banking ETL_SSKM (Dry-Run, Import, Idempotenz, Pending)")

            # Aerzte checks (strictly read-only on source folder)
            cfg = call_core({"command": "DOCS_CONFIG_SAVE", "source_root": str(src_docs)})
            assert cfg["ok"] is True and cfg["exists"] is True
            scan = call_core({"command": "DOCS_SCAN"})
            assert scan["ok"] is True and scan["inserted"] == 1
            assert list(src_docs.iterdir()) == [sample_pdf]
            docs = call_core({"command": "DOCS_LIST"})
            doc_id = docs["documents"][0]["doc_id"]
            saved = call_core({
                "command": "DOCS_SAVE",
                "doc_id": doc_id,
                "doc_type": "invoice",
                "invoice": {"amount_total": 99.5, "payment_status": "open"},
            })
            assert saved["ok"] is True and saved["document"]["invoice"]["amount_total"] == 99.5
            print("[OK] Aerzte DOCS_SCAN / DOCS_SAVE (Read-Only-Garantie eingehalten)")

            # Versicherungen checks (strictly read-only on source folder)
            src_ins = Path(tmp_str) / "readonly_universa"
            (src_ins / "Abrechnungen").mkdir(parents=True, exist_ok=True)
            (src_ins / "Vertragsdokumente").mkdir(parents=True, exist_ok=True)
            abr_pdf = src_ins / "Abrechnungen" / "leistungsabrechnung_2026.pdf"
            ver_pdf = src_ins / "Vertragsdokumente" / "beitragsanpassung_2026.pdf"
            abr_pdf.write_bytes(b"%PDF-1.4\n%abr-smoke\n")
            ver_pdf.write_bytes(b"%PDF-1.4\n%ver-smoke\n")
            icfg = call_core({"command": "INS_CONFIG_SAVE", "provider": "universa", "source_root": str(src_ins)})
            assert icfg["ok"] is True and icfg["exists"] is True
            iscan = call_core({"command": "INS_SCAN", "provider": "universa"})
            assert iscan["ok"] is True and iscan["inserted"] == 2
            ilist = call_core({"command": "INS_LIST", "provider": "universa"})
            assert ilist["by_category"]["abrechnung"] == 1
            assert ilist["by_category"]["vertragsdokument"] == 1
            print("[OK] Versicherungen INS_SCAN / INS_LIST (Auto-Klassifizierung & Read-Only)")

            val = call_core({"command": "VALIDATE"})
            assert val["ok"] is True
            assert val["counts"]["transactions"] == 323
            assert val["counts"]["documents"] == 1
            assert val["counts"]["open_invoices"] == 1
            assert val["counts"]["insurance_documents"] == 2
            print("[OK] VALIDATE über Banken + Ärzte + Versicherungen bestanden")
    finally:
        if old_env is None:
            os.environ.pop("HOME_OFFICE_HOME", None)
        else:
            os.environ["HOME_OFFICE_HOME"] = old_env

    print("SMOKE TEST PASSED")


if __name__ == "__main__":
    run_smoke()
