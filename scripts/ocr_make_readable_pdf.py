"""Convert scanned image-only PDFs into searchable PDFs using Windows OCR (de-DE) + PyMuPDF.

Adds an invisible, coordinate-accurate Unicode text layer (PDF render_mode=3) to PDF pages
that currently contain no embedded text. Original visual content is preserved untouched.

Usage:
    # Test on a single file without touching the original:
    python scripts/ocr_make_readable_pdf.py "path/to/scan.pdf" --output "path/to/out.pdf"

    # Convert a single file in-place (automatically creates a backup first):
    python scripts/ocr_make_readable_pdf.py "path/to/scan.pdf"

    # Convert all `scan_no_ocr` documents recorded in data/aerzte/documents.jsonl:
    python scripts/ocr_make_readable_pdf.py --from-store
"""

from __future__ import annotations

import argparse
import json
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any

import pymupdf

ROOT_DIR = Path(__file__).resolve().parent.parent
DEFAULT_STORE_PATH = ROOT_DIR / "data" / "aerzte" / "documents.jsonl"
DEFAULT_BACKUP_DIR = ROOT_DIR / "data" / "aerzte" / "ocr_backups"

_PS_OCR_SCRIPT = r"""
param(
    [Parameter(Mandatory=$true)][string]$InputJson,
    [Parameter(Mandatory=$true)][string]$OutputJson,
    [string]$Lang = "de-DE"
)
$ErrorActionPreference = "Stop"
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

Add-Type -AssemblyName System.Runtime.WindowsRuntime
$null = [Windows.Storage.StorageFile, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Storage.FileAccessMode, Windows.Storage, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.BitmapDecoder, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Graphics.Imaging.SoftwareBitmap, Windows.Graphics.Imaging, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrEngine, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Media.Ocr.OcrResult, Windows.Foundation, ContentType=WindowsRuntime]
$null = [Windows.Globalization.Language, Windows.Globalization, ContentType=WindowsRuntime]

$asTaskGeneric = ([System.WindowsRuntimeSystemExtensions].GetMethods() | Where-Object {
    $_.Name -eq 'AsTask' -and $_.GetParameters().Count -eq 1 -and $_.GetParameters()[0].ParameterType.Name -eq 'IAsyncOperation`1'
})[0]

function Await-WinRT($WinRtTask, $ResultType) {
    $netTask = $asTaskGeneric.MakeGenericMethod($ResultType).Invoke($null, @($WinRtTask))
    try {
        $netTask.Wait(-1) | Out-Null
        return $netTask.Result
    } catch {
        $inner = $_.Exception
        while ($inner.InnerException) { $inner = $inner.InnerException }
        throw "WinRT Fehler ($($ResultType.Name)): $($inner.Message)"
    }
}

$language = [Windows.Globalization.Language]::new($Lang)
$engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromLanguage($language)
if ($null -eq $engine) {
    $engine = [Windows.Media.Ocr.OcrEngine]::TryCreateFromUserProfileLanguages()
}
if ($null -eq $engine) {
    throw "Windows OCR Engine konnte nicht initialisiert werden (Sprache: $Lang)."
}

$parsed = Get-Content -LiteralPath $InputJson -Raw -Encoding UTF8 | ConvertFrom-Json
$imagePaths = @($parsed.images)
$results = @()

foreach ($imgPath in $imagePaths) {
    $file = Await-WinRT ([Windows.Storage.StorageFile]::GetFileFromPathAsync($imgPath)) ([Windows.Storage.StorageFile])
    $stream = Await-WinRT ($file.OpenAsync([Windows.Storage.FileAccessMode]::Read)) ([Windows.Storage.Streams.IRandomAccessStream])
    try {
        $decoder = Await-WinRT ([Windows.Graphics.Imaging.BitmapDecoder]::CreateAsync($stream)) ([Windows.Graphics.Imaging.BitmapDecoder])
        $bitmap = Await-WinRT ($decoder.GetSoftwareBitmapAsync()) ([Windows.Graphics.Imaging.SoftwareBitmap])
        try {
            $ocr = Await-WinRT ($engine.RecognizeAsync($bitmap)) ([Windows.Media.Ocr.OcrResult])
            $words = New-Object System.Collections.Generic.List[object]
            foreach ($line in $ocr.Lines) {
                foreach ($w in $line.Words) {
                    $r = $w.BoundingRect
                    $words.Add([pscustomobject]@{
                        t = $w.Text
                        x = [math]::Round($r.X, 2)
                        y = [math]::Round($r.Y, 2)
                        w = [math]::Round($r.Width, 2)
                        h = [math]::Round($r.Height, 2)
                    })
                }
            }
            $results += [pscustomobject]@{
                image = $imgPath
                words = $words
            }
        } finally {
            $bitmap.Dispose()
        }
    } finally {
        $stream.Dispose()
    }
}

$jsonOut = ConvertTo-Json -InputObject $results -Depth 5 -Compress
[System.IO.File]::WriteAllText($OutputJson, $jsonOut, [System.Text.UTF8Encoding]::new($false))
"""


