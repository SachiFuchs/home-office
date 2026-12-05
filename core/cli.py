"""Command-line interface for health document scanning and rename proposals."""

import argparse
import csv
import json
from collections import Counter
from pathlib import Path

from core.extraction.pipeline import process_directory


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="health-docs", description="Health document management CLI")
    sub = parser.add_subparsers(dest="command", required=True)

    scan_p = sub.add_parser("scan", help="Scan a document directory and summarize or write .json sidecars")
    scan_p.add_argument("root", type=Path, help="Source directory (e.g. d:\\Users\\Sachindra\\Documents\\Aerzte)")
    scan_p.add_argument("--limit", type=int, default=None, help="Process only the first N entries")
    scan_p.add_argument("--no-pdf-text", action="store_true", help="Skip PDF text extraction for faster filename-only scan")
    scan_p.add_argument("--write-json", type=Path, default=None, help="Directory to write .json sidecars into")
    scan_p.add_argument("--report-csv", type=Path, default=None, help="Optional CSV path for rename preview")
    scan_p.add_argument("--report-json", type=Path, default=None, help="Optional JSON path for full scan output")

    args = parser.parse_args(argv)

    if args.command == "scan":
        metas = process_directory(
            args.root,
            extract_text=not args.no_pdf_text,
            write_json_dir=args.write_json,
            limit=args.limit,
        )
        by_type = Counter(m.doc_type.value for m in metas)
        needs_review = sum(1 for m in metas if m.needs_review)
        print(f"Scanned {len(metas)} entries under {args.root}")
        print("By DocType:", dict(sorted(by_type.items())))
        print(f"Needs review: {needs_review}")

        if args.report_csv:
            args.report_csv.parent.mkdir(parents=True, exist_ok=True)
            with args.report_csv.open("w", newline="", encoding="utf-8") as f:
                writer = csv.writer(f)
                writer.writerow(["doc_id", "doc_type", "doc_date", "issuer", "source_relpath", "canonical_filename", "needs_review", "review_reasons"])
                for m in metas:
                    writer.writerow([
                        m.doc_id,
                        m.doc_type.value,
                        m.doc_date.isoformat() if m.doc_date else "",
                        m.issuer.slug if m.issuer else "",
                        m.source_relpath,
                        m.canonical_filename,
                        m.needs_review,
                        ";".join(m.review_reasons),
                    ])
            print(f"Wrote CSV report to {args.report_csv}")

        if args.report_json:
            args.report_json.parent.mkdir(parents=True, exist_ok=True)
            payload = [m.model_dump(mode="json") for m in metas]
            args.report_json.write_text(json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8")
            print(f"Wrote JSON report to {args.report_json}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
