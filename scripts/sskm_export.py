"""Pre-Test: SSKM Online-Banking Umsätze als CSV (CAMT V8) exportieren.

Ablauf:
1. Öffnet Chromium mit persistentem Profil (`scripts/.browser-profile`).
2. Bestätigt ggf. das Cookie-Banner und öffnet das Anmelde-Formular.
3. Du loggst dich manuell ein und drückst im Terminal [Enter].
4. Das Skript erstellt einen Screenshot der Finanzübersicht, öffnet das Konto,
   setzt den Filter auf "6 Monate" und klickt "Filter anwenden".
5. Falls pushTAN/Mobile-Freigabe nötig ist, bestätigst du sie und drückst [Enter].
6. Das Skript exportiert "Excel (CSV-CAMT V8)" nach `data/sskm_umsaetze_YYYY-MM-DD.csv`
   und meldet sich optional wieder ab.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

ROOT_DIR = Path(__file__).resolve().parent.parent
PROFILE_DIR = Path(__file__).resolve().parent / ".browser-profile"
DATA_DIR = ROOT_DIR / "data"
START_URL = "https://www.sskm.de/de/home.html"


def save_screenshot(page: Page, label: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = DATA_DIR / f"sskm_{label}_{timestamp}.png"
    page.screenshot(path=str(path), full_page=True)
    print(f"[Screenshot] Gespeichert: {path}")
    return path


def click_if_visible(locator, timeout_ms: int = 3000) -> bool:
    try:
        locator.wait_for(state="visible", timeout=timeout_ms)
        locator.click()
        return True
    except PlaywrightTimeoutError:
        return False


def run_export() -> None:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    PROFILE_DIR.mkdir(parents=True, exist_ok=True)

    with sync_playwright() as p:
        context = p.chromium.launch_persistent_context(
            user_data_dir=str(PROFILE_DIR),
            headless=False,
            accept_downloads=True,
            viewport={"width": 1440, "height": 900},
        )
        page = context.pages[0] if context.pages else context.new_page()

        print(f"[1/6] Öffne {START_URL} ...")
        page.goto(START_URL, wait_until="domcontentloaded")

        # Cookie-Banner nur klicken, wenn es angezeigt wird
        if click_if_visible(page.get_by_role("link", name="Zustimmen")):
            print("      Cookie-Banner bestätigt.")

        # Anmelde-Dialog direkt öffnen, falls sichtbar
        click_if_visible(
            page.get_by_role("button", name="Anmelden - Melden Sie sich an"),
            timeout_ms=5000,
        )

        input(
            "\n>>> Bitte im Browser manuell einloggen und warten, bis die "
            "Finanzübersicht geladen ist.\n>>> Danach hier im Terminal [Enter] drücken: "
        )

        # Screenshot der Finanzübersicht / Konten und Karten
        save_screenshot(page, "finanzuebersicht")

        print("[2/6] Wähle Konto 'Privatgiro Online Neu' ...")
        page.get_by_role("link", name=re.compile(r"Privatgiro Online Neu")).first.click()
        page.wait_for_load_state("networkidle")

        print("[3/6] Öffne Filter ...")
        page.get_by_role("button", name="Filter", exact=True).click()

        print("[4/6] Wähle Zeitraum '6 Monate' und wende Filter an ...")
        zeitraum = page.get_by_role("combobox", name="Zeitraum", exact=True)
        zeitraum.click()

        # Option '6 Monate' im geöffneten Dropdown auswählen
        option_6m = page.get_by_role("option", name=re.compile(r"6 Monate")).first
        if not click_if_visible(option_6m, timeout_ms=2000):
            fallback_6m = page.get_by_text(re.compile(r"^6 Monate")).last
            if not click_if_visible(fallback_6m, timeout_ms=2000):
                zeitraum.click()

        page.get_by_role("button", name="Filter anwenden", exact=True).click()

        input(
            "\n>>> Falls eine Freigabe (pushTAN / Mobile) angefordert wird, bitte jetzt "
            "auf dem Handy bestätigen und warten, bis die Umsätze geladen sind.\n"
            ">>> Danach hier im Terminal [Enter] drücken: "
        )

        print("[5/6] Öffne Exportieren-Menü und lade 'Excel (CSV-CAMT V8)' herunter ...")
        page.get_by_role("button", name="Exportieren", exact=True).click()

        with page.expect_download(timeout=60_000) as download_info:
            page.get_by_role("link", name="Excel (CSV-CAMT V8)", exact=True).click()

        download = download_info.value
        today = datetime.now().strftime("%Y-%m-%d")
        target_path = DATA_DIR / f"sskm_umsaetze_{today}.csv"
        download.save_as(str(target_path))
        print(f"[6/6] Fertig! CSV gespeichert unter: {target_path}")

        logout = input("\n>>> Jetzt automatisch abmelden und Browser schließen? [J/n]: ").strip()
        if logout.lower() in ("", "j", "ja", "y", "yes") and click_if_visible(
            page.get_by_role("button", name=re.compile(r"Abmelden"))
        ):
            print("      Erfolgreich abgemeldet.")

        context.close()


if __name__ == "__main__":
    run_export()