def run_windows_ocr(image_paths: list[Path], lang: str = "de-DE") -> list[list[dict[str, Any]]]:
    """Run Windows built-in OCR on a list of PNG images and return word boxes per image."""
    if not image_paths:
        return []
    with tempfile.TemporaryDirectory(prefix="win_ocr_") as tmp_dir:
        tmp = Path(tmp_dir)
        ps_file = tmp / "run_ocr.ps1"
        in_json = tmp / "images.json"
        out_json = tmp / "ocr_result.json"

        ps_file.write_text(_PS_OCR_SCRIPT, encoding="utf-8")
        in_json.write_text(
            json.dumps({"images": [str(p.resolve()) for p in image_paths]}, ensure_ascii=False),
            encoding="utf-8",
        )

        proc = subprocess.run(
            [
                "powershell.exe",
                "-NoProfile",
                "-ExecutionPolicy",
                "Bypass",
                "-File",
                str(ps_file),
                "-InputJson",
                str(in_json),
                "-OutputJson",
                str(out_json),
                "-Lang",
                lang,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            errors="replace",
            check=False,
        )
        if proc.returncode != 0:
            raise RuntimeError(
                f"Windows OCR fehlgeschlagen (Exit {proc.returncode}): {proc.stderr.strip() or proc.stdout.strip()}"
            )

        raw = json.loads(out_json.read_text(encoding="utf-8"))
        if isinstance(raw, dict):
            raw = [raw]
        return [entry.get("words") or [] for entry in raw]


def _load_ocr_font() -> pymupdf.Font:
    """Return PyMuPDF built-in Helvetica (clean ASCII hyphens, German umlauts, Euro sign, zero bloat)."""
    return pymupdf.Font("helv")


_OCR_CHAR_TRANSLATION = str.maketrans({
    "\u00ad": "-",  # soft hyphen (Windows OCR often emits this in invoice numbers / German words)
    "\u2010": "-",
    "\u2011": "-",
    "\u2012": "-",
    "\u2013": "-",
    "\u2014": "-",
    "\u2212": "-",
    "\u00a0": " ",
    "\u200b": "",
    "\ufeff": "",
})


def _normalize_ocr_word(raw: str) -> str:
    """Normalize OCR punctuation (e.g. soft hyphens) into clean standard characters."""
    return raw.translate(_OCR_CHAR_TRANSLATION).strip()


def _insert_invisible_words(
    page: pymupdf.Page,
    words: list[dict[str, Any]],
    *,
    dpi: int,
    font: pymupdf.Font,
) -> int:
    """Overlay OCR words as invisible searchable text (render_mode=3) matching bounding boxes."""
    if not words:
        return 0

    scale = 72.0 / float(dpi)
    page.wrap_contents()
    rect = page.rect
    tw = pymupdf.TextWriter(rect)
    inserted = 0

    for item in words:
        text = _normalize_ocr_word(str(item.get("t") or ""))
        if not text:
            continue
        x0 = rect.x0 + float(item["x"]) * scale
        y0 = rect.y0 + float(item["y"]) * scale
        w_pt = max(float(item["w"]) * scale, 1.0)
        h_pt = max(float(item["h"]) * scale, 4.0)

        fontsize = max(4.0, min(h_pt * 0.92, 48.0))
        natural_w = font.text_length(text, fontsize=fontsize)
        if natural_w > 0.5:
            # Adjust fontsize slightly so horizontal extent closely matches the OCR word box
            # without letting words spill into neighboring table columns.
            ratio = w_pt / natural_w
            if ratio < 0.95:
                fontsize = max(3.0, fontsize * ratio)

        baseline_y = y0 + h_pt * 0.82
        try:
            tw.append((x0, baseline_y), text, font=font, fontsize=fontsize)
            inserted += 1
        except (ValueError, RuntimeError):
            continue

    tw.write_text(page, render_mode=3, overlay=True)
    return inserted


def convert_pdf_to_searchable(
    src_path: Path,
    *,
    dst_path: Path | None = None,
    dpi: int = 150,
    lang: str = "de-DE",
    force: bool = False,
    backup_dir: Path | None = DEFAULT_BACKUP_DIR,
    dry_run: bool = False,
) -> dict[str, Any]:
    """Add an invisible OCR text layer to a scanned PDF, saving to `dst_path` or in-place."""
    if not src_path.is_file():
        raise FileNotFoundError(f"PDF nicht gefunden: {src_path}")

    in_place = dst_path is None or dst_path.resolve() == src_path.resolve()
    target_path = src_path if in_place else dst_path

    with pymupdf.open(src_path) as doc:
        pages_to_ocr: list[int] = []
        for idx, page in enumerate(doc):
            existing_chars = len(page.get_text("text").strip())
            if force or existing_chars < 25:
                pages_to_ocr.append(idx)

        if not pages_to_ocr:
            return {
                "file": str(src_path),
                "status": "skipped_already_readable",
                "pages_total": len(doc),
                "pages_ocrd": 0,
                "words_inserted": 0,
            }

        if dry_run:
            return {
                "file": str(src_path),
                "status": "dry_run",
                "pages_total": len(doc),
                "pages_ocrd": len(pages_to_ocr),
                "words_inserted": 0,
            }

        font = _load_ocr_font()
        with tempfile.TemporaryDirectory(prefix="pdf_ocr_pages_") as tmp_dir:
            tmp = Path(tmp_dir)
            img_paths: list[Path] = []
            for idx in pages_to_ocr:
                pix = doc[idx].get_pixmap(dpi=dpi, alpha=False)
                img_path = tmp / f"page_{idx:04d}.png"
                pix.save(str(img_path))
                img_paths.append(img_path)

            ocr_pages = run_windows_ocr(img_paths, lang=lang)

        total_words = 0
        for idx, words in zip(pages_to_ocr, ocr_pages, strict=True):
            total_words += _insert_invisible_words(
                doc[idx], words, dpi=dpi, font=font
            )

        backup_path: Path | None = None
        if in_place and backup_dir is not None:
            backup_dir.mkdir(parents=True, exist_ok=True)
            backup_path = backup_dir / src_path.name
            if not backup_path.exists():
                shutil.copy2(src_path, backup_path)

        target_path.parent.mkdir(parents=True, exist_ok=True)
        tmp_pdf = target_path.with_suffix(".ocr_tmp.pdf")
        try:
            doc.save(str(tmp_pdf), garbage=3, deflate=True)
        except Exception:
            if tmp_pdf.exists():
                tmp_pdf.unlink()
            raise

    os.replace(tmp_pdf, target_path)
    return {
        "file": str(target_path),
        "status": "converted",
        "pages_total": len(pages_to_ocr),
        "pages_ocrd": len(pages_to_ocr),
        "words_inserted": total_words,
        "backup": str(backup_path) if backup_path else None,
    }


def load_scan_no_ocr_paths(store_path: Path = DEFAULT_STORE_PATH) -> list[Path]:
    """Read all `scan_no_ocr` document paths from data/aerzte/documents.jsonl."""
    if not store_path.is_file():
        raise FileNotFoundError(f"Store nicht gefunden: {store_path}")
    paths: list[Path] = []
    for line in store_path.read_text(encoding="utf-8").splitlines():
        if not line.strip():
            continue
        rec = json.loads(line)
        if rec.get("doc_subtype") == "scan_no_ocr" and rec.get("source_path"):
            paths.append(Path(rec["source_path"]))
    return paths


def main(argv: list[str] | None = None) -> int:
    """CLI entry point."""
    parser = argparse.ArgumentParser(
        description="Konvertiert gescannte Bild-PDFs per Windows OCR (de-DE) in durchsuchbare PDFs."
    )
    parser.add_argument("pdfs", nargs="*", type=Path, help="Eine oder mehrere PDF-Dateien.")
    parser.add_argument(
        "--from-store",
        action="store_true",
        help="Alle `scan_no_ocr`-Dokumente aus data/aerzte/documents.jsonl verarbeiten.",
    )
    parser.add_argument("--output", type=Path, default=None, help="Zieldatei (nur bei 1 Eingabe-PDF).")
    parser.add_argument("--dpi", type=int, default=150, help="Render-Auflösung für OCR (Standard: 150).")
    parser.add_argument("--lang", default="de-DE", help="Windows OCR Sprache (Standard: de-DE).")
    parser.add_argument("--force", action="store_true", help="Auch Seiten mit bestehendem Text neu OCRen.")
    parser.add_argument(
        "--backup-dir",
        type=Path,
        default=DEFAULT_BACKUP_DIR,
        help=f"Backup-Ordner vor In-Place-Überschreiben (Standard: {DEFAULT_BACKUP_DIR}).",
    )
    parser.add_argument("--no-backup", action="store_true", help="Kein Backup vor In-Place-Überschreiben anlegen.")
    parser.add_argument("--dry-run", action="store_true", help="Nur prüfen, keine Dateien ändern.")
    args = parser.parse_args(argv)

    targets: list[Path] = list(args.pdfs)
    if args.from_store:
        targets.extend(load_scan_no_ocr_paths())

    if not targets:
        parser.error("Bitte mindestens eine PDF-Datei angeben oder --from-store verwenden.")
    if args.output is not None and len(targets) != 1:
        parser.error("--output kann nur mit genau einer Eingabe-PDF verwendet werden.")

    backup_dir = None if args.no_backup else args.backup_dir
    for pdf in targets:
        res = convert_pdf_to_searchable(
            pdf,
            dst_path=args.output,
            dpi=args.dpi,
            lang=args.lang,
            force=args.force,
            backup_dir=backup_dir,
            dry_run=args.dry_run,
        )
        print(json.dumps(res, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    sys.exit(main())
