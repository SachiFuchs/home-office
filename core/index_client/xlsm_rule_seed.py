"""Migrated XLSM rules and extended multi-level seed rules for the Index Client."""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Any

logger = logging.getLogger(__name__)

_MONTHS_RX = (
    r"(Januar|Februar|März|April|Mai|Juni|Juli|August|September|Oktober|November|Dezember)"
)

# Compact seed specs: (id, name, origin, priority, stop_rules, patterns, target_relpath, doc_name, doc_sub_name, tags)
_RULE_SPECS: tuple[tuple[Any, ...], ...] = (
    # --- Aerzte (XLSM + extended) ---
    ("xlsm_aerzte_honorar_named", "Arztrechnung (Salomon/Erger)", "xlsm", 120, False,
     [r"(arzt|Ärzte)", r"rechnung", r"(Salomon|Erger)"], "Aerzte", "Honorar", "{cond3:1}", ["arzt", "honorar"]),
    ("xlsm_aerzte_honorar_gen", "Arztrechnung (allgemein)", "xlsm", 90, False,
     [r"(arzt|Ärzte|Privatliquidation|Pathologisches Institut)", r"rechnung"], "Aerzte", "Honorar", "", ["arzt", "honorar"]),
    ("xlsm_aerzte_rezept", "Rezept", "xlsm", 100, False,
     [r"Rezept"], "Aerzte/Rezepte", "Rezept", "", ["arzt", "rezept"]),
    # --- Arbeit / BMW (XLSM extended to 3rd level) ---
    ("xlsm_bmw_verdienst", "BMW Verdienstnachweis", "xlsm_extended", 130, False,
     [r"BMW", r"Verdienstnachweis", _MONTHS_RX], "Arbeit/14 - BMW/Personal", "Verdienstnachweis", "{cond3:1}", ["bmw", "gehalt"]),
    ("xlsm_bmw_reisekosten", "BMW Reisekosten", "xlsm_extended", 110, False,
     [r"BMW", r"Reisekosten"], "Arbeit/14 - BMW/Dienstreisen", "Reisekosten", "", ["bmw", "reisekosten"]),
    ("xlsm_bmw_vorerkrankungen", "Anrechenbare Vorerkrankungen", "xlsm_extended", 105, False,
     [r"Vorerkrankungen"], "Arbeit/14 - BMW/Personal", "Anrechenbare Vorerkrankungen", "", ["bmw", "personal"]),
    ("xlsm_bmw_generic", "BMW Dokument", "xlsm", 70, False,
     [r"BMW"], "Arbeit/14 - BMW", "", "", ["bmw"]),
    # --- Banken (XLSM) ---
    ("xlsm_bank_sskm", "Stadtsparkasse München", "xlsm", 95, False,
     [r"sparkasse"], "Banken/SSKM", "SSKM", "", ["bank", "sskm"]),
    ("xlsm_bank_dkb", "DKB Bank", "xlsm", 95, False,
     [r"\bdkb\b|Deutsche Kreditbank"], "Banken/DKB", "DKB", "", ["bank", "dkb"]),
    ("xlsm_bank_scotland", "Bank of Scotland", "xlsm", 95, False,
     [r"Bank\s+of\s+Scotland"], "Banken/citibank/Bank of Scotland", "Bank of Scotland", "", ["bank"]),
    ("xlsm_bank_breuninger", "Breuninger", "xlsm", 90, False,
     [r"breuninger"], "Banken/Breuninger", "Breuninger", "", ["bank"]),
    ("xlsm_bank_citibank", "Citibank", "xlsm", 90, False,
     [r"citibank"], "Banken/citibank", "Citibank", "", ["bank"]),
    ("xlsm_bank_consors", "CortalConsors", "xlsm", 90, False,
     [r"co[rn]talconsors"], "Banken/ContalConsors", "Consors", "", ["bank"]),
    ("xlsm_bank_commerzbank", "Commerzbank", "xlsm", 90, False,
     [r"commerzbank"], "Banken/Commerzbank (Dresdner)", "Commerzbank", "", ["bank"]),
    ("xlsm_bank_epost", "ePost", "xlsm", 85, False,
     [r"epost"], "Banken/ePost", "ePost", "", ["bank"]),
    ("xlsm_bank_fsb", "Fonds Service Bank", "xlsm", 90, False,
     [r"fonds\s+service\s+bank"], "Banken/Fonds Service Bank", "FSB", "", ["bank"]),
    ("xlsm_bank_ft", "Frankfurt Trust", "xlsm", 90, False,
     [r"frankfurt\s+trust"], "Banken/Frankfurt Trust", "Frankfurt Trust", "", ["bank"]),
    ("xlsm_bank_hvb", "HypoVereinsbank", "xlsm", 90, False,
     [r"hypovereinsbank"], "Banken/HypoVereinsbank", "HVB", "", ["bank"]),
    ("xlsm_bank_lbb", "LBB (ADAC)", "xlsm", 95, False,
     [r"lbb.*adac|adac.*kreditkarte"], "Banken/LBB (ADAC)", "ADAC-LBB", "", ["bank", "kreditkarte"]),
    ("xlsm_bank_mlp", "MLP Bank", "xlsm", 90, False,
     [r"mlp\s+bank"], "Banken/MLP Bank", "MLP", "", ["bank"]),
    ("xlsm_bank_noris", "Norisbank", "xlsm", 90, False,
     [r"norisbank"], "Banken/norisbank", "Norisbank", "", ["bank"]),
    # --- Garantiescheine / Belege (XLSM) ---
    ("xlsm_beleg_expert", "Beleg ExpertMarkt", "xlsm", 85, False,
     [r"ExpertMarkt|expert\s+TechnoMarkt"], "Garantiescheine-Belege", "ExpertMarkt", "", ["beleg"]),
    ("xlsm_beleg_conrad", "Beleg Conrad", "xlsm", 85, False,
     [r"Conrad\s+Electronic|\bConrad\b"], "Garantiescheine-Belege", "Conrad", "", ["beleg"]),
    ("xlsm_beleg_saturn", "Beleg Saturn", "xlsm", 85, False,
     [r"\bSaturn\b"], "Garantiescheine-Belege", "Saturn", "", ["beleg"]),
    # --- Personen (XLSM, Heidi mit StopRules) ---
    ("xlsm_heidi_stop", "Heidi Suri (Stop-Regel)", "xlsm", 200, True,
     [r"Heidi\s+Suri"], "Heidi", "", "", ["heidi"]),
    ("xlsm_nadja_sh", "Nadja Schwäbisch-Hall", "xlsm", 130, False,
     [r"Nadja\s+Suri", r"Schwäbisch.?Hall"], "Nadja", "Schwäbisch-Hall", "", ["nadja"]),
    ("xlsm_nadja_helios", "Nadja Helios", "xlsm", 130, False,
     [r"Nadja\s+Suri", r"Helios"], "Nadja", "Helios", "", ["nadja"]),
    ("xlsm_nadja_kri", "Nadja Klinikum rechts der Isar", "xlsm", 120, False,
     [r"Klinikum\s+rechts\s+der\s+Isar"], "Nadja", "Klinikum rechts der Isar", "", ["nadja"]),
    ("xlsm_nadja_gen", "Nadja Suri", "xlsm", 110, False,
     [r"Nadja\s+Suri"], "Nadja", "", "", ["nadja"]),
    # --- KFZ (XLSM + extended) ---
    ("xlsm_kfz_bmw_nl", "KFZ BMW Niederlassung Rechnung", "xlsm", 120, False,
     [r"BMW\s+Niederlassung", r"Rechnung"], "Kfz", "Rechnung", "BMW", ["kfz", "rechnung"]),
    ("xlsm_kfz_plate", "KFZ Kennzeichen M-DC8303", "xlsm", 100, False,
     [r"M-?DC\s?8303"], "Kfz", "KFZ", "", ["kfz"]),
    ("ext_kfz_atu", "KFZ A.T.U Werkstatt/Rechnung", "extended", 110, False,
     [r"Auto-Teile-Unger|\bA\.?T\.?U\.?\b"], "Kfz", "ATU", "Rechnung", ["kfz", "werkstatt"]),
    # --- Versicherungen (XLSM) ---
    ("xlsm_vers_allianz_ji", "Allianz Jahresinformation", "xlsm", 120, False,
     [r"Allianz", r"jährliche\s+information\s+zur\s+überschussbeteiligung"], "Versicherungen/Allianz", "Allianz", "Jahresinformation", ["versicherung", "allianz"]),
    ("xlsm_vers_allianz", "Allianz", "xlsm", 90, False,
     [r"Allianz"], "Versicherungen/Allianz", "Allianz", "", ["versicherung", "allianz"]),
    ("xlsm_vers_gothaer", "Gothaer", "xlsm", 95, False,
     [r"Gothaer"], "Versicherungen/Gothaer", "Gothaer", "", ["versicherung"]),
    ("xlsm_vers_huk", "HUK Coburg", "xlsm", 105, False,
     [r"huk", r"coburg"], "Versicherungen/HUK Coburg", "HUK", "Rechnung", ["versicherung", "huk"]),
    ("xlsm_vers_bfa_ri", "Deutsche Rentenversicherung (Renteninfo)", "xlsm", 120, False,
     [r"(Bundesversicherungsanstalt für Angestellte|Deutsche\s+Rentenversicherung)", r"Renteninformation"], "Versicherungen/Rentenversicherung (BfA)", "BFA", "Renteninformation", ["versicherung", "rente"]),
    ("xlsm_vers_bfa", "Deutsche Rentenversicherung (BfA)", "xlsm", 95, False,
     [r"(Bundesversicherungsanstalt für Angestellte|Deutsche\s+Rentenversicherung)"], "Versicherungen/Rentenversicherung (BfA)", "BFA", "", ["versicherung", "rente"]),
    ("xlsm_vers_sl_dyn", "Standard Life Dynamik", "xlsm", 120, False,
     [r"Standard\s+Life", r"dynamik"], "Versicherungen/Standard Life", "Standard Life", "Dynamik", ["versicherung", "standard-life"]),
    ("xlsm_vers_sl_ji", "Standard Life Jahresinformation", "xlsm", 120, False,
     [r"Standard\s+Life", r"jahresinformation"], "Versicherungen/Standard Life", "Standard Life", "Jahresinformation", ["versicherung", "standard-life"]),
    ("xlsm_vers_sl_nach", "Standard Life Nachtrag", "xlsm", 120, False,
     [r"Standard\s+Life", r"Nachtrag\s+zum\s+Versicherungsschein"], "Versicherungen/Standard Life", "Standard Life", "Nachtrag", ["versicherung", "standard-life"]),
    ("xlsm_vers_sl", "Standard Life", "xlsm", 95, False,
     [r"Standard\s+Life"], "Versicherungen/Standard Life", "Standard Life", "", ["versicherung", "standard-life"]),
    ("xlsm_vers_universa_abr", "uniVersa Leistungsabrechnung", "xlsm", 125, False,
     [r"universa", r"(Versicherungsleistungen|Leistungsabrechnung)"], "Versicherungen/uniVersa", "Universa", "Abrechnung", ["versicherung", "universa"]),
    ("xlsm_vers_universa", "uniVersa", "xlsm", 95, False,
     [r"universa"], "Versicherungen/uniVersa", "Universa", "", ["versicherung", "universa"]),
    # --- Erweiterte mehrstufige Regeln (3. Ebene + {year}) ---
    ("ext_wohnen_rh_sw", "Stadtwerke Bad Reichenhall", "extended", 115, False,
     [r"stadtwerke", r"Bad\s+Reichenhall"], "Wohnung/Reichenhall", "Stadtwerke", "Abrechnung", ["wohnung", "reichenhall"]),
    ("ext_wohnen_wg_wasser", "Weingärten Wasser/Abwasser", "extended", 115, False,
     [r"(Weingärten|Göppingen)", r"(Wasser|Abwasser|EVF)"], "Wohnung/Goeppingen Weingaerten/Wasser, Abwasser", "Wasser", "", ["wohnung", "weingaerten"]),
    ("ext_wohnen_wg_strom", "Weingärten Strom/Elektrik", "extended", 115, False,
     [r"(Weingärten|Göppingen)", r"(Strom|Elektrik|Netze\s+BW|EnBW)"], "Wohnung/Goeppingen Weingaerten/Anschluss Elektrik Strom", "Strom", "", ["wohnung", "weingaerten"]),
    ("ext_wohnen_wg_steuer", "Weingärten Steuer/Finanzamt/Stadt", "extended", 115, False,
     [r"(Weingärten|Göppingen)", r"(Grundsteuer|Finanzamt|Stadt\s+Göppingen|Grundbesitzabgaben)"], "Wohnung/Goeppingen Weingaerten/Steuer, Finanzamt, Stadt", "Bescheid", "", ["wohnung", "weingaerten"]),
    ("ext_komm_telekom", "Telekom Rechnung", "extended", 105, False,
     [r"Telekom\s+Deutschland", r"Rechnung"], "Kommunikation/Telekom", "Telekom", "Rechnung", ["kommunikation", "telekom"]),
    ("ext_komm_1und1", "1&1 Kommunikation", "extended", 105, False,
     [r"1&1\s+(Telecom|Mail|IONOS|DSL)"], "Kommunikation/1&1", "1und1", "", ["kommunikation"]),
    ("ext_steuer_spende", "Spendenbescheinigung (dynamisches Jahr)", "extended", 115, False,
     [r"Zuwendungsbestätigung|Spendenbescheinigung"], "Steuer/{year}/Spende", "Spendenbescheinigung", "", ["steuer", "spende"]),
)


