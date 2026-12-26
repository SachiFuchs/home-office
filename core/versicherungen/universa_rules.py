"""Deterministic (non-AI) rules for uniVersa 2026+ Leistungsabrechnungen, positions and notes."""

from __future__ import annotations

import logging
from decimal import Decimal
from typing import Any

logger = logging.getLogger(__name__)

# Deterministic mapping from uniVersa explanation codes to (rule_flag, German label)
ANNOTATION_CODE_RULES: dict[str, tuple[str, str]] = {
    "128": ("preventive_care", "Vorsorgeleistung (ohne SB/BRE-Anrechnung)"),
    "156": ("exclusion_or_correction", "Ausschluss / nicht erstattungsfähiges Mittel"),
    "230": ("tariff_own_share", "Tariflicher Eigenanteil"),
    "286": ("goae_correction", "DVT / medizinische Notwendigkeit"),
    "400": ("generic_hint", "Generikum-Hinweis"),
    "425": ("tariff_change_waiting_period", "Tarifwechsel-Wartezeit"),
    "430": ("deductible_applied", "Selbstbeteiligung (Tarifwechsel-Regel)"),
    "484": ("goodwill_payment", "Kulanzleistung (Einzelfallentscheidung)"),
    "485": ("direct_payout", "Direktzahlung an Rechnungssteller"),
    "490": ("goae_correction", "Heilmittel-Höchstbetrag überschritten"),
    "494": ("bre_deferred", "Zurückgestellt wegen Beitragsrückerstattung (BRE)"),
    "498": ("bre_deferred", "Zurückgestellt wegen Beitragsrückerstattung (BRE)"),
    "A19": ("goae_correction", "GOÄ-Ziffer gekürzt"),
}

# Deterministic mapping from unnumbered annotation titles to (rule_flag, German label)
TITLE_ANNOTATION_RULES: tuple[tuple[str, str, str], ...] = (
    ("duplikat", "duplicate", "Duplikat / Kopie (bereits bearbeitet)"),
    ("storno", "cancellation_reprocessed", "Storno und Nachbearbeitung"),
    ("direktüberweisung", "direct_payout", "Direktüberweisung an Rechnungssteller"),
    ("zu ihrer information", "goae_correction", "GOÄ-/Leistungshinweis"),
)

# Flags indicating an anomaly or manual check worth reviewing
REVIEW_TRIGGER_FLAGS: frozenset[str] = frozenset({
    "goae_correction", "exclusion_or_correction", "duplicate", "bre_deferred",
    "offset_applied", "cancellation_reprocessed", "reconciliation_mismatch",
})


