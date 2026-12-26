"""Lab value aggregation, synonym normalization, and matrix builder for Aerzte documents."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

# Canonical mapping rules: (regex_pattern_on_lowercase_name, unit_hint_or_None, canonical_name, canonical_category)
# unit_hint: "pct" matches % unit, "abs" matches non-% unit, "mmol_mol" matches mmol/mol, None matches any.
_CANONICAL_RULES: list[tuple[str, str | None, str, str | None]] = [
    # Blutbild
    (r"^erythro[cz]yten$", None, "Erythrozyten", "Blutbild"),
    (r"^leukozyten$", None, "Leukozyten", "Blutbild"),
    (r"^thrombozyten$", None, "Thrombozyten", "Blutbild"),
    (r"^h[äa]moglobin$", None, "Hämoglobin", "Blutbild"),
    (r"^h[äa]matokrit$", None, "Hämatokrit", "Blutbild"),
    (r"^mcv$", None, "MCV", "Blutbild"),
    (r"^mchc$", None, "MCHC", "Blutbild"),
    (r"^(mch|mch\s*\(hbe\)|hbe|hbe\s*\(mch\))$", None, "MCH (HbE)", "Blutbild"),
    (r"^(rdw|rdw\s*\(.*\)|red cell distribution width\s*\(rdw\))$", None, "RDW", "Blutbild"),
    (r"^(mpv|mpv\s*\(.*\)|thrombozytenvolumen,\s*mittleres(\s*\(mpv\))?)$", None, "MPV", "Blutbild"),
    (r"^normoblasten$", None, "Normoblasten", "Differentialblutbild"),
    # Differentialblutbild (%) vs (absolut)
    (r"^basophile(\s+gr\.?|\s+granulozyten)?(\s*\(%\))?$", "pct", "Basophile (%)", "Differentialblutbild"),
    (r"^basophile(\s+granulozyten)?[\s,]*(abs\.?|absolut|\(abs\.?\)|\(absolut\))$", None, "Basophile (absolut)", "Differentialblutbild"),
    (r"^eosinophile(\s+gr\.?|\s+granulozyten)?(\s*\(%\))?$", "pct", "Eosinophile (%)", "Differentialblutbild"),
    (r"^eosinophile(\s+granulozyten)?[\s,]*(abs\.?|absolut|\(abs\.?\)|\(absolut\))$", None, "Eosinophile (absolut)", "Differentialblutbild"),
    (r"^lymphozyten(\s*\(%\))?$", "pct", "Lymphozyten (%)", "Differentialblutbild"),
    (r"^lymphozyten[\s,]*(abs\.?|absolut|\(abs\.?\)|\(absolut\))$", None, "Lymphozyten (absolut)", "Differentialblutbild"),
    (r"^monozyten(\s*\(%\))?$", "pct", "Monozyten (%)", "Differentialblutbild"),
    (r"^monozyten[\s,]*(abs\.?|absolut|\(abs\.?\)|\(absolut\))$", None, "Monozyten (absolut)", "Differentialblutbild"),
    (r"^neutrophile(\s+granulozyten)?(\s*\(%\))?$", "pct", "Neutrophile (%)", "Differentialblutbild"),
    (r"^neutrophile(\s+granulozyten)?[\s,]*(abs\.?|absolut|\(abs\.?\)|\(absolut\))$", None, "Neutrophile (absolut)", "Differentialblutbild"),
    # Leber & Galle
    (r"^(gpt|gpt\s*\(al[ae]?t\)|alat\s*\(gpt\)|alanin-aminotransf\.?\s*\(alt/gpt\)|alanin-aminotransferase\s*\(alt/gpt\))$", None, "GPT (ALT)", "Leber"),
    (r"^(got|got\s*\(ast\)|aspartat-aminotransf\.?\s*\(ast/got\)|aspartat-aminotransferase\s*\(ast/got\))$", None, "GOT (AST)", "Leber"),
    (r"^(ggt|g-gt|y-gt|gamma-gt|gamma-glutamyltransferase\s*\(.*\)|γ-glutamyltransferase\s*\(.*\))$", None, "GGT", "Leber"),
    (r"^(ap|alk\.?\s*phosphatase(\s*\(ap\))?|alkalische\s*phosphatase)$", None, "AP (Alkalische Phosphatase)", "Leber"),
    (r"^bilirubin[,\s]+gesamt(es)?$", None, "Bilirubin gesamt", "Leber"),
    (r"^bilirubin\s+direkt$", None, "Bilirubin direkt", "Leber"),
    (r"^bilirubin\s+indirekt$", None, "Bilirubin indirekt", "Leber"),
    (r"^cholinesterase$", None, "Cholinesterase", "Leber"),
    # Pankreas
    (r"^(a-amylase|alpha-amylase)$", None, "Alpha-Amylase", "Pankreas"),
    (r"^(pankreas-a-amylase|pankreas-alpha-amylase|amylase\s*\(pankr\.?\))$", None, "Pankreas-Amylase", "Pankreas"),
    (r"^lipase$", None, "Lipase", "Pankreas"),
    # Niere
    (r"^(kreatinin|creatinin)(\s*\(.*\)|\s+enzym\.?|\s+enzymatisch|\s+im\s+serum)?$", None, "Kreatinin", "Niere"),
    (r"^(egfr\s*\(mdrd\)|gfr\s*\(mdrd.*\))$", None, "eGFR (MDRD)", "Niere"),
    (r"^(ckd-epi|gfr\s*\(ckd-epi.*\)|glom\.\s*filtr\.\s*rate\s*\(ckd-epi\))$", None, "GFR (CKD-EPI)", "Niere"),
    (r"^harnstoff(\s*\(s\))?$", None, "Harnstoff", "Niere"),
    (r"^harnstoff-n$", None, "Harnstoff-N", "Niere"),
    (r"^harns[äa]ure$", None, "Harnsäure", "Niere"),
    # Elektrolyte
    (r"^natrium$", None, "Natrium", "Elektrolyte"),
    (r"^kalium(\s*\(ise\))?$", None, "Kalium", "Elektrolyte"),
    (r"^calcium$", None, "Calcium", "Elektrolyte"),
    (r"^magnesium(\s*\(s\))?$", None, "Magnesium", "Elektrolyte"),
    (r"^chlorid$", None, "Chlorid", "Elektrolyte"),
    # Entzündung
    (r"^(crp|c-reaktives\s+protein(\s*\(crp\))?|crp\s*\(c-reaktives\s+protein\))$", None, "CRP", "Entzündung"),
    (r"^(blutsenkung\s*1\s*h|blutk[öo]rperchen-senkung|bsg\s*\(edta-blut\))$", None, "BSG / Blutsenkung 1 h", "Entzündung"),
    # Stoffwechsel / Diabetes / Lipide
    (r"^(gluco[sz]e|gluko[sz]e|blutzucker)(\s*\(basal\)|\s*\(natriumfluorid\)|\s+im\s+serum(\s*\(n[üu]chtern\))?)?$", None, "Glucose", "Stoffwechsel"),
    (r"^(hba1c|h[äa]moglobin\s+a1c).*", "mmol_mol", "HbA1c (IFCC, mmol/mol)", "Stoffwechsel"),
    (r"^(hba1c|h[äa]moglobin\s+a1c).*", "pct", "HbA1c (%)", "Stoffwechsel"),
    (r"^cholesterin$", None, "Cholesterin", "Lipide"),
    (r"^hdl[\s-]*(geb\.\s*)?cholesterin$", None, "HDL-Cholesterin", "Lipide"),
    (r"^ldl[\s-]*(geb\.\s*)?cholesterin(\s*\((hom\.|rechn\.)\))?$", None, "LDL-Cholesterin", "Lipide"),
    (r"^(chol\.?/hdl-quot\.?|cholesterin/hdl-quotient)$", None, "Cholesterin/HDL-Quotient", "Lipide"),
    (r"^ldl/hdl-quotient$", None, "LDL/HDL-Quotient", "Lipide"),
    (r"^trigly[cz]eride$", None, "Triglyceride", "Lipide"),
    # Schilddrüse
    (r"^(tsh|tsh[\s-]*basal(\s*\(hochsensitiv\))?|thyreotropin\s*\(tsh\))$", None, "TSH", "Schilddrüse"),
    (r"^(ft3|freies\s+trijodthyronin(\s*\(ft3\))?)$", None, "fT3", "Schilddrüse"),
    (r"^(ft4|freies\s+thyroxin(\s*\(ft4\))?)$", None, "fT4", "Schilddrüse"),
    # Herz / Muskel / Enzyme
    (r"^(ck\s+gesamt|ck\(nac\)\s+gesamt|creatinkinase\s*\(ck\))$", None, "CK (Creatinkinase)", "Herz & Muskel"),
    (r"^(ldh|lactatdehydrogenase\s*\(ldh\))$", None, "LDH", "Klinische Chemie"),
    # Eisenstoffwechsel
    (r"^eisen(\s+im\s+serum)?$", None, "Eisen", "Eisenstoffwechsel"),
    (r"^transferrin-?s[äa]ttigung$", None, "Transferrin-Sättigung", "Eisenstoffwechsel"),
    # Eiweißelektrophorese
    (r"^(gesamteiwei[ßs]|eiwei[ßs][,\s]+(\(gesamt\)|gesamt))$", None, "Gesamteiweiß", "Eiweißelektrophorese"),
    (r"^albumin(\s*\(%\)|\s*\(elektrophorese\))?$", "pct", "Albumin (%)", "Eiweißelektrophorese"),
    (r"^albumin(\s*\(elektrophorese\))?$", "abs", "Albumin (g/l)", "Eiweißelektrophorese"),
    (r"^alpha-1-globulin(\s*\(%\))?$", "pct", "Alpha-1-Globulin (%)", "Eiweißelektrophorese"),
    (r"^alpha-2-globulin(\s*\(%\))?$", "pct", "Alpha-2-Globulin (%)", "Eiweißelektrophorese"),
    (r"^beta-globulin(\s*\(%\))?$", "pct", "Beta-Globulin (%)", "Eiweißelektrophorese"),
    (r"^gamma-globulin(\s*\(%\))?$", "pct", "Gamma-Globulin (%)", "Eiweißelektrophorese"),
    # Gerinnung
    (r"^(quick\(e\)|quick/tpz)$", None, "Quick / TPZ", "Gerinnung"),
    # Stuhl / Tumormarker
    (r"^calprotectin\s*\((f|stuhl)\)$", None, "Calprotectin (Stuhl)", "Stuhldiagnostik"),
    (r"^(a1-fetoprotein\s+tumormarker|alpha-1-fetoprotein\s*\(afp\))$", None, "Alpha-1-Fetoprotein (AFP)", "Tumormarker"),
]

_COMPILED_RULES: list[tuple[re.Pattern[str], str | None, str, str | None]] = [
    (re.compile(pat, re.IGNORECASE), unit_hint, canon_name, canon_cat)
    for pat, unit_hint, canon_name, canon_cat in _CANONICAL_RULES
]


def _classify_unit_hint(unit: str | None, raw_name: str) -> set[str]:
    """Return matching unit hints for a lab measurement."""
    hints: set[str] = set()
    u = (unit or "").strip().lower()
    rn = raw_name.strip().lower()
    if "%" in u or "(%)" in rn:
        hints.add("pct")
    if "mmol/mol" in u or "ifcc" in rn or "(mmol/mol)" in rn:
        hints.add("mmol_mol")
    if not hints and u:
        hints.add("abs")
    if "%" not in u and "(%)" not in rn:
        hints.add("abs")
    return hints


def canonicalize_parameter(parameter: str, unit: str | None = None, category: str | None = None) -> tuple[str, str]:
    """Map raw lab parameter name to a clean canonical display name and category."""
    raw = (parameter or "").strip()
    if not raw:
        return ("Unbekannt", (category or "Sonstige").strip() or "Sonstige")
    hints = _classify_unit_hint(unit, raw)
    for pattern, unit_hint, canon_name, canon_cat in _COMPILED_RULES:
        if pattern.match(raw) and (unit_hint is None or unit_hint in hints):
            return (canon_name, canon_cat or (category or "Sonstige").strip() or "Sonstige")
    return (raw, (category or "Sonstige").strip() or "Sonstige")


def _cell_quality_score(item: dict[str, Any]) -> tuple[int, int, int]:
    """Score a lab entry so deduplication prefers clean numeric measurements with reference ranges."""
    has_numeric = 1 if item.get("numeric_value") is not None else 0
    has_ref = 1 if str(item.get("reference_range") or "").strip() else 0
    has_unit = 1 if str(item.get("unit") or "").strip() else 0
    return (has_numeric, has_ref, has_unit)


def load_lab_values_raw(lab_path: Path) -> list[dict[str, Any]]:
    """Load all rows from data/aerzte/lab_values.jsonl."""
    if not lab_path.is_file():
        return []
    rows: list[dict[str, Any]] = []
    with lab_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            rows.append(json.loads(s))
    return rows


def load_documents_lookup(docs_path: Path) -> dict[str, dict[str, Any]]:
    """Load minimal document metadata indexed by doc_id."""
    if not docs_path.is_file():
        return {}
    out: dict[str, dict[str, Any]] = {}
    with docs_path.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            doc = json.loads(s)
            doc_id = doc.get("doc_id")
            if doc_id:
                out[str(doc_id)] = doc
    return out


def build_lab_matrix(
    lab_path: Path,
    docs_path: Path | None = None,
    *,
    group_synonyms: bool = True,
    q: str | None = None,
    category: str | None = None,
    flag: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    parameters: list[str] | None = None,
) -> dict[str, Any]:
    """Build a pivot matrix: X = date (lab document), Y = lab parameter, Cell = measurement."""
    raw_items = load_lab_values_raw(lab_path)
    docs_lookup = load_documents_lookup(docs_path) if docs_path else {}

    # Track all unique categories & canonical parameters across the unfiltered dataset
    all_categories_set: set[str] = set()
    all_param_meta: dict[str, dict[str, Any]] = {}

    # Group measurements by (canonical_param, date)
    date_docs_map: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    matrix_cells: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    param_units: dict[str, Counter[str]] = defaultdict(Counter)
    param_cats: dict[str, Counter[str]] = defaultdict(Counter)
    param_refs: dict[str, list[tuple[str, str]]] = defaultdict(list)
    param_raw_names: dict[str, set[str]] = defaultdict(set)
    unique_doc_ids: set[str] = set()

    for item in raw_items:
        d = str(item.get("date") or "").strip()
        if not d:
            continue
        if date_from and d < date_from:
            continue
        if date_to and d > date_to:
            continue

        raw_param = str(item.get("parameter") or "").strip()
        if not raw_param:
            continue

        unit = str(item.get("unit") or "").strip() or None
        raw_cat = str(item.get("category") or "").strip() or "Sonstige"
        if group_synonyms:
            param_name, cat_name = canonicalize_parameter(raw_param, unit, raw_cat)
        else:
            param_name, cat_name = raw_param, raw_cat

        all_categories_set.add(cat_name)
        param_cats[param_name][cat_name] += 1
        if unit:
            param_units[param_name][unit] += 1
        ref = str(item.get("reference_range") or "").strip()
        if ref:
            param_refs[param_name].append((d, ref))
        param_raw_names[param_name].add(raw_param)

        doc_id = str(item.get("doc_id") or "")
        doc_meta = docs_lookup.get(doc_id, {})
        doc_filename = str(item.get("doc_filename") or doc_meta.get("filename") or "")
        doc_title = str(item.get("doc_title") or doc_meta.get("title") or doc_filename)
        doc_type = str(doc_meta.get("doc_type") or "")
        if doc_id:
            unique_doc_ids.add(doc_id)
            date_docs_map[d][doc_id] = {
                "doc_id": doc_id,
                "doc_filename": doc_filename,
                "doc_title": doc_title,
                "doc_type": doc_type,
            }

        cell_candidate = {
            "lab_id": item.get("lab_id"),
            "value": str(item.get("value") if item.get("value") is not None else ""),
            "numeric_value": item.get("numeric_value"),
            "unit": unit,
            "reference_range": ref or None,
            "flag": item.get("flag"),
            "doc_id": doc_id,
            "doc_filename": doc_filename,
            "doc_title": doc_title,
            "raw_parameter": raw_param,
        }

        existing = matrix_cells[param_name].get(d)
        if existing is None or _cell_quality_score(cell_candidate) > _cell_quality_score(existing):
            matrix_cells[param_name][d] = cell_candidate

    # Build full parameter catalog (before parameter/query/category/flag filters)
    for param_name, cells_by_date in matrix_cells.items():
        primary_cat = param_cats[param_name].most_common(1)[0][0] if param_cats[param_name] else "Sonstige"
        primary_unit = param_units[param_name].most_common(1)[0][0] if param_units[param_name] else ""
        latest_ref = ""
        if param_refs[param_name]:
            latest_ref = max(param_refs[param_name], key=lambda x: x[0])[1]
        abnormal_cnt = sum(
            1 for c in cells_by_date.values() if str(c.get("flag") or "").lower() in ("high", "low", "abnormal")
        )
        all_param_meta[param_name] = {
            "parameter": param_name,
            "category": primary_cat,
            "unit": primary_unit,
            "reference_range": latest_ref,
            "count": len(cells_by_date),
            "abnormal_count": abnormal_cnt,
            "raw_parameters": sorted(param_raw_names[param_name]),
        }

    # Filter rows
    needle = q.strip().lower() if isinstance(q, str) and q.strip() else None
    cat_filter = category.strip().lower() if isinstance(category, str) and category.strip() else None
    flag_filter = flag.strip().lower() if isinstance(flag, str) and flag.strip() else None
    selected_set = {p.strip() for p in parameters if p.strip()} if parameters else None

    filtered_rows: list[dict[str, Any]] = []
    active_dates: set[str] = set()

    for param_name, meta in all_param_meta.items():
        if selected_set is not None and param_name not in selected_set:
            continue
        if cat_filter and meta["category"].lower() != cat_filter:
            continue
        if needle:
            hay = " ".join([param_name, meta["category"], meta["unit"], *meta["raw_parameters"]]).lower()
            if needle not in hay:
                continue

        cells = matrix_cells[param_name]
        if flag_filter:
            if flag_filter == "abnormal":
                has_match = any(str(c.get("flag") or "").lower() in ("high", "low", "abnormal") for c in cells.values())
            else:
                has_match = any(str(c.get("flag") or "").lower() == flag_filter for c in cells.values())
            if not has_match:
                continue

        active_dates.update(cells.keys())
        filtered_rows.append(
            {
                **meta,
                "cells": cells,
            }
        )

    # Sort rows by category then parameter name
    filtered_rows.sort(key=lambda r: (r["category"].lower(), r["parameter"].lower()))

    # Columns sorted chronologically ascending (frontend can reverse if desired)
    all_dates_sorted = sorted(date_docs_map.keys())
    columns = [
        {
            "date": d,
            "docs": sorted(date_docs_map[d].values(), key=lambda x: x["doc_filename"].lower()),
        }
        for d in all_dates_sorted
        if (not filtered_rows or d in active_dates)
    ]

    all_parameters_list = sorted(
        all_param_meta.values(),
        key=lambda m: (m["category"].lower(), m["parameter"].lower()),
    )

    total_cells = sum(len(r["cells"]) for r in filtered_rows)
    total_abnormal = sum(r["abnormal_count"] for r in filtered_rows)

    return {
        "group_synonyms": group_synonyms,
        "columns": columns,
        "rows": filtered_rows,
        "all_parameters": all_parameters_list,
        "categories": sorted(all_categories_set, key=lambda s: s.lower()),
        "summary": {
            "total_measurements": total_cells,
            "unique_parameters": len(filtered_rows),
            "all_unique_parameters": len(all_param_meta),
            "unique_dates": len(columns),
            "unique_documents": len(unique_doc_ids),
            "abnormal_count": total_abnormal,
        },
    }
