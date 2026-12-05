"""Text, umlaut, and medical issuer normalization helpers."""

import re

from core.spec.models import Issuer

_UMLAUT_MAP = str.maketrans(
    {
        "ä": "ae",
        "ö": "oe",
        "ü": "ue",
        "Ä": "Ae",
        "Ö": "Oe",
        "Ü": "Ue",
        "ß": "ss",
    }
)

# Canonical issuer lookup: lowercase alias -> (Display Name, Filename Slug, Specialty)
ISSUER_ALIASES: dict[str, tuple[str, str, str | None]] = {
    "bernas": ("Dr. Bernas", "Dr-Bernas", None),
    "dr bernas": ("Dr. Bernas", "Dr-Bernas", None),
    "drbernas": ("Dr. Bernas", "Dr-Bernas", None),
    "dr.bernas": ("Dr. Bernas", "Dr-Bernas", None),
    "dr bermas": ("Dr. Bernas", "Dr-Bernas", None),
    "hundegger": ("Dr. Hundegger", "Dr-Hundegger", "Gastroenterologie"),
    "dr hundegger": ("Dr. Hundegger", "Dr-Hundegger", "Gastroenterologie"),
    "drhundegger": ("Dr. Hundegger", "Dr-Hundegger", "Gastroenterologie"),
    "eckstein": ("Dr. Eckstein", "Dr-Eckstein", None),
    "dr eckstein": ("Dr. Eckstein", "Dr-Eckstein", None),
    "dr echstein": ("Dr. Eckstein", "Dr-Eckstein", None),
    "zenta": ("Dr. Zenta", "Dr-Zenta", "Orthopaedie"),
    "dr zenta": ("Dr. Zenta", "Dr-Zenta", "Orthopaedie"),
    "dr.zenta": ("Dr. Zenta", "Dr-Zenta", "Orthopaedie"),
    "zenta mvz": ("Dr. Zenta MVZ", "Dr-Zenta", "Orthopaedie"),
    "bioscientia": ("Bioscientia", "Bioscientia", "Labor"),
    "mvz labor ludwigsburg": ("MVZ Labor Ludwigsburg", "MVZ-Labor-Ludwigsburg", "Labor"),
    "mvz radiologie": ("MVZ Radiologie", "MVZ-Radiologie", "Radiologie"),
    "radiologie nuklearmedizin cityplaza": ("Radiologie CityPlaza", "Radiologie-CityPlaza", "Radiologie"),
    "helios": ("Helios Klinikum", "Helios", "Klinik"),
    "lmu": ("LMU Klinikum", "LMU", "Klinik"),
    "barmherzige brueder": ("Barmherzige Brueder", "Barmherzige-Brueder", "Klinik"),
    "bauer": ("Dr. Bauer", "Dr-Bauer", None),
    "salomon": ("Dr. Salomon", "Dr-Salomon", None),
    "pruefer": ("Dr. Pruefer", "Dr-Pruefer", None),
    "prüfer": ("Dr. Pruefer", "Dr-Pruefer", None),
    "kjeldsen": ("Dr. Kjeldsen", "Dr-Kjeldsen", None),
    "kjeidsen": ("Dr. Kjeldsen", "Dr-Kjeldsen", None),
    "schlitz": ("Dr. Schlitz", "Dr-Schlitz", None),
    "kahoun": ("Dr. Kahoun", "Dr-Kahoun", None),
    "forster": ("Forster Medical", "Forster-Medical", None),
    "foster": ("Forster Medical", "Forster-Medical", None),
    "forster-medical": ("Forster Medical", "Forster-Medical", None),
    "erger": ("Dr. Erger", "Dr-Erger", "Zahnarzt"),
    "dr erger": ("Dr. Erger", "Dr-Erger", "Zahnarzt"),
    "uez": ("Dr. Uez", "Dr-Uez", None),
    "dr uez": ("Dr. Uez", "Dr-Uez", None),
    "seis": ("Dr. Seis", "Dr-Seis", None),
    "dr seis": ("Dr. Seis", "Dr-Seis", None),
    "glatzmeier": ("Dr. Glatzmeier", "Dr-Glatzmeier", None),
    "ettinger": ("Dr. Ettinger", "Dr-Ettinger", None),
    "kind": ("KIND Hoergeraete", "KIND", "Akustik"),
    "fielmann": ("Fielmann", "Fielmann", "Optik"),
    "amplifon": ("Amplifon", "Amplifon", "Akustik"),
    "amplion": ("Amplifon", "Amplifon", "Akustik"),
    "weissenburger": ("Sanitaetshaus Weissenburger", "Weissenburger", "Orthopaedie"),
    "stiftung warentest": ("Stiftung Warentest", "Stiftung-Warentest", None),
}


def replace_umlauts(text: str) -> str:
    """Transliterate German umlauts and sharp s to ASCII equivalents."""
    return text.translate(_UMLAUT_MAP)


def slugify(text: str, preserve_case: bool = True) -> str:
    """Convert arbitrary text into a clean ASCII-safe hyphenated slug."""
    cleaned = replace_umlauts(text).strip()
    cleaned = re.sub(r"[^A-Za-z0-9]+", "-", cleaned)
    cleaned = re.sub(r"-{2,}", "-", cleaned).strip("-")
    return cleaned if preserve_case else cleaned.lower()


def normalize_issuer(raw_text: str) -> Issuer | None:
    """Match a known doctor/institution from text or filename fragments."""
    lowered = replace_umlauts(raw_text).lower()
    # Sort by alias length descending so specific aliases match before short ones
    for alias in sorted(ISSUER_ALIASES, key=len, reverse=True):
        alias_norm = replace_umlauts(alias).lower()
        if re.search(rf"(?<![a-z0-9]){re.escape(alias_norm)}(?![a-z0-9])", lowered):
            name, slug, specialty = ISSUER_ALIASES[alias]
            return Issuer(name=name, slug=slug, specialty=specialty)
    return None