class UniversaRules:
    """Applies deterministic, zero-AI rules to parsed uniVersa 2026+ settlement data."""

    def apply(self, parsed: dict[str, Any]) -> dict[str, Any]:
        """Enrich parsed settlement with rule flags, status, own share, title and German notes."""
        positions: list[dict[str, Any]] = []
        for raw_pos in parsed.get("positions", []):
            pos = dict(raw_pos)
            pos["rule_flags"] = self.evaluate_position_rules(pos)
            positions.append(pos)

        enriched = {**parsed, "positions": positions}
        reconciled = self.check_reconciliation(enriched)
        rule_flags = self.evaluate_settlement_rules(enriched, reconciled=reconciled)
        own_share = self.compute_own_share(enriched)
        status = self.derive_status(enriched, own_share=own_share, rule_flags=rule_flags)
        summary = enriched.get("summary") or {}

        settlement: dict[str, Any] = {
            "settlement_number": enriched.get("settlement_number"),
            "policy_number": enriched.get("policy_number"),
            "format_version": enriched.get("format_version"),
            "submitted_amount": summary.get("submitted_amount"),
            "reimbursed_amount": summary.get("tariff_benefit_amount"),
            "tariff_benefit_amount": summary.get("tariff_benefit_amount"),
            "own_share": own_share,
            "deductible_amount": summary.get("deductible_total"),
            "offset_amount": summary.get("offset_amount"),
            "payout_amount": summary.get("payout_amount"),
            "payout_recipients": enriched.get("payout_recipients") or [],
            "currency": "EUR",
            "status": status,
            "reconciled": reconciled,
            "rule_flags": rule_flags,
            "annotations": enriched.get("annotations") or [],
            "positions": positions,
            "aerzte_doc_id": None,
            "transaction_id": None,
        }
        return {
            "category": "abrechnung",
            "doc_subtype": None,
            "doc_date": enriched.get("doc_date"),
            "title": self.build_title(enriched),
            "needs_review": any(flag in REVIEW_TRIGGER_FLAGS for flag in rule_flags),
            "notes": self.build_notes_summary(enriched, rule_flags),
            "settlement": settlement,
            "contract": None,
        }

    def evaluate_position_rules(self, position: dict[str, Any]) -> list[str]:
        """Return sorted deterministic rule flags for a single settlement position."""
        flags: set[str] = set()
        if position.get("is_cancellation"):
            flags.add("cancellation_reprocessed")
        if (position.get("corrected_amount") or 0) > 0:
            flags.add("goae_correction")
        if (position.get("deferred_amount") or 0) > 0:
            flags.add("bre_deferred")
        if (position.get("tariff_own_share") or 0) > 0:
            flags.add("tariff_own_share")
        if (position.get("deductible_amount") or 0) > 0:
            flags.add("deductible_applied")
        desc = str(position.get("description") or "").lower()
        if "vorsorge" in desc:
            flags.add("preventive_care")

        for ann in position.get("annotations") or []:
            code = str(ann.get("code") or "").strip().upper()
            if code in ANNOTATION_CODE_RULES:
                flags.add(ANNOTATION_CODE_RULES[code][0])
            title_l = str(ann.get("title") or "").lower()
            for needle, flag, _ in TITLE_ANNOTATION_RULES:
                if needle in title_l:
                    flags.add(flag)
        return sorted(flags)

    def evaluate_settlement_rules(self, parsed: dict[str, Any], *, reconciled: bool = True) -> list[str]:
        """Aggregate document- and position-level deterministic rule flags."""
        flags: set[str] = set()
        for pos in parsed.get("positions") or []:
            flags.update(pos.get("rule_flags") or self.evaluate_position_rules(pos))
        summary = parsed.get("summary") or {}
        if (summary.get("offset_amount") or 0) > 0:
            flags.add("offset_applied")
        if (summary.get("deductible_total") or 0) > 0:
            flags.add("deductible_applied")
        for ann in parsed.get("annotations") or []:
            ann_type = str(ann.get("type") or "").lower()
            if ann_type == "verrechnung":
                flags.add("offset_applied")
            elif ann_type == "bre":
                flags.add("bre_deferred")
        if not reconciled:
            flags.add("reconciliation_mismatch")
        return sorted(flags)

    @staticmethod
    def check_reconciliation(parsed: dict[str, Any]) -> bool:
        """Verify Decimal equality between extracted positions and PDF summary totals."""
        positions = parsed.get("positions") or []
        summary = parsed.get("summary") or {}
        if not positions or summary.get("submitted_amount") is None or summary.get("tariff_benefit_amount") is None:
            return False
        pos_submitted = sum(
            (Decimal(str(p["invoice_amount"])) for p in positions if not p.get("is_cancellation") and p.get("invoice_amount") is not None),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        pos_reimb = sum(
            (Decimal(str(p["reimbursed_amount"])) for p in positions if p.get("reimbursed_amount") is not None),
            Decimal("0.00"),
        ).quantize(Decimal("0.01"))
        pdf_submitted = Decimal(str(summary["submitted_amount"])).quantize(Decimal("0.01"))
        pdf_reimb = Decimal(str(summary["tariff_benefit_amount"])).quantize(Decimal("0.01"))
        return pos_submitted == pdf_submitted and pos_reimb == pdf_reimb

    @staticmethod
    def compute_own_share(parsed: dict[str, Any]) -> float:
        """Compute true Decimal own share from active (non-cancelled) positions."""
        positions = parsed.get("positions") or []
        active = [p for p in positions if not p.get("is_cancellation")]
        if not active:
            return 0.0
        submitted = sum(
            (Decimal(str(p["invoice_amount"])) for p in active if p.get("invoice_amount") is not None),
            Decimal("0.00"),
        )
        reimbursed = sum(
            (Decimal(str(p["reimbursed_amount"])) for p in active if p.get("reimbursed_amount") is not None),
            Decimal("0.00"),
        )
        diff = (submitted - reimbursed).quantize(Decimal("0.01"))
        return float(max(diff, Decimal("0.00")))

    @staticmethod
    def derive_status(parsed: dict[str, Any], *, own_share: float, rule_flags: list[str]) -> str:
        """Deterministically derive settlement status from amounts and rule flags."""
        summary = parsed.get("summary") or {}
        submitted = Decimal(str(summary.get("submitted_amount") or 0)).quantize(Decimal("0.01"))
        benefit = Decimal(str(summary.get("tariff_benefit_amount") or 0)).quantize(Decimal("0.01"))
        payout = Decimal(str(summary.get("payout_amount") or 0)).quantize(Decimal("0.01"))
        deductible = Decimal(str(summary.get("deductible_total") or 0)).quantize(Decimal("0.01"))
        own = Decimal(str(own_share)).quantize(Decimal("0.01"))

        if submitted <= Decimal("0.00"):
            return "unknown"
        if "cancellation_reprocessed" in rule_flags and benefit == Decimal("0.00") and payout > Decimal("0.00") and own == Decimal("0.00"):
            return "reimbursed"
        if benefit > Decimal("0.00"):
            return "reimbursed" if own == Decimal("0.00") else "partial"
        if "bre_deferred" in rule_flags:
            return "open"
        if deductible > Decimal("0.00") and deductible >= submitted:
            return "deductible"
        if "duplicate" in rule_flags or benefit == Decimal("0.00"):
            return "rejected"
        return "unknown"

    @staticmethod
    def build_title(parsed: dict[str, Any]) -> str:
        """Build a concise human-readable German title from settlement number and receipts."""
        number = parsed.get("settlement_number") or "Abrechnung"
        unique_receipts: list[tuple[str, str]] = []
        seen: set[str] = set()
        for pos in parsed.get("positions") or []:
            rno = str(pos.get("receipt_number") or "")
            if rno and rno not in seen:
                seen.add(rno)
                unique_receipts.append((rno, str(pos.get("description") or "").strip()))
        if len(unique_receipts) == 1 and unique_receipts[0][1]:
            return f"Leistungsabrechnung {number} · {unique_receipts[0][1]}"
        if len(unique_receipts) > 1:
            return f"Leistungsabrechnung {number} ({len(unique_receipts)} Belege)"
        return f"Leistungsabrechnung {number}"

    @staticmethod
    def build_notes_summary(parsed: dict[str, Any], rule_flags: list[str]) -> str | None:
        """Build a concise German summary of extracted annotations and rules (without AI)."""
        parts: list[str] = []
        summary = parsed.get("summary") or {}
        if "direct_payout" in rule_flags:
            surnames = {
                str(p.get("insured_person") or "").split(",")[0].strip().split()[-1].lower()
                for p in (parsed.get("positions") or []) if p.get("insured_person")
            }
            recips = [
                str(r["recipient"]) for r in (parsed.get("payout_recipients") or [])
                if r.get("recipient") and not any(sn in str(r["recipient"]).lower() for sn in surnames if sn)
            ]
            parts.append(f"Direktzahlung{(' an ' + ', '.join(recips)) if recips else ''} (485)")
        if "offset_applied" in rule_flags and summary.get("offset_amount"):
            parts.append(f"Verrechnung Offene Forderung: {summary['offset_amount']:.2f} EUR".replace(".", ","))
        if "deductible_applied" in rule_flags and summary.get("deductible_total"):
            parts.append(f"Selbstbeteiligung: {summary['deductible_total']:.2f} EUR".replace(".", ","))
        if "goae_correction" in rule_flags:
            corr = sum(
                (Decimal(str(p["corrected_amount"])) for p in (parsed.get("positions") or [])
                 if not p.get("is_cancellation") and (p.get("corrected_amount") or 0) > 0),
                Decimal("0.00"),
            )
            parts.append(f"GOÄ-/Rechnungskorrektur: {corr:.2f} EUR".replace(".", ",") if corr > 0 else "GOÄ-/Leistungskorrektur")
        for flag, label in (
            ("bre_deferred", "BRE-Zurückstellung (Beitragsrückerstattung)"),
            ("duplicate", "Duplikat/Kopie erkannt"),
            ("cancellation_reprocessed", "Storno und Nachbearbeitung"),
            ("preventive_care", "Vorsorgeleistung (128)"),
            ("tariff_change_waiting_period", "Tarifwechsel-Wartezeit (425)"),
            ("generic_hint", "Generikum-Hinweis (400)"),
            ("reconciliation_mismatch", "Summenabweichung prüfen"),
        ):
            if flag in rule_flags:
                parts.append(label)
        return " · ".join(parts) if parts else None
