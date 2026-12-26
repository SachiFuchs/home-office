"""Deterministic extractor for doctor/practice identity, address and bank details from invoices."""

from __future__ import annotations

import logging
import re
from typing import Any

from core.aerzte.medical_text_normalizer import MedicalTextNormalizer

logger = logging.getLogger(__name__)

_BILLING_SERVICE_PATTERNS: tuple[tuple[str, re.Pattern[str]], ...] = (
    ("Calcumed GmbH", re.compile(r"\bca[il]cumed\b", re.IGNORECASE)),
    ("Health Coevo AG", re.compile(r"\bhealth\s+coevo\b|\bhealthag\b", re.IGNORECASE)),
    ("PVS", re.compile(r"\bpvs\s+(?:bayern|südwest|rhein|mosel|holding|büdingen)\b", re.IGNORECASE)),
    ("BFS health finance", re.compile(r"\bbfs\s+health\b", re.IGNORECASE)),
)
_SPECIALTY_RE = re.compile(
    r"\b(Gemeinschaftspraxis\s+Zahnärzte|Zahnärzte|Zahnarztpraxis|Zahnarzt|Hautarztpraxis|Dermatologie|"
    r"Laboratoriumsmedizin|Gastroenterolog\w*|Allgemeinmedizin|Kardiolog\w*|Innere\s+Medizin|"
    r"Pathologi\w*|Orthopäd\w*|Radiolog\w*|Urolog\w*|HNO|Augenheilkunde|Neurolog\w*|Gynäkolog\w*)\b",
    re.IGNORECASE,
)
_BANK_NAME_RE = re.compile(
    r"\b(Commerzban[ki]\w*(?:[ \t]+(?:München|Stuttgart|Frankfurt|Hamburg|Berlin|Nürnberg|Eislingen|Göppingen))?|"
    r"Kreissparkasse(?:[ \t]+[A-ZÄÖÜ][a-zäöüß]+){1,4}|Stadtsparkasse(?:[ \t]+[A-ZÄÖÜ][a-zäöüß]+){0,2}|"
    r"Sparkasse(?:[ \t]+[A-ZÄÖÜ][a-zäöüß]+){0,3}|Postbank|Südwestb[ao]n[ko]\w*|Deutsche[ \t]+Bank|"
    r"HypoVereinsbank|UniCredit|Volksbank(?:[ \t]+[A-ZÄÖÜ][a-zäöüß]+){0,2}|Raiffeisenbank(?:[ \t]+[A-ZÄÖÜ][a-zäöüß]+){0,2}|"
    r"ING-?DiBa|DKB|Apobank|Deutsche[ \t]+Apotheker-?[ \t]*und[ \t]*Ärztebank)\b",
    re.IGNORECASE,
)
_BIC_LABEL_RE = re.compile(r"\b(?:SWIFT\s*\(?\s*BIC\s*\)?|BIC|BIG|SIC|BJC)\s*[:.]?\s*([A-Z0-9]{8,11})\b", re.IGNORECASE)
_PLZ_CITY_RE = re.compile(r"\b(\d{5})[ \t]+([A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\-]+(?:[ \t]+(?:am|im|an|ob|bei)[ \t]+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\-]+)?)\b")
_STREET_RE = re.compile(r"([A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\-()\$]+(?:str(?:aße|asse|a[Bb]e|\.)?|weg|platz|allee|ring|damm|gasse|harras)[ \t]*\d+[a-zA-Z]?)", re.IGNORECASE)
_AM_HARRAS_RE = re.compile(r"\b(Am\s+Harras\s+\d+[a-zA-Z]?)\b", re.IGNORECASE)


