"""Index all prescription documents (doc_type == 'prescription') in data/aerzte/documents.jsonl.

Extracts structured medication & pack-size entries ("Medikament (Packung)") from PDFs
(rendered as images + embedded text), JPG images, DOCX files, and legacy PostScript files
using Gemini Vision (google-genai SDK).

Outputs:
  - data/aerzte/prescriptions.jsonl  (one structured record per prescribed item)
  - updates data/aerzte/documents.jsonl (creates timestamped backup first) with:
      * medications: list[str]  formatted as "Medikament (Packung)"
      * summary: str
      * keywords: list[str]
      * indexed_at: ISO timestamp
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import sys
import tempfile
import time
import zipfile
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import UTC, datetime
from pathlib import Path
from typing import Any
from xml.etree import ElementTree as ET

import pymupdf
from google import genai
from google.genai import types
from pydantic import BaseModel, Field

ROOT_DIR = Path(__file__).resolve().parent.parent
DATA_DIR = ROOT_DIR / "data" / "aerzte"
DOCS_PATH = DATA_DIR / "documents.jsonl"
PRESCRIPTIONS_PATH = DATA_DIR / "prescriptions.jsonl"
DEFAULT_MODEL = "gemini-3.5-flash"

SYSTEM_PROMPT = """Du bist ein präziser medizinischer Dokumenten-Indexer für deutsche ärztliche Rezepte, Verordnungen, Apothekenbelege und Heilmittel-/Hilfsmittelverordnungen.
Analysiere die bereitgestellten Bilder (und ggf. OCR-/Begleittext) eines Dokuments sehr sorgfältig — einschließlich Handschrift, Stempeln, Apotheken-Aufdrucken und PZN-Nummern.

Extrahiere ALLE verordneten Medikamente, Arzneimittel, Heilmittel (z. B. Krankengymnastik/Physiotherapie) oder Hilfsmittel (z. B. Unterarmgehstützen, Einlagen, Bandagen).

Regeln für jedes Item:
- medication: Präziser Name inkl. Wirkstärke/Darreichungsform falls angegeben (z. B. "Tremfya 100 mg Fertigpen", "Ibuprofen 600 mg", "Pantoprazol 40 mg", "Krankengymnastik", "Unterarmgehstützen"). Keine erfundenen Namen! Bei schwer lesbarer Handschrift bestmögliche Lesung + ggf. "(unsicher)" nur wenn wirklich unleserlich.
- pack_size: Packungsgröße / Normgröße / Menge pro Packung falls erkennbar (z. B. "N1", "N2", "N3", "20 St.", "50 St. N2", "1 Fertigpen", "100 ml", "50 g", "6x", "1 Paar"). Wenn keine Packungsgröße angegeben ist, null.
- quantity: Anzahl verordneter Packungen/Einheiten als Zahl (Standard 1, falls z. B. "2x" oder "2 OP" -> 2), sonst null.
- pzn: Pharmazentralnummer (7- oder 8-stellig) falls ablesbar, sonst null.
- dosage: Dosierungsanweisung falls angegeben (z. B. "1-0-1"), sonst null.
- price: Einzel- oder Gesamtpreis in EUR als Zahl (float) falls auf Apothekenaufdruck/Quittung sichtbar, sonst null.
- category: Einer von: "Medikament", "Heilmittel", "Hilfsmittel", "Sonstiges".

