"""Medication / prescription aggregation and pivot-matrix builder for Aerzte documents.

Builds a pivot matrix with:
  - Y axis (rows): Medications (optionally normalized for minor casing/spacing variants)
  - X axis (columns): Prescriptions (Rezepte) ordered by date (stützpunkte = Rezepte)
  - Cells: quantity/pack_size (Menge) and price (Preis) + full item details for drill-down
"""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any


def normalize_medication_key(name: str) -> str:
    """Normalize a medication name for grouping minor casing and unit-spacing variants.

    Examples:
        "Candesartan Abz 16mg Tabletten" -> "candesartan abz 16 mg tabletten"
        "Candesartan AbZ 16 mg Tabletten" -> "candesartan abz 16 mg tabletten"
    """
    s = " ".join((name or "").strip().lower().split())
    # Normalize space between number and common dosage units (e.g. "16mg" -> "16 mg")
    s = re.sub(r"(\d)\s*(mg|µg|ug|mcg|g|ml|l|i\.e\.|ie)\b", r"\1 \2", s)
    return s


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    if not path.is_file():
        return []
    items: list[dict[str, Any]] = []
    with path.open("r", encoding="utf-8") as fh:
        for line in fh:
            s = line.strip()
            if not s:
                continue
            items.append(json.loads(s))
    return items


def _format_quantity_label(quantity: int | None, pack_size: str | None) -> str:
    """Build a concise Menge label for a matrix cell, e.g. '1× N2' or '2× 50 St.' or '1×'."""
    qty = quantity if (quantity is not None and quantity > 0) else 1
    pack = " ".join((pack_size or "").split()).strip() if pack_size else ""
    if pack:
        if qty > 1:
            return f"{qty}× {pack}"
        return f"1× {pack}"
    return f"{qty}×"