class XlsmRuleSeed:
    """Provides the initial migrated XLSM rules and extended multi-level rules."""

    @staticmethod
    def build_rules() -> list[dict[str, Any]]:
        """Build the default list of rule dicts ready for rules.json."""
        now = datetime.now(UTC).isoformat()
        rules: list[dict[str, Any]] = []
        for spec in _RULE_SPECS:
            rid, name, origin, prio, stop, patterns, target, doc_name, sub_name, tags = spec
            rules.append({
                "id": rid,
                "name": name,
                "origin": origin,
                "enabled": True,
                "priority": prio,
                "stop_rules": stop,
                "conditions": [{"pattern": p, "is_regex": True} for p in patterns],
                "exclude_patterns": [],
                "target_relpath": target,
                "doc_name": doc_name,
                "doc_sub_name": sub_name,
                "tags": list(tags),
                "hit_count": 0,
                "created_at": now,
                "updated_at": now,
            })
        return rules

    @staticmethod
    def build_catalog() -> dict[str, dict[str, list[str]]]:
        """Build initial folder -> {doc_names, doc_sub_names} dropdown suggestions."""
        catalog: dict[str, dict[str, list[str]]] = {
            "Aerzte": {"doc_names": ["Honorar", "Befund", "Arztbrief"], "doc_sub_names": ["Salomon", "Erger"]},
            "Aerzte/Rezepte": {"doc_names": ["Rezept"], "doc_sub_names": ["Hundegger", "DrBernas"]},
            "Arbeit/14 - BMW/Personal": {"doc_names": ["Verdienstnachweis", "Anrechenbare Vorerkrankungen"], "doc_sub_names": []},
            "Arbeit/14 - BMW/Dienstreisen": {"doc_names": ["Reisekosten"], "doc_sub_names": []},
            "Versicherungen/uniVersa": {"doc_names": ["Universa"], "doc_sub_names": ["Abrechnung", "Beitragsanpassung"]},
            "Versicherungen/Standard Life": {
                "doc_names": ["Standard Life"],
                "doc_sub_names": ["Dynamik", "Jahresinformation", "Nachtrag", "Bestaetigung Widerspruch Dynamik"],
            },
            "Nadja": {
                "doc_names": ["Schwäbisch-Hall", "VoBa-Göppingen", "Klinikum rechts der Isar", "Helios"],
                "doc_sub_names": ["Jahresinformation"],
            },
        }
        return catalog
