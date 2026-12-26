"""Deterministic (non-AI) rules for German medical, dental and lab invoices (Arztrechnungen)."""

from __future__ import annotations

import logging
from datetime import date, timedelta
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

REVIEW_TRIGGER_FLAGS: frozenset[str] = frozenset({
    "ocr_required", "reconciliation_mismatch", "missing_invoice_number", "missing_amount",
    "missing_positions", "missing_iban", "invalid_iban", "missing_date", "payment_reminder", "invoice_copy",
})

RULE_FLAG_LABELS: dict[str, str] = {
    "ocr_required": "Scan ohne Textebene (OCR erforderlich)",
    "reconciliation_mismatch": "Positionssumme weicht vom Rechnungsbetrag ab",
    "missing_invoice_number": "Rechnungsnummer fehlt",
    "missing_amount": "Rechnungsbetrag fehlt",
    "missing_positions": "Keine Positionen erkannt",
    "missing_iban": "IBAN fehlt",
    "invalid_iban": "IBAN-Prüfsumme ungültig",
    "missing_date": "Rechnungsdatum fehlt",
    "payment_reminder": "Mahnung / Zahlungserinnerung",
    "invoice_copy": "Rechnungskopie",
    "elevated_factor": "Erhöhter GOÄ/GOZ-Faktor (> 2,3x)",
    "third_party_billing": "Drittabrechnung (Abrechnungsstelle)",
    "lab_invoice": "Labor- / Institutsrechnung",
    "dental_invoice": "Zahnarzt-Rechnung (GOZ/GOÄ)",
    "due_date_estimated": "Fälligkeit aus Zahlungsziel berechnet",
}


