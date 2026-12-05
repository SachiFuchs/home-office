"""FastAPI application factory and REST endpoints using core.spec models."""

import logging
import os
from collections import Counter
from datetime import date
from decimal import Decimal
from pathlib import Path
from typing import Annotated, Literal

from fastapi import FastAPI, HTTPException, Query
from fastapi.responses import FileResponse, HTMLResponse
from pydantic import BaseModel

from core.naming.convention import format_canonical_filename
from core.naming.normalizer import slugify
from core.spec.document_types import DocType
from core.spec.models import HealthDocumentMeta, InvoiceDetails, Issuer

DEFAULT_DOCS_ROOT = Path(os.environ.get("HEALTH_DOCS_ROOT", r"d:\Users\Sachindra\Documents\Aerzte"))
FRONTEND_INDEX = Path(__file__).resolve().parent.parent / "frontend" / "index.html"


class DocumentUpdateRequest(BaseModel):
    """Editable fields exposed in the review UI."""

    doc_type: DocType
    doc_subtype: str | None = None
    doc_date: date | None = None
    date_precision: Literal["day", "month", "year", "unknown"] = "day"
    issuer_name: str | None = None
    title: str | None = None
    needs_review: bool = False
    invoice_number: str | None = None
    customer_number: str | None = None
    amount_total: Decimal | None = None
    payment_status: Literal["unknown", "open", "paid"] = "unknown"


class DocumentListResponse(BaseModel):
    """Paginated/filtered document list with aggregate counts."""

    total: int
    needs_review_count: int
    by_type: dict[str, int]
    items: list[HealthDocumentMeta]


logger = logging.getLogger(__name__)


def _load_all_metas(json_dir: Path) -> list[tuple[Path, HealthDocumentMeta]]:
    if not json_dir.exists():
        return []
    results: list[tuple[Path, HealthDocumentMeta]] = []
    for path in sorted(json_dir.glob("*.json")):
        try:
            meta = HealthDocumentMeta.model_validate_json(path.read_text(encoding="utf-8"))
            results.append((path, meta))
        except (OSError, ValueError) as exc:
            logger.warning("Skipping invalid sidecar %s: %s", path.name, exc)
    return results


def _find_by_id(json_dir: Path, doc_id: str) -> tuple[Path, HealthDocumentMeta]:
    for path, meta in _load_all_metas(json_dir):
        if meta.doc_id == doc_id:
            return path, meta
    raise HTTPException(status_code=404, detail=f"Document '{doc_id}' not found")


def create_app(docs_root: Path | None = None) -> FastAPI:
    """Create FastAPI app bound to `docs_root` (with `.json/` sidecar directory)."""
    root = (docs_root or DEFAULT_DOCS_ROOT).resolve()
    json_dir = root / ".json"

    app = FastAPI(
        title="Health Docs API",
        version="0.1.0",
        description="Code-as-Specification API for personal health documents.",
    )

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        if not FRONTEND_INDEX.exists():
            raise HTTPException(status_code=404, detail="Frontend not found")
        return HTMLResponse(FRONTEND_INDEX.read_text(encoding="utf-8"))

    @app.get("/api/docs", response_model=DocumentListResponse)
    def list_docs(
        doc_type: Annotated[DocType | None, Query()] = None,
        needs_review: Annotated[bool | None, Query()] = None,
        q: Annotated[str | None, Query()] = None,
    ) -> DocumentListResponse:
        all_metas = [meta for _, meta in _load_all_metas(json_dir)]
        by_type = dict(sorted(Counter(m.doc_type.value for m in all_metas).items()))
        review_count = sum(1 for m in all_metas if m.needs_review)

        filtered = all_metas
        if doc_type is not None:
            filtered = [m for m in filtered if m.doc_type == doc_type]
        if needs_review is not None:
            filtered = [m for m in filtered if m.needs_review == needs_review]
        if q:
            needle = q.strip().lower()
            filtered = [
                m
                for m in filtered
                if needle in m.canonical_filename.lower()
                or needle in m.source_relpath.lower()
                or (m.title and needle in m.title.lower())
                or (m.issuer and needle in m.issuer.name.lower())
                or (m.invoice and m.invoice.invoice_number and needle in m.invoice.invoice_number.lower())
            ]

        filtered.sort(key=lambda m: (m.doc_date.isoformat() if m.doc_date else "0000-00-00", m.canonical_filename), reverse=True)
        return DocumentListResponse(
            total=len(all_metas),
            needs_review_count=review_count,
            by_type=by_type,
            items=filtered,
        )

    @app.get("/api/docs/{doc_id}", response_model=HealthDocumentMeta)
    def get_doc(doc_id: str) -> HealthDocumentMeta:
        _, meta = _find_by_id(json_dir, doc_id)
        return meta

    @app.put("/api/docs/{doc_id}", response_model=HealthDocumentMeta)
    def update_doc(doc_id: str, payload: DocumentUpdateRequest) -> HealthDocumentMeta:
        old_path, meta = _find_by_id(json_dir, doc_id)

        meta.doc_type = payload.doc_type
        meta.doc_subtype = payload.doc_subtype
        meta.doc_date = payload.doc_date
        meta.date_precision = payload.date_precision if payload.doc_date else "unknown"
        meta.title = payload.title or None
        meta.needs_review = payload.needs_review
        if not payload.needs_review:
            meta.review_reasons = []

        if payload.issuer_name and payload.issuer_name.strip():
            clean_name = payload.issuer_name.strip()
            meta.issuer = Issuer(name=clean_name, slug=slugify(clean_name))
        else:
            meta.issuer = None

        if payload.doc_type == DocType.RECHNUNG:
            inv = meta.invoice or InvoiceDetails()
            inv.invoice_number = payload.invoice_number or None
            inv.customer_number = payload.customer_number or None
            inv.amount_total = payload.amount_total
            inv.payment_status = payload.payment_status
            meta.invoice = inv

        ext = Path(meta.source_relpath).suffix
        meta.canonical_filename = format_canonical_filename(
            doc_date=meta.doc_date,
            doc_type=meta.doc_type,
            issuer=meta.issuer,
            title=meta.title,
            extension="" if meta.is_directory_unit else ext,
        )

        new_path = json_dir / f"{Path(meta.canonical_filename).stem}.json"
        new_path.write_text(meta.model_dump_json(indent=2), encoding="utf-8")
        if old_path != new_path and old_path.exists():
            old_path.unlink()

        return meta

    @app.get("/api/docs/{doc_id}/file")
    def get_doc_file(doc_id: str) -> FileResponse:
        _, meta = _find_by_id(json_dir, doc_id)
        target = (root / meta.source_relpath).resolve()
        if not target.is_relative_to(root):
            raise HTTPException(status_code=403, detail="Access denied")
        if not target.exists() or target.is_dir():
            raise HTTPException(status_code=404, detail="Preview not available for directory units or missing files")
        return FileResponse(target)

    return app


app = create_app()