def build_medication_matrix(
    prescriptions_path: Path,
    documents_path: Path | None = None,
    *,
    group_variants: bool = True,
    q: str | None = None,
    category: str | None = None,
    date_from: str | None = None,
    date_to: str | None = None,
    medications: list[str] | None = None,
) -> dict[str, Any]:
    """Build a pivot matrix of medications (Y) x prescriptions/dates (X).

    Each X column represents one prescription document (Stützpunkt = Rezept),
    keyed by `doc_id` (or fallback `date` if missing).
    """
    raw_items = _load_jsonl(prescriptions_path)

    docs_by_id: dict[str, dict[str, Any]] = {}
    if documents_path and documents_path.is_file():
        for doc in _load_jsonl(documents_path):
            did = str(doc.get("doc_id") or "")
            if did:
                docs_by_id[did] = doc

    # Determine canonical display name per normalized key (most frequent spelling wins)
    key_to_names: dict[str, Counter[str]] = defaultdict(Counter)
    for item in raw_items:
        raw_med = " ".join(str(item.get("medication") or "").split()).strip()
        if not raw_med:
            continue
        key = normalize_medication_key(raw_med) if group_variants else raw_med
        key_to_names[key][raw_med] += 1

    canonical_name_for_key: dict[str, str] = {
        key: counter.most_common(1)[0][0] for key, counter in key_to_names.items()
    }

    needle = q.strip().lower() if isinstance(q, str) and q.strip() else None
    cat_filter = category.strip().lower() if isinstance(category, str) and category.strip() else None
    med_filter = {m.strip().lower() for m in medications if m.strip()} if medications else None

    all_categories: set[str] = set()
    all_med_keys: set[str] = set()

    # Filtered records
    filtered: list[dict[str, Any]] = []
    for item in raw_items:
        raw_med = " ".join(str(item.get("medication") or "").split()).strip()
        if not raw_med:
            continue
        cat = str(item.get("category") or "Medikament").strip() or "Medikament"
        all_categories.add(cat)

        key = normalize_medication_key(raw_med) if group_variants else raw_med
        canon_med = canonical_name_for_key[key]
        all_med_keys.add(canon_med)

        d = str(item.get("date") or "").strip()
        if date_from and (not d or d < date_from):
            continue
        if date_to and (not d or d > date_to):
            continue
        if cat_filter and cat.lower() != cat_filter:
            continue
        if med_filter and canon_med.lower() not in med_filter and raw_med.lower() not in med_filter:
            continue
        if needle:
            hay = " ".join(
                str(x or "")
                for x in (
                    canon_med,
                    raw_med,
                    cat,
                    item.get("pack_size"),
                    item.get("pzn"),
                    item.get("issuer"),
                    item.get("doc_filename"),
                )
            ).lower()
            if needle not in hay:
                continue

        filtered.append({**item, "_canon_med": canon_med, "_cat": cat})

    # Build X columns (Stützpunkte = Rezepte, keyed by doc_id)
    col_map: dict[str, dict[str, Any]] = {}
    for item in filtered:
        doc_id = str(item.get("doc_id") or "")
        date_str = str(item.get("date") or "")
        col_id = doc_id or f"date:{date_str}"
        if col_id not in col_map:
            doc_meta = docs_by_id.get(doc_id, {})
            issuer_raw = item.get("issuer")
            if not issuer_raw and isinstance(doc_meta.get("issuer"), dict):
                issuer_raw = doc_meta["issuer"].get("name")
            elif not issuer_raw and isinstance(doc_meta.get("issuer"), str):
                issuer_raw = doc_meta["issuer"]
            col_map[col_id] = {
                "col_id": col_id,
                "doc_id": doc_id,
                "date": date_str,
                "doc_filename": str(item.get("doc_filename") or doc_meta.get("filename") or ""),
                "doc_title": str(item.get("doc_title") or doc_meta.get("title") or ""),
                "issuer": str(issuer_raw or ""),
                "item_count": 0,
                "total_price": 0.0,
                "has_price": False,
            }
        col_map[col_id]["item_count"] += 1
        price_val = item.get("price")
        if isinstance(price_val, (int, float)):
            col_map[col_id]["total_price"] = round(col_map[col_id]["total_price"] + float(price_val), 2)
            col_map[col_id]["has_price"] = True

    columns = sorted(
        col_map.values(),
        key=lambda c: (c["date"] or "0000-00-00", c["col_id"]),
    )

    # Build Y rows (Medikamente)
    rows_by_med: dict[str, dict[str, Any]] = {}
    for item in filtered:
        canon_med = item["_canon_med"]
        cat = item["_cat"]
        doc_id = str(item.get("doc_id") or "")
        date_str = str(item.get("date") or "")
        col_id = doc_id or f"date:{date_str}"

        if canon_med not in rows_by_med:
            rows_by_med[canon_med] = {
                "medication": canon_med,
                "category": cat,
                "raw_names": set(),
                "pzn_list": set(),
                "count": 0,
                "total_quantity": 0,
                "total_price": 0.0,
                "price_count": 0,
                "first_date": None,
                "last_date": None,
                "cells": {},  # col_id -> cell dict
            }

        row = rows_by_med[canon_med]
        row["raw_names"].add(str(item.get("medication") or canon_med))
        if item.get("pzn"):
            row["pzn_list"].add(str(item["pzn"]))
        row["count"] += 1

        qty = item.get("quantity")
        qty_int = int(qty) if isinstance(qty, (int, float)) and qty > 0 else 1
        row["total_quantity"] += qty_int

        price_val = item.get("price")
        price_float = float(price_val) if isinstance(price_val, (int, float)) else None
        if price_float is not None:
            row["total_price"] = round(row["total_price"] + price_float, 2)
            row["price_count"] += 1

        if date_str:
            if row["first_date"] is None or date_str < row["first_date"]:
                row["first_date"] = date_str
            if row["last_date"] is None or date_str > row["last_date"]:
                row["last_date"] = date_str

        entry = {
            "prescription_id": item.get("prescription_id"),
            "doc_id": doc_id,
            "date": date_str,
            "medication": item.get("medication"),
            "pack_size": item.get("pack_size"),
            "quantity": qty_int,
            "quantity_label": _format_quantity_label(qty_int, item.get("pack_size")),
            "price": price_float,
            "pzn": item.get("pzn"),
            "dosage": item.get("dosage"),
            "issuer": item.get("issuer"),
            "doc_filename": item.get("doc_filename"),
            "doc_title": item.get("doc_title"),
        }

        if col_id not in row["cells"]:
            row["cells"][col_id] = {
                "col_id": col_id,
                "doc_id": doc_id,
                "date": date_str,
                "quantity": qty_int,
                "pack_size": item.get("pack_size"),
                "quantity_label": entry["quantity_label"],
                "price": price_float,
                "items": [entry],
            }
        else:
            cell = row["cells"][col_id]
            cell["items"].append(entry)
            cell["quantity"] += qty_int
            if price_float is not None:
                cell["price"] = round((cell["price"] or 0.0) + price_float, 2)
            # Rebuild combined quantity_label
            packs = [it["pack_size"] for it in cell["items"] if it.get("pack_size")]
            pack_str = packs[0] if len(set(packs)) == 1 else (packs[0] if packs else None)
            cell["quantity_label"] = _format_quantity_label(cell["quantity"], pack_str)

    # Finalize rows
    cat_order = {"Medikament": 0, "Heilmittel": 1, "Hilfsmittel": 2, "Sonstiges": 3}
    rows: list[dict[str, Any]] = []
    total_spend = 0.0
    for row in rows_by_med.values():
        total_spend = round(total_spend + row["total_price"], 2)
        rows.append(
            {
                "medication": row["medication"],
                "category": row["category"],
                "raw_names": sorted(row["raw_names"]),
                "pzn_list": sorted(row["pzn_list"]),
                "count": row["count"],
                "prescription_count": len(row["cells"]),
                "total_quantity": row["total_quantity"],
                "total_price": row["total_price"] if row["price_count"] > 0 else None,
                "price_count": row["price_count"],
                "first_date": row["first_date"],
                "last_date": row["last_date"],
                "cells": row["cells"],
            }
        )

    rows.sort(key=lambda r: (cat_order.get(r["category"], 99), -r["count"], r["medication"].lower()))

    sorted_categories = sorted(all_categories, key=lambda c: (cat_order.get(c, 99), c.lower()))

    return {
        "columns": columns,
        "rows": rows,
        "categories": sorted_categories,
        "summary": {
            "total_items": len(filtered),
            "unique_medications": len(rows),
            "all_unique_medications": len(all_med_keys),
            "unique_prescriptions": len(columns),
            "total_price": total_spend,
            "date_min": columns[0]["date"] if columns else None,
            "date_max": columns[-1]["date"] if columns else None,
        },
    }
