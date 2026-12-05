"""Pydantic v2 specification models (Single Source of Truth for core and web)."""

from datetime import date, datetime
from decimal import Decimal
from typing import Literal

from pydantic import BaseModel, Field

from core.spec.document_types import DocType


class Issuer(BaseModel):
    """Normalized medical provider, lab, or institution."""

    name: str
    slug: str
    specialty: str | None = None
    address: str | None = None
    iban: str | None = None


class InvoiceLineItem(BaseModel):
    """Single billed medical service line (e.g. GOÄ / GOZ)."""

    service_date: date | None = None
    code: str | None = None
    description: str
    factor: Decimal | None = None
    amount: Decimal


class InvoiceDetails(BaseModel):
    """Structured metadata for medical/lab invoices and payment reminders."""

    invoice_number: str | None = None
    customer_number: str | None = None
    amount_total: Decimal | None = None
    currency: str = "EUR"
    due_date: date | None = None
    is_reminder: bool = False
    line_items: list[InvoiceLineItem] = Field(default_factory=list)
    payment_status: Literal["unknown", "open", "paid"] = "unknown"
    insurance_claim_id: str | None = None


class FindingsDetails(BaseModel):
    """Structured metadata for medical reports, lab results, and imaging."""

    examination_date: date | None = None
    modality: str | None = None
    body_region: str | None = None
    diagnosis: list[str] = Field(default_factory=list)
    summary: str | None = None


class PrescriptionDetails(BaseModel):
    """Structured metadata for prescriptions."""

    medications: list[str] = Field(default_factory=list)
    redeemed: bool | None = None
    valid_until: date | None = None


class HealthDocumentMeta(BaseModel):
    """Canonical sidecar JSON schema stored in .json/<stem>.json."""

    schema_version: str = "1.0"
    doc_id: str
    doc_type: DocType
    doc_subtype: str | None = None
    doc_date: date | None = None
    date_precision: Literal["day", "month", "year", "unknown"] = "day"
    issuer: Issuer | None = None
    patient: str = "Sachindra"
    title: str | None = None
    source_relpath: str
    canonical_filename: str
    is_directory_unit: bool = False
    tags: list[str] = Field(default_factory=list)
    confidence: float = Field(default=0.0, ge=0.0, le=1.0)
    needs_review: bool = False
    review_reasons: list[str] = Field(default_factory=list)
    extracted_at: datetime
    invoice: InvoiceDetails | None = None
    findings: FindingsDetails | None = None
    prescription: PrescriptionDetails | None = None