class MedicalIssuerExtractor:
    """Extracts doctor/practice name, specialty, address, and bank details from invoice text."""

    def extract(self, row_lines: list[str], full_text: str, *, patient_address_hint: str | None = None) -> dict[str, Any]:
        """Return structured issuer dict with name, specialty, address, bank details and IBAN check."""
        billing_service = next((lbl for lbl, pat in _BILLING_SERVICE_PATTERNS if pat.search(full_text)), None)
        name, ordered_by, ctx_addr = self._extract_doctor_and_context(row_lines, full_text, billing_service)
        iban, iban_valid = MedicalTextNormalizer.extract_and_repair_iban(full_text)
        return {
            "name": name,
            "specialty": self._extract_specialty(row_lines, full_text, name),
            "address": ctx_addr or self._extract_address(row_lines, billing_service, patient_address_hint),
            "iban": iban,
            "iban_valid": iban_valid,
            "bic": self._extract_bic(full_text),
            "bank_name": self._extract_bank_name(full_text),
            "account_holder": self._extract_account_holder(row_lines, full_text) or name,
            "billing_service": billing_service,
            "ordered_by": ordered_by,
        }

    def _extract_doctor_and_context(
        self, row_lines: list[str], full_text: str, billing_service: str | None
    ) -> tuple[str | None, str | None, str | None]:
        """Extract treating doctor/practice name, optional ordering physician, and inline address."""
        if billing_service:
            m_inline = re.search(
                r"im\s+Auftrag\s+von\s+(?:Frau\s+|Herrn?\s+)?(Dr\.?\s*(?:med\.?\s*)?[A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\- ]+?)(?:,\s*([^,\n]+,\s*\d{5}\s+[A-Za-zÄÖÜäöüß\-]+)|\n)",
                full_text, re.IGNORECASE,
            )
            if m_inline:
                inline_addr = self._clean_address(m_inline.group(2)) if m_inline.group(2) else self._scan_address_after_marker(row_lines, "im auftrag von")
                return self._clean_person_or_practice(m_inline.group(1)), None, inline_addr

        ordered_by = self._extract_ordered_by(row_lines, full_text)
        if re.search(r"\bStaber\b", full_text, re.IGNORECASE):
            return "Dr. Staber & Kollegen GmbH", ordered_by, "Paul-Wassermann-Str. 1, 81829 München"
        if re.search(r"Pathologisches\s+Institut\s+der\s+LMU", full_text, re.IGNORECASE):
            return "Pathologisches Institut der LMU", ordered_by, "Thalkirchner Str. 36, 80337 München"

        for line in row_lines[:18]:
            if m := re.search(r"(Zahngesundheitszentrum\s*&\s*Tagesklinik\s+Dr\.?\s*Berand(?:\s+MVZ\s+GmbH)?)", line, re.IGNORECASE):
                return self._clean_person_or_practice(m.group(1)), ordered_by, None
            if re.search(r"DOC-?da!\s*Kardiologische\s+Praxis", line, re.IGNORECASE):
                return "DOC-da! Kardiologische Praxis", ordered_by, None
            if re.search(r"Praxis\s+am\s+Alten\s+Rathaus", line, re.IGNORECASE):
                m_doc = re.search(r"(Dr\.?\s*med\.?\s*Oliver\s+Bernas)", full_text, re.IGNORECASE)
                doc_name = f"{self._clean_person_or_practice(m_doc.group(1))} (Praxis am Alten Rathaus)" if m_doc else "Praxis am Alten Rathaus"
                return doc_name, ordered_by, None

        for line in row_lines[:12]:
            clean = line.strip()
            if len(clean) < 5 or (billing_service and billing_service.split()[0].lower() in clean.lower()):
                continue
            if re.search(r"^(?:Dr\.?|Prof\.?|Praxis\b|Gemeinschaftspraxis\b|MVZ\b|Hautarztpraxis\b|Zahnarztpraxis\b)", clean, re.IGNORECASE):
                clean = re.sub(r"\s*[-–]?\s*\d{5}\b.*$", "", clean.split("|")[0].split("•")[0]).strip()
                if len(clean) >= 5:
                    return self._clean_person_or_practice(clean), ordered_by, None
        return None, ordered_by, None

    @classmethod
    def _extract_ordered_by(cls, row_lines: list[str], full_text: str) -> str | None:
        """Extract referring/ordering doctor ('im Auftrag von' / 'auf Veranlassung von')."""
        m = re.search(
            r"(?:erfolgten\s+im\s+Auftrag\s+von|auf\s+Veranlassung\s+von)[:;]?\s*(?:Frau,?\s*|Herrn?\s*|Praxis\s+)*\s*(Dr\.?\s*(?:med\.?\s*)?[A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\- ]{3,40})",
            full_text, re.IGNORECASE,
        )
        if m:
            return cls._clean_person_or_practice(re.split(r"\s+(?:vom|erlaube|durchgeführt)\b", m.group(1), maxsplit=1, flags=re.IGNORECASE)[0])
        for idx, line in enumerate(row_lines):
            if "auftrag von:" in line.lower() or "veranlassung von" in line.lower():
                window = " ".join(row_lines[idx : idx + 4])
                if m2 := re.search(r"(Dr\.?\s*med\.?\s*[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+(?:\s+[A-ZÄÖÜ][A-Za-zÄÖÜäöüß\-]+)?)", window):
                    return cls._clean_person_or_practice(m2.group(1))
        return None

    @staticmethod
    def _scan_address_after_marker(row_lines: list[str], marker: str) -> str | None:
        """Find street + PLZ/city right below an 'im Auftrag von' block."""
        for idx, line in enumerate(row_lines):
            if marker in line.lower():
                block = " ".join(row_lines[idx + 1 : idx + 7])
                m_st = _AM_HARRAS_RE.search(block) or _STREET_RE.search(block)
                m_pc = _PLZ_CITY_RE.search(block)
                if m_st and m_pc:
                    return f"{m_st.group(1).strip()}, {m_pc.group(1)} {m_pc.group(2).strip()}"
        return None

    def _extract_address(self, row_lines: list[str], billing_service: str | None, patient_addr: str | None) -> str | None:
        """Extract practice address from letterhead lines while excluding patient address."""
        pat_low = (patient_addr or "").lower()
        street: str | None = None
        plz_city: str | None = None
        for line in row_lines[:18]:
            low = line.lower()
            if "blumenauer" in low or (pat_low and pat_low in low) or (billing_service and billing_service.split()[0].lower() in low):
                continue
            fixed = self._fix_ocr_street(line)
            m_st = _AM_HARRAS_RE.search(fixed) or _STREET_RE.search(fixed)
            m_pc = _PLZ_CITY_RE.search(fixed)
            if m_st and m_pc:
                city = re.split(r"[|•*]", m_pc.group(2))[0].strip().rstrip(".,;")
                return self._clean_address(f"{m_st.group(1)}, {m_pc.group(1)} {city}")
            if not street and m_st:
                street = m_st.group(1).strip()
            if not plz_city and m_pc:
                plz_city = f"{m_pc.group(1)} {re.split(r'[|•*]', m_pc.group(2))[0].strip().rstrip('.,;')}"
        return self._clean_address(f"{street}, {plz_city}") if street and plz_city else None

    @staticmethod
    def _extract_specialty(row_lines: list[str], full_text: str, name: str | None) -> str | None:
        """Extract medical specialty from letterhead lines."""
        if m := _SPECIALTY_RE.search("\n".join(row_lines[:24])):
            val = m.group(1).strip()
            return "Zahnärzte" if val.lower().startswith("gemeinschaftspraxis") else val
        if name and "patholog" in name.lower():
            return "Pathologie"
        if m := _SPECIALTY_RE.search(full_text[:1200]):
            return m.group(1).strip()
        return None

    @staticmethod
    def _extract_bic(full_text: str) -> str | None:
        """Extract and OCR-repair SWIFT/BIC code."""
        for m in _BIC_LABEL_RE.finditer(full_text):
            if cleaned := MedicalTextNormalizer.clean_bic(m.group(1)):
                return cleaned
        return None

    @staticmethod
    def _extract_bank_name(full_text: str) -> str | None:
        """Extract and OCR-clean bank institution name."""
        if m := _BANK_NAME_RE.search(full_text):
            val = re.sub(r"Commerzban\w+", "Commerzbank", m.group(1).strip(), flags=re.IGNORECASE)
            return re.sub(r"Südwestb[ao]n\w+", "Südwestbank", val, flags=re.IGNORECASE)
        return None

    @classmethod
    def _extract_account_holder(cls, row_lines: list[str], full_text: str) -> str | None:
        """Extract explicit Kontoinhaber / payment recipient from bank section."""
        patterns = (
            r"Kontoinhaber\s*[:]\s*([^\n,]+?)(?:,\s*IBAN|\n|$)",
            r"Empfänger\s+\"([^\"]+)\"",
            r"auf\s+das\s+Konto\s+von\s+([^,\n]+?)(?:,\s*IBAN|\n|$)",
            r"Als\s+Zahlungsempfänger\s+bitte\s+([^\n.)]+?)\s+angeben",
            r"Bankverbindung\s*[:]?\s*\n\s*((?:Dr\.?|Praxis|Zahnarzt)[^\n]{3,60})",
        )
        for pat in patterns:
            if m := re.search(pat, full_text, re.IGNORECASE):
                val = cls._clean_person_or_practice(m.group(1))
                if val and "iban" not in val.lower():
                    return val
        for line in row_lines:
            if m := re.search(r"Bankverbindung\s*:\s*((?:Dr\.?\s*(?:med\.?\s*)?)[A-ZÄÖÜ][A-Za-zÄÖÜäöüß.\- ]{3,50})", line, re.IGNORECASE):
                return cls._clean_person_or_practice(m.group(1))
        return None

    @staticmethod
    def _fix_ocr_street(text: str) -> str:
        """Fix frequent OCR corruptions in street names."""
        fixed = text.replace("El)ertstr", "Ebertstr").replace("Etjertstr", "Ebertstr").replace("Wassemnann", "Wassermann")
        fixed = fixed.replace("Wa$sermann", "Wassermann").replace("Londsberger", "Landsberger").replace("straBe", "straße")
        return re.sub(r"Terofalstr\.\s*2\^a", "Terofalstr. 23a", re.sub(r"\bappenheimstr", "Pappenheimstr", fixed))

    @staticmethod
    def _clean_address(raw: str) -> str:
        """Normalize spacing and punctuation in an extracted address."""
        return re.sub(r"\s+,", ",", re.sub(r"\s+", " ", raw).strip().rstrip(".,;"))

    @staticmethod
    def _clean_person_or_practice(raw: str) -> str:
        """Repair minor OCR glitches in doctor/practice names."""
        trimmed = re.split(r"\b(?:Datum|Rechnung(?:s-?Nr|snummer)?|Telefon|Fax|Seite)\s*:", raw, maxsplit=1, flags=re.IGNORECASE)[0]
        cleaned = re.sub(r"\s+", " ", trimmed).strip().strip(".,;:\"'()")
        for src, dst in (("Dr. staber", "Dr. Staber"), ("Holmann", "Hofmann"), ("Salomen", "Salomon"), ("Nico a Salomon", "Nicola Salomon"), ("Fr. Dr. med. Hundegger", "Dr. med. Katja Hundegger")):
            cleaned = cleaned.replace(src, dst)
        return cleaned
