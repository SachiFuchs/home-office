"""Canonical document types and keyword classification rules."""

from enum import StrEnum


class DocType(StrEnum):
    """Canonical top-level health document categories."""

    RECHNUNG = "rechnung"
    BEFUND = "befund"
    REZEPT = "rezept"
    KOSTENVORANSCHLAG = "kostenvoranschlag"
    BESCHEINIGUNG = "bescheinigung"
    AUFKLAERUNG = "aufklaerung"
    KORRESPONDENZ = "korrespondenz"
    SONSTIGES = "sonstiges"
    ABRECHNUNG = "abrechnung"  # Phase 2: Insurance statements (uniVersa)


DOC_TYPE_LABELS: dict[DocType, str] = {
    DocType.RECHNUNG: "Rechnung",
    DocType.BEFUND: "Befund",
    DocType.REZEPT: "Rezept",
    DocType.KOSTENVORANSCHLAG: "KVA",
    DocType.BESCHEINIGUNG: "Bescheinigung",
    DocType.AUFKLAERUNG: "Aufklaerung",
    DocType.KORRESPONDENZ: "Brief",
    DocType.SONSTIGES: "Sonstiges",
    DocType.ABRECHNUNG: "Abrechnung",
}

# Ordered by specificity so e.g. "Mahnung" or "Rezept" matches before generic terms.
FILENAME_TYPE_KEYWORDS: list[tuple[DocType, str | None, tuple[str, ...]]] = [
    (
        DocType.RECHNUNG,
        "mahnung",
        ("mahnung", "zahlungserinnerung"),
    ),
    (
        DocType.RECHNUNG,
        "honorar",
        ("arzt-rechnung", "arztrechnung", "rechnung", "rechung", "honorar", "honorare"),
    ),
    (
        DocType.REZEPT,
        None,
        ("rezept", "verordnung"),
    ),
    (
        DocType.KOSTENVORANSCHLAG,
        None,
        ("kostenvoranschlag", "kostenplan", "angebot", "leistungsvereinbarung", "privatabrechnung vertrag"),
    ),
    (
        DocType.BESCHEINIGUNG,
        "au",
        ("au ", "au-", "bescheinigung", "bescheining", "attest", "impfzertifikat", "zertifikat", "impfausweis", "implausweis", "grippeimpung", "empfangsbestaetigung"),
    ),
    (
        DocType.BEFUND,
        None,
        (
            "laborbefund",
            "befund",
            "blutwerte",
            "op bericht",
            "op bereicht",
            "arztbrief",
            "notaufnahmebericht",
            "untersuchungsergebnis",
            "untersuchungsergebniss",
            "untersuchungsbericht",
            "begutachtung",
            "langzeitblutdruck",
            "hoerprotokoll",
            "brillenpass",
            "augenglasbestimmung",
            "brillenglasbestimmung",
            "fussabdruck",
            "mrt",
            "ct ",
            "dermatopathologie",
        ),
    ),
    (
        DocType.AUFKLAERUNG,
        None,
        ("fragebogen", "aufklaerung", "aufklärung", "ausklaerung", "anleitung", "hinweis", "hinweise", "merkblatt", "packungsbeilage"),
    ),
    (
        DocType.KORRESPONDENZ,
        None,
        ("brief ", "brief-", "kostenuebernahme", "praxisaufgabe"),
    ),
]