class MedicalInvoiceRules:
    """Applies deterministic validation, enrichment, reconciliation and review rules to invoices."""

    def apply(self, parsed: dict[str, Any], *, fallback_stem: str = "", fallback_date: str | None = None) -> dict[str, Any]:
        """Enrich parsed medical invoice with rule flags, reconciliation, subtype, title and notes."""
        if parsed.get("empty_text"):
            return self._build_ocr_required_result(fallback_stem=fallback_stem, fallback_date=fallback_date)

        issuer_raw = parsed.get("issuer") if isinstance(parsed.get("issuer"), dict) else {}
        positions = list(parsed.get("positions") or [])
        is_reminder = bool(parsed.get("is_reminder"))
        doc_date = parsed.get("document_date") or parsed.get("invoice_date") or fallback_date
        inv_date = parsed.get("invoice_date") or fallback_date
        due_date, due_estimated = self._resolve_due_date(parsed.get("due_date"), inv_date, parsed.get("payment_term_days"))
        reconciled, pos_sum = self.check_reconciliation(
            positions, amount_total=parsed.get("amount_total"),
            material_costs=parsed.get("material_costs"), is_reminder=is_reminder,
        )
        doc_subtype = self._derive_subtype(issuer_raw, positions, is_reminder=is_reminder)
        rule_flags = self._evaluate_rules(
            parsed=parsed, issuer=issuer_raw, positions=positions,
            reconciled=reconciled, doc_subtype=doc_subtype, due_estimated=due_estimated,
        )
        t_from, t_to = self._derive_treatment_range(positions)
        issuer = self._clean_issuer(issuer_raw)
        invoice: dict[str, Any] = {
            "format_version": parsed.get("format_version") or "medical_invoice_v1",
            "invoice_number": parsed.get("invoice_number"), "patient_number": parsed.get("patient_number"),
            "customer_number": parsed.get("patient_number"), "invoice_date": inv_date, "due_date": due_date,
            "treatment_date_from": t_from, "treatment_date_to": t_to,
            "amount_total": parsed.get("amount_total"), "subtotal_honorarium": parsed.get("subtotal_honorarium"),
            "material_costs": parsed.get("material_costs"), "positions_sum": float(pos_sum) if pos_sum is not None else None,
            "currency": parsed.get("currency") or "EUR", "payment_status": "open" if is_reminder else "unknown",
            "is_reminder": is_reminder, "is_copy": bool(parsed.get("is_copy")),
            "diagnosis": parsed.get("diagnosis"), "diagnoses": list(parsed.get("diagnoses") or []),
            "ordered_by": parsed.get("ordered_by"), "positions": positions,
            "reconciled": reconciled, "rule_flags": rule_flags, "transaction_id": None,
        }
        return {
            "doc_type": "invoice", "doc_subtype": doc_subtype, "doc_date": doc_date,
            "date_precision": "day" if doc_date else "unknown",
            "title": self.build_title(issuer, invoice, fallback_stem=fallback_stem),
            "issuer": issuer, "recipient": parsed.get("recipient"),
            "needs_review": any(f in REVIEW_TRIGGER_FLAGS for f in rule_flags),
            "notes": self.build_notes(issuer, invoice, rule_flags), "invoice": invoice,
        }

    @staticmethod
    def _build_ocr_required_result(*, fallback_stem: str, fallback_date: str | None) -> dict[str, Any]:
        """Build a structured invoice stub for image-only scans lacking an OCR text layer."""
        return {
            "doc_type": "invoice", "doc_subtype": "scan_no_ocr", "doc_date": fallback_date,
            "date_precision": "day" if fallback_date else "unknown",
            "title": fallback_stem or "Arztrechnung (Scan ohne OCR)", "issuer": None, "recipient": None,
            "needs_review": True, "notes": RULE_FLAG_LABELS["ocr_required"],
            "invoice": {
                "format_version": "medical_invoice_v1", "invoice_number": None, "patient_number": None,
                "customer_number": None, "invoice_date": fallback_date, "due_date": None,
                "treatment_date_from": None, "treatment_date_to": None, "amount_total": None,
                "subtotal_honorarium": None, "material_costs": None, "positions_sum": None,
                "currency": "EUR", "payment_status": "unknown", "is_reminder": False, "is_copy": False,
                "diagnosis": None, "diagnoses": [], "ordered_by": None, "positions": [],
                "reconciled": False, "rule_flags": ["ocr_required"], "transaction_id": None,
            },
        }

    @staticmethod
    def check_reconciliation(
        positions: list[dict[str, Any]], *, amount_total: float | None, material_costs: float | None, is_reminder: bool,
    ) -> tuple[bool, Decimal | None]:
        """Verify Decimal equality between line-item positions and invoice total."""
        if is_reminder:
            return amount_total is not None, None
        if not positions or amount_total is None:
            return False, None
        pos_sum = sum((Decimal(str(p["amount"])) for p in positions if p.get("amount") is not None), Decimal("0.00")).quantize(Decimal("0.01"))
        target = Decimal(str(amount_total)).quantize(Decimal("0.01"))
        if pos_sum == target:
            return True, pos_sum
        if material_costs is not None and not any(p.get("is_material") for p in positions) and (pos_sum + Decimal(str(material_costs)).quantize(Decimal("0.01"))) == target:
            return True, pos_sum
        return False, pos_sum

    @staticmethod
    def _resolve_due_date(due_date: str | None, inv_date: str | None, term_days: int | None) -> tuple[str | None, bool]:
        """Return explicit due date or compute deterministically from invoice_date + term_days."""
        if due_date:
            return due_date, False
        if inv_date and term_days and 1 <= term_days <= 90:
            try:
                return (date.fromisoformat(inv_date) + timedelta(days=term_days)).isoformat(), True
            except ValueError:
                pass
        return None, False

    @staticmethod
    def _derive_subtype(issuer: dict[str, Any], positions: list[dict[str, Any]], *, is_reminder: bool) -> str:
        """Derive fine-grained invoice subtype (mahnung, labor, zahnarzt, honorar)."""
        if is_reminder:
            return "mahnung"
        blob = f"{issuer.get('specialty') or ''} {issuer.get('name') or ''}".lower()
        if any(k in blob for k in ("labor", "staber", "patholog", "lmu")):
            return "labor"
        if any(k in blob for k in ("zahn", "schmid", "berand")) or any(p.get("region") for p in positions):
            return "zahnarzt"
        return "honorar"

    @staticmethod
    def _evaluate_rules(
        *, parsed: dict[str, Any], issuer: dict[str, Any], positions: list[dict[str, Any]],
        reconciled: bool, doc_subtype: str, due_estimated: bool,
    ) -> list[str]:
        """Evaluate all deterministic medical-invoice business rules and return sorted flags."""
        flags: set[str] = set()
        is_reminder = bool(parsed.get("is_reminder"))
        if is_reminder:
            flags.add("payment_reminder")
        if parsed.get("is_copy"):
            flags.add("invoice_copy")
        if issuer.get("billing_service"):
            flags.add("third_party_billing")
        if doc_subtype in ("labor", "zahnarzt"):
            flags.add("lab_invoice" if doc_subtype == "labor" else "dental_invoice")
        if due_estimated:
            flags.add("due_date_estimated")
        if not parsed.get("invoice_number"):
            flags.add("missing_invoice_number")
        if parsed.get("amount_total") is None:
            flags.add("missing_amount")
        if not parsed.get("invoice_date"):
            flags.add("missing_date")
        if not issuer.get("iban"):
            flags.add("missing_iban")
        elif not issuer.get("iban_valid"):
            flags.add("invalid_iban")
        if not is_reminder:
            if not positions:
                flags.add("missing_positions")
            elif not reconciled:
                flags.add("reconciliation_mismatch")
        if any((p.get("factor") or 0) > 2.3 for p in positions):
            flags.add("elevated_factor")
        return sorted(flags)

    @staticmethod
    def _derive_treatment_range(positions: list[dict[str, Any]]) -> tuple[str | None, str | None]:
        """Compute earliest and latest position dates."""
        dates = sorted(str(p["date"]) for p in positions if p.get("date"))
        return (dates[0], dates[-1]) if dates else (None, None)

    @staticmethod
    def _clean_issuer(raw: dict[str, Any]) -> dict[str, Any] | None:
        """Strip internal helper keys from issuer dict."""
        if not raw.get("name") and not raw.get("iban"):
            return None
        return {k: raw.get(k) for k in ("name", "specialty", "address", "iban", "bic", "bank_name", "account_holder", "billing_service")}

    @staticmethod
    def build_title(issuer: dict[str, Any] | None, invoice: dict[str, Any], *, fallback_stem: str) -> str:
        """Build concise German document title."""
        prefix = "Mahnung" if invoice.get("is_reminder") else "Rechnung"
        num, doc_name = invoice.get("invoice_number"), (issuer.get("name") if isinstance(issuer, dict) else None)
        if num and doc_name:
            return f"{prefix} {num} · {doc_name}"
        return f"{prefix} · {doc_name}" if doc_name else (f"{prefix} {num}" if num else (fallback_stem or prefix))

    @staticmethod
    def build_notes(issuer: dict[str, Any] | None, invoice: dict[str, Any], rule_flags: list[str]) -> str | None:
        """Build concise German non-AI summary of extracted invoice rules and context."""
        parts: list[str] = []
        if invoice.get("diagnosis"):
            parts.append(f"Diagnose: {invoice['diagnosis']}")
        if invoice.get("ordered_by"):
            parts.append(f"Auftraggeber: {invoice['ordered_by']}")
        if isinstance(issuer, dict) and issuer.get("billing_service"):
            parts.append(f"Abrechnung über {issuer['billing_service']}")
        for flag in ("payment_reminder", "invoice_copy", "elevated_factor", "reconciliation_mismatch", "invalid_iban", "ocr_required"):
            if flag in rule_flags:
                parts.append(RULE_FLAG_LABELS[flag])
        return " · ".join(parts) if parts else None
