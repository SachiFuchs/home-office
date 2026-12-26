"""DKB Online-Banking Umsätze als CSV exportieren (analog scripts/sskm_export.py).

Ablauf:
1. Öffnet Chromium mit persistentem Profil (`scripts/.browser-profile-dkb`).
2. Öffnet https://banking.dkb.de/login und lehnt ggf. das Cookie-Banner ab (`#deny`).
3. Du loggst dich manuell ein (inkl. Friendly Captcha & DKB-App-Freigabe / 2FA)
   und drückst im Terminal [Enter], sobald die Startseite (Konten & Karten) geladen ist.
4. Das Skript erstellt einen Screenshot des Finanzstatus, öffnet das DKB Girokonto,
   setzt den Zeitraum auf „180 Tage“ (6 Monate) und klickt „Umsätze anzeigen“.
5. Falls eine zusätzliche Freigabe nötig ist, bestätigst du sie und drückst [Enter].
6. Das Skript exportiert „CSV“ nach `data/dkb_umsaetze_YYYY-MM-DD.csv`
   und meldet sich optional wieder über „Benutzermenü“ -> „Abmelden“ ab.
"""

from __future__ import annotations

import re
from datetime import datetime
from pathlib import Path

from playwright.sync_api import Page, sync_playwright
from playwright.sync_api import TimeoutError as PlaywrightTimeoutError

ROOT_DIR = Path(__file__).resolve().parent.parent
PROFILE_DIR = Path(__file__).resolve().parent / ".browser-profile-dkb"
DATA_DIR = ROOT_DIR / "data"
START_URL = "https://banking.dkb.de/login"


def save_screenshot(page: Page, label: str) -> Path:
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
    path = DATA_DIR / f"dkb_{label}_{timestamp}.png"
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

        # Usercentrics Cookie-Banner nur schließen, wenn es angezeigt wird
        if click_if_visible(page.locator("#deny"), timeout_ms=5000):
            print("      Cookie-Banner abgelehnt.")

        input(
            "\n>>> Bitte im Browser manuell einloggen, ggf. Captcha & DKB-App-Freigabe "
            "bestätigen und warten, bis die Kontenübersicht (Home) geladen ist.\n"
            ">>> Danach hier im Terminal [Enter] drücken: "
        )

        # Screenshot des Finanzstatus / Konten und Karten
        save_screenshot(page, "finanzstatus")

        print("[2/6] Öffne DKB Girokonto (Umsatzliste) ...")
        giro_link = page.locator('a[data-t-id="transactions-list-button"]').first
        if not click_if_visible(giro_link, timeout_ms=5000):
            page.get_by_role("link", name=re.compile(r"Umsatzliste von DKB Girokonto")).first.click()
        page.wait_for_url("**/account/**", timeout=15_000)
        page.wait_for_load_state("networkidle")

        print("[3/6] Öffne Zeitraum-Dialog ...")
        page.get_by_role("button", name=re.compile(r"^Zeitraum festlegen")).click()

        print("[4/6] Wähle Zeitraum '180 Tage' und klicke 'Umsätze anzeigen' ...")
        page.get_by_role("button", name="180 Tage", exact=True).click()
        page.get_by_role("button", name="Umsätze anzeigen", exact=True).click()
        page.wait_for_load_state("networkidle")

        print("[5/6] Lade CSV-Export aus der Seitenleiste ('Exportieren' -> 'CSV') herunter ...")
        with page.expect_download(timeout=60_000) as download_info:
            page.get_by_role("button", name="CSV", exact=True).click()

        download = download_info.value
        today = datetime.now().strftime("%Y-%m-%d")
        target_path = DATA_DIR / f"dkb_umsaetze_{today}.csv"
        download.save_as(str(target_path))
        print(f"[6/6] Fertig! CSV gespeichert unter: {target_path}")

        logout = input("\n>>> Jetzt automatisch abmelden und Browser schließen? [J/n]: ").strip()
        if (
            logout.lower() in ("", "j", "ja", "y", "yes")
            and click_if_visible(page.get_by_role("button", name="Benutzermenü"), timeout_ms=3000)
            and click_if_visible(page.get_by_role("menuitem", name="Abmelden"), timeout_ms=3000)
        ):
            print("      Erfolgreich abgemeldet.")

        context.close()


if __name__ == "__main__":
    run_export()