Falls das Dokument gar kein Rezept/keine Verordnung enthält (z. B. ein Foto oder anderes Dokument, das fälschlich als Rezept abgelegt wurde), gib items=[] zurück und beschreibe im summary kurz, was tatsächlich zu sehen ist.
"""


class PrescriptionItemSchema(BaseModel):
    medication: str = Field(description="Name des Medikaments/Heil-/Hilfsmittels inkl. Stärke falls angegeben")
    pack_size: str | None = Field(default=None, description="Packungsgröße, z. B. 'N1', '50 St. N2', '100 ml', '1 Fertigpen', '6x'")
    quantity: int | None = Field(default=None, description="Anzahl Packungen/Verordnungen (z. B. 1, 2)")
    pzn: str | None = Field(default=None, description="Pharmazentralnummer (PZN) falls vorhanden")
    dosage: str | None = Field(default=None, description="Dosierungshinweis falls vorhanden")
    price: float | None = Field(default=None, description="Preis in EUR falls aufgedruckt")
    category: str = Field(default="Medikament", description="Medikament | Heilmittel | Hilfsmittel | Sonstiges")


class PrescriptionExtractionSchema(BaseModel):
    items: list[PrescriptionItemSchema] = Field(default_factory=list)
    issuer_name: str | None = Field(default=None, description="Ausstellender Arzt / Praxis falls erkennbar")
    rx_date: str | None = Field(default=None, description="Ausstellungsdatum YYYY-MM-DD falls erkennbar")
    summary: str = Field(description="Kurze 1-2-Satz-Zusammenfassung des Rezepts auf Deutsch")
    keywords: list[str] = Field(default_factory=list, description="3-8 prägnante Suchbegriffe (Medikamentennamen, Wirkstoffe, Fachrichtung, PZN)")


def format_medication_display(medication: str, pack_size: str | None, quantity: int | None = None) -> str:
    """Format an entry as 'Medikament (Packung)' (with optional quantity prefix if > 1)."""
    med = " ".join((medication or "").split()).strip()
    pack = " ".join((pack_size or "").split()).strip() if pack_size else ""
    prefix = f"{quantity}x " if quantity and quantity > 1 and not med.lower().startswith(f"{quantity}x") else ""
    if pack:
        # Avoid duplicate pack info if already at the end of medication
        if f"({pack.lower()})" in med.lower():
            return f"{prefix}{med}"
        return f"{prefix}{med} ({pack})"
    return f"{prefix}{med}"


def _extract_docx_parts(path: Path) -> tuple[str, list[tuple[bytes, str]]]:
    """Extract text and embedded images from a .docx file."""
    texts: list[str] = []
    images: list[tuple[bytes, str]] = []
    with zipfile.ZipFile(path, "r") as zf:
        for name in zf.namelist():
            if name in ("word/document.xml", "word/header1.xml", "word/footer1.xml"):
                xml_bytes = zf.read(name)
                root = ET.fromstring(xml_bytes)
                paras: list[str] = []
                for p in root.iter():
                    if p.tag.endswith("}p"):
                        p_txt = "".join(t.text or "" for t in p.iter() if t.tag.endswith("}t"))
                        if p_txt.strip():
                            paras.append(p_txt.strip())
                if paras:
                    texts.append("\n".join(paras))
            elif name.startswith("word/media/"):
                ext = Path(name).suffix.lower()
                mime = {
                    ".png": "image/png",
                    ".jpg": "image/jpeg",
                    ".jpeg": "image/jpeg",
                    ".webp": "image/webp",
                }.get(ext)
                if mime and len(images) < 6:
                    images.append((zf.read(name), mime))
    return "\n\n".join(texts), images


def _extract_postscript_text(path: Path) -> str:
    """Best-effort ASCII/Latin-1 readable string extraction from legacy PostScript files."""
    raw = path.read_bytes()
    text = raw.decode("latin-1", errors="ignore")
    # Extract parenthesized PostScript strings and %%Title / metadata lines
    meta = [line.strip() for line in text.splitlines()[:40] if line.startswith("%%")]
    paren_strings = re.findall(r"\(([^()\\]{3,120})\)", text)
    cleaned = [s.strip() for s in paren_strings if sum(c.isalpha() for c in s) >= 3]
    # Deduplicate preserving order
    seen: set[str] = set()
    uniq: list[str] = []
    for s in cleaned:
        if s not in seen:
            seen.add(s)
            uniq.append(s)
    return "\n".join(meta[:15] + ["--- PS Strings ---"] + uniq[:200])


def _prepare_document_inputs(doc: dict[str, Any], max_pages: int = 4) -> tuple[str, list[tuple[bytes, str]], str | None]:
    """Return (extracted_text, list_of_(image_bytes, mime_type), warning_or_none)."""
    path = Path(doc["source_path"])
    ext = path.suffix.lower()

    if ext in (".jpg", ".jpeg", ".png", ".webp"):
        mime = "image/jpeg" if ext in (".jpg", ".jpeg") else f"image/{ext.lstrip('.')}"
        return "", [(path.read_bytes(), mime)], None

    if ext == ".docx":
        txt, imgs = _extract_docx_parts(path)
        return txt, imgs, None

    if ext == ".pdf":
        raw_head = path.read_bytes()[:20]
        if raw_head.startswith(b"%!PS-Adobe"):
            ps_text = _extract_postscript_text(path)
            return ps_text, [], "PostScript-Datei statt PDF"
        pdf = pymupdf.open(str(path))
        try:
            texts: list[str] = []
            images: list[tuple[bytes, str]] = []
            for idx, page in enumerate(pdf):
                t = page.get_text().strip()
                if t:
                    texts.append(f"--- Seite {idx + 1} ---\n{t}")
                if idx < max_pages:
                    # Render at 180 DPI (good balance for handwriting & small PZN digits)
                    pix = page.get_pixmap(dpi=180)
                    images.append((pix.tobytes("jpeg"), "image/jpeg"))
            return "\n\n".join(texts), images, None
        finally:
            pdf.close()

    return "", [], f"Nicht unterstütztes Format: {ext}"


def extract_one(
    client: genai.Client,
    doc: dict[str, Any],
    model: str,
    retries: int = 3,
) -> dict[str, Any]:
    """Run Gemini Vision extraction on a single prescription document."""
    doc_id = doc["doc_id"]
    filename = doc.get("filename") or Path(doc["source_path"]).name
    text, images, warning = _prepare_document_inputs(doc)

    issuer_hint = (doc.get("issuer") or {}).get("name") if isinstance(doc.get("issuer"), dict) else None
    header = (
        f"Dateiname: {filename}\n"
        f"Bekanntes Datum: {doc.get('doc_date') or 'unbekannt'}\n"
        f"Bekannter Aussteller: {issuer_hint or 'unbekannt'}\n"
    )
    if warning:
        header += f"Hinweis: {warning}\n"
    if text:
        header += f"\nExtrahierter Text (kann unvollständig/OCR-fehlerhaft sein, Bild hat Vorrang!):\n{text[:6000]}\n"

    contents: list[Any] = [header]
    for img_bytes, mime in images:
        contents.append(types.Part.from_bytes(data=img_bytes, mime_type=mime))

    last_err: Exception | None = None
    for attempt in range(1, retries + 1):
        try:
            resp = client.models.generate_content(
                model=model,
                contents=contents,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    response_mime_type="application/json",
                    response_schema=PrescriptionExtractionSchema,
                    temperature=0.1,
                ),
            )
            raw_json = resp.text or "{}"
            parsed = PrescriptionExtractionSchema.model_validate_json(raw_json)
            return {
                "doc_id": doc_id,
                "ok": True,
                "warning": warning,
                "result": parsed.model_dump(),
            }
        except Exception as exc:
            last_err = exc
            if attempt < retries:
                time.sleep(1.5 * attempt)

    return {
        "doc_id": doc_id,
        "ok": False,
        "warning": warning,
        "error": f"{type(last_err).__name__}: {last_err}",
    }


def _write_atomic(target: Path, content: str) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(target.parent), prefix=f".{target.name}.", suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
            fh.write(content)
        os.replace(tmp_name, target)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def _make_rx_id(doc_id: str, idx: int, medication: str, pack_size: str | None) -> str:
    raw = f"{doc_id}|{idx}|{medication.lower()}|{(pack_size or '').lower()}"
    return "rx_" + hashlib.sha256(raw.encode("utf-8")).hexdigest()[:16]


def main() -> int:
    parser = argparse.ArgumentParser(description="Index all prescription documents via Gemini Vision.")
    parser.add_argument("--model", default=DEFAULT_MODEL, help=f"Gemini model (default: {DEFAULT_MODEL})")
    parser.add_argument("--workers", type=int, default=6, help="Parallel API workers (default: 6)")
    parser.add_argument("--limit", type=int, default=0, help="Only process first N prescriptions (for testing)")
    parser.add_argument("--dry-run", action="store_true", help="Do not write data/aerzte files; print results only")
    parser.add_argument("--cache", type=Path, default=None, help="Optional checkpoint JSONL file for resumable runs")
    args = parser.parse_args()

    with DOCS_PATH.open("r", encoding="utf-8") as fh:
        all_docs = [json.loads(line) for line in fh if line.strip()]

    prescriptions = [d for d in all_docs if d.get("doc_type") == "prescription"]
    prescriptions.sort(key=lambda d: (str(d.get("doc_date") or ""), str(d.get("doc_id") or "")))
    if args.limit > 0:
        prescriptions = prescriptions[: args.limit]

    print(f"Found {len(prescriptions)} prescription documents to index with model={args.model} (workers={args.workers}).")

    cached: dict[str, dict[str, Any]] = {}
    if args.cache and args.cache.exists():
        with args.cache.open("r", encoding="utf-8") as fh:
            for line in fh:
                if line.strip():
                    rec = json.loads(line)
                    if rec.get("ok") and rec.get("doc_id"):
                        cached[rec["doc_id"]] = rec
        print(f"Loaded {len(cached)} cached results from {args.cache}.")

    todo = [d for d in prescriptions if d["doc_id"] not in cached]
    results: dict[str, dict[str, Any]] = dict(cached)

    if todo:
        client = genai.Client()
        done_count = len(cached)
        total = len(prescriptions)
        with ThreadPoolExecutor(max_workers=max(1, args.workers)) as pool:
            futs = {pool.submit(extract_one, client, doc, args.model): doc for doc in todo}
            for fut in as_completed(futs):
                doc = futs[fut]
                res = fut.result()
                done_count += 1
                results[doc["doc_id"]] = res
                if args.cache:
                    args.cache.parent.mkdir(parents=True, exist_ok=True)
                    with args.cache.open("a", encoding="utf-8") as cfh:
                        cfh.write(json.dumps(res, ensure_ascii=False) + "\n")
                if res.get("ok"):
                    items = res["result"].get("items") or []
                    disp = [format_medication_display(i["medication"], i.get("pack_size"), i.get("quantity")) for i in items]
                    print(f"[{done_count:3d}/{total}] OK  {doc.get('doc_date') or '????-??-??'} | {doc['filename']} -> {', '.join(disp) or '(keine Medikamente)'}")
                else:
                    print(f"[{done_count:3d}/{total}] ERR {doc['filename']} -> {res.get('error')}")

    ok_count = sum(1 for r in results.values() if r.get("ok"))
    err_count = len(results) - ok_count
    print(f"\nExtraction finished: {ok_count} OK, {err_count} errors.")

    if args.dry_run:
        return 0 if err_count == 0 else 1

    now_iso = datetime.now(UTC).isoformat()
    rx_rows: list[dict[str, Any]] = []
    updated_docs = 0

    for doc in all_docs:
        doc_id = doc.get("doc_id")
        if doc_id not in results or not results[doc_id].get("ok"):
            continue
        parsed = results[doc_id]["result"]
        items = parsed.get("items") or []
        med_displays: list[str] = []
        issuer_name = (doc.get("issuer") or {}).get("name") if isinstance(doc.get("issuer"), dict) else None
        if not issuer_name and parsed.get("issuer_name"):
            issuer_name = str(parsed["issuer_name"]).strip()

        for idx, item in enumerate(items):
            med = " ".join(str(item.get("medication") or "").split()).strip()
            if not med:
                continue
            pack = " ".join(str(item.get("pack_size") or "").split()).strip() or None
            qty = item.get("quantity")
            display = format_medication_display(med, pack, qty)
            med_displays.append(display)
            rx_rows.append(
                {
                    "schema_version": 1,
                    "prescription_id": _make_rx_id(doc_id, idx, med, pack),
                    "doc_id": doc_id,
                    "date": doc.get("doc_date") or parsed.get("rx_date"),
                    "medication": med,
                    "pack_size": pack,
                    "display": display,
                    "quantity": qty,
                    "pzn": item.get("pzn"),
                    "dosage": item.get("dosage"),
                    "price": item.get("price"),
                    "category": item.get("category") or "Medikament",
                    "issuer": issuer_name,
                    "doc_filename": doc.get("filename"),
                    "doc_title": doc.get("title"),
                    "indexed_at": now_iso,
                }
            )

        doc["medications"] = med_displays
        doc["prescriptions_count"] = len(med_displays)
        if parsed.get("summary"):
            doc["summary"] = str(parsed["summary"]).strip()
        kws = [str(k).strip() for k in (parsed.get("keywords") or []) if str(k).strip()]
        # Ensure medication names are also in keywords (deduplicated)
        kw_lower = {k.lower() for k in kws}
        for d_str in med_displays:
            if d_str.lower() not in kw_lower:
                kws.append(d_str)
                kw_lower.add(d_str.lower())
        doc["keywords"] = kws
        doc["indexed_at"] = now_iso
        doc["updated_at"] = now_iso
        updated_docs += 1

    # Backup documents.jsonl first
    stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
    backup_path = DATA_DIR / f"documents.jsonl.bak-{stamp}"
    shutil.copy2(DOCS_PATH, backup_path)
    print(f"Backup created: {backup_path}")

    # Write documents.jsonl deterministically
    ordered_docs = sorted(all_docs, key=lambda d: (str(d.get("doc_date") or ""), str(d.get("doc_id") or "")))
    docs_content = "\n".join(json.dumps(d, ensure_ascii=False, separators=(",", ":")) for d in ordered_docs) + "\n"
    _write_atomic(DOCS_PATH, docs_content)

    # Write prescriptions.jsonl deterministically
    rx_rows.sort(key=lambda r: (str(r.get("date") or ""), str(r.get("medication") or "").lower(), str(r.get("prescription_id") or "")))
    rx_content = "\n".join(json.dumps(r, ensure_ascii=False, separators=(",", ":")) for r in rx_rows) + ("\n" if rx_rows else "")
    _write_atomic(PRESCRIPTIONS_PATH, rx_content)

    print(f"Saved {len(rx_rows)} prescription items to {PRESCRIPTIONS_PATH} and updated {updated_docs} documents in {DOCS_PATH}.")
    return 0 if err_count == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
