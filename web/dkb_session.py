"""Interactive DKB Playwright import session with live CDP browser screencast."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from datetime import date, datetime
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from web.core_bridge import CoreBridge
from web.windows_keystore import KeystoreCredentials, read_windows_credential

logger = logging.getLogger(__name__)

START_URL = "https://banking.dkb.de/login"
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 820
LOGIN_WAIT_TIMEOUT_SECONDS = 300.0
TAN_WAIT_TIMEOUT_SECONDS = 300.0

DKB_STEPS: list[dict[str, Any]] = [
    {
        "index": 0,
        "id": "open",
        "title": "DKB öffnen & Login vorbereiten",
        "description": "Startet Chromium mit persistentem Profil, öffnet banking.dkb.de/login und schließt ggf. das Cookie-Banner.",
    },
    {
        "index": 1,
        "id": "login",
        "title": "Login & DKB-App-Freigabe",
        "description": "Füllt optional Anmeldename & Passwort aus dem Windows-Keystore vor und wartet automatisch, bis nach Captcha & DKB-App-Freigabe die Kontenübersicht geladen ist.",
    },
    {
        "index": 2,
        "id": "filter",
        "title": "Girokonto & Zeitraum-Filter",
        "description": "Erstellt einen Screenshot des Finanzstatus, öffnet das DKB Girokonto und setzt den Delta-Zeitraum (ab gewähltem Datum oder 180 Tage).",
    },
    {
        "index": 3,
        "id": "tan",
        "title": "Umsätze laden / ggf. Freigabe",
        "description": "Wartet, bis die gefilterten Umsätze geladen sind (falls eine zusätzliche DKB-App-Freigabe nötig ist, auf dem Handy bestätigen).",
    },
    {
        "index": 4,
        "id": "export",
        "title": "CSV-Export",
        "description": "Klickt in der Seitenleiste unter „Exportieren“ auf „CSV“ und speichert die Datei unter data/dkb_umsaetze_YYYY-MM-DD.csv.",
    },
    {
        "index": 5,
        "id": "etl",
        "title": "Automatischer ETL-Import",
        "description": "Führt ETL_DKB aus home_office_core aus und übernimmt neue Buchungen idempotent in data/banken/transactions.jsonl.",
    },
    {
        "index": 6,
        "id": "done",
        "title": "Abschluss & Abmelden",
        "description": "Import abgeschlossen. Optional über „Abmelden & Browser schließen“ sicher bei DKB abmelden.",
    },
]

SPECIAL_KEY_CODES: dict[str, int] = {
    "Backspace": 8,
    "Tab": 9,
    "Enter": 13,
    "Escape": 27,
    "Space": 32,
    " ": 32,
    "PageUp": 33,
    "PageDown": 34,
    "End": 35,
    "Home": 36,
    "ArrowLeft": 37,
    "ArrowUp": 38,
    "ArrowRight": 39,
    "ArrowDown": 40,
    "Delete": 46,
}


class DkbImportSession:
    """Manages one guided Playwright DKB import session and streams frames over WebSocket."""

    def __init__(self, bridge: CoreBridge, project_root: Path) -> None:
        self._bridge = bridge
        self._project_root = project_root
        self._profile_dir = project_root / "scripts" / ".browser-profile-dkb"
        self._data_dir = bridge.home_dir / "data"

        self._status: str = "idle"
        self._step_index: int = -1
        self._instruction: str = (
            "Klicke auf „DKB-Import starten“, um den Browser zu öffnen und den geführten Export zu beginnen."
        )
        self._external_window: bool = False
        self._include_pending: bool = False
        self._keystore_name: str = ""
        self._date_from: str | None = None
        self._credentials: KeystoreCredentials | None = None
        self._current_url: str = ""
        self._page_title: str = ""
        self._downloaded_file: str | None = None
        self._screenshot_file: str | None = None
        self._etl_result: dict[str, Any] | None = None
        self._error: str | None = None
        self._logs: list[dict[str, str]] = []

        self._playwright: Any = None
        self._context: Any = None
        self._page: Any = None
        self._cdp: Any = None
        self._runner_task: asyncio.Task[None] | None = None
        self._continue_event = asyncio.Event()
        self._clients: set[WebSocket] = set()
        self._last_frame_b64: str | None = None
        self._lock = asyncio.Lock()

    def get_script_source(self) -> str:
        """Return the read-only source of scripts/dkb_export.py."""
        script_path = self._project_root / "scripts" / "dkb_export.py"
        if not script_path.exists():
            return "# scripts/dkb_export.py nicht gefunden"
        return script_path.read_text(encoding="utf-8")

    def _get_delta_info(self) -> dict[str, Any]:
        """Return the latest imported DKB transaction date and count."""
        try:
            return self._bridge.get_dkb_import_info()
        except Exception:  # noqa: BLE001
            return {"loaded_until": None, "loaded_from": None, "transaction_count": 0}

    def get_state(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of the current import session."""
        active = self._status in (
            "starting",
            "waiting_login",
            "navigating",
            "waiting_tan",
            "exporting",
            "importing",
        )
        browser_open = self._context is not None
        return {
            "status": self._status,
            "step_index": self._step_index,
            "steps": DKB_STEPS,
            "instruction": self._instruction,
            "external_window": self._external_window,
            "include_pending": self._include_pending,
            "keystore_name": self._keystore_name,
            "date_from": self._date_from,
            "delta_info": self._get_delta_info(),
            "current_url": self._current_url,
            "page_title": self._page_title,
            "browser_active": browser_open,
            "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            "can_start": not active,
            "can_logout": browser_open and self._status == "completed",
            "can_cancel": active or browser_open,
            "downloaded_file": self._downloaded_file,
            "screenshot_file": self._screenshot_file,
            "etl_result": self._etl_result,
            "error": self._error,
            "logs": list(self._logs),
        }

    def set_last_etl_result(self, result: dict[str, Any], message: str) -> None:
        """Record the outcome of a direct CSV ETL run in the session summary."""
        self._etl_result = result
        self._downloaded_file = result.get("input_file")
        self._error = None
        self._log("info", message)

    async def register_client(self, ws: WebSocket) -> None:
        """Register a WebSocket client and send initial state + last frame."""
        self._clients.add(ws)
        await self._send_safe(ws, {"type": "state", "state": self.get_state()})
        if self._last_frame_b64 and self._context is not None:
            await self._send_safe(
                ws,
                {
                    "type": "frame",
                    "data": self._last_frame_b64,
                    "width": VIEWPORT_WIDTH,
                    "height": VIEWPORT_HEIGHT,
                    "url": self._current_url,
                    "title": self._page_title,
                },
            )

    def unregister_client(self, ws: WebSocket) -> None:
        """Remove a disconnected WebSocket client."""
        self._clients.discard(ws)

    async def start(
        self,
        *,
        external_window: bool = False,
        include_pending: bool = False,
        keystore_name: str | None = None,
        date_from: str | None = None,
    ) -> dict[str, Any]:
        """Start a new guided DKB browser import session."""
        cleaned_keystore = (keystore_name or "").strip()
        cleaned_date_from = (date_from or "").strip() or None
        if cleaned_date_from is not None:
            try:
                date.fromisoformat(cleaned_date_from)
            except ValueError as exc:
                raise ValueError(
                    f"Ungültiges Delta-Datum '{cleaned_date_from}' (erwartet YYYY-MM-DD)."
                ) from exc

        credentials: KeystoreCredentials | None = None
        if cleaned_keystore:
            credentials = read_windows_credential(cleaned_keystore)

        async with self._lock:
            if self._runner_task and not self._runner_task.done():
                raise RuntimeError("Ein DKB-Import läuft bereits.")
            await self._close_browser()

            self._external_window = external_window
            self._include_pending = include_pending
            self._keystore_name = cleaned_keystore
            self._date_from = cleaned_date_from
            self._credentials = credentials
            self._error = None
            self._etl_result = None
            self._downloaded_file = None
            self._screenshot_file = None
            self._last_frame_b64 = None
            self._logs = []
            self._continue_event.clear()
            self._status = "starting"
            self._step_index = 0
            self._instruction = "Browser wird gestartet und banking.dkb.de wird geöffnet …"
            self._log(
                "info",
                f"Starte DKB-Import ({'externes Fenster' if external_window else 'eingebetteter Browser'}).",
            )
            if not external_window:
                self._log(
                    "warn",
                    "Hinweis: DKB Friendly Captcha bleibt im eingebetteten Headless-Browser oft hängen – "
                    "empfohlen ist „Im externen Browserfenster öffnen“.",
                )
            if cleaned_keystore:
                self._log("info", f"Zugangsdaten aus Windows-Keystore '{cleaned_keystore}' geladen.")
            if cleaned_date_from:
                self._log("info", f"Delta-Import aktiv ab: {self._format_de_date(cleaned_date_from)}.")
            await self._broadcast_state()

            self._runner_task = asyncio.create_task(self._run_flow())
            return self.get_state()

    async def continue_step(self) -> dict[str, Any]:
        """Resume the workflow after a manual login or 2FA step."""
        if self._status not in ("waiting_login", "waiting_tan"):
            raise RuntimeError("Aktuell wartet kein Schritt auf eine Bestätigung.")
        self._log("info", f"Benutzer-Bestätigung erhalten ({self._status}).")
        self._continue_event.set()
        return self.get_state()

    async def logout_and_close(self) -> dict[str, Any]:
        """Attempt to click 'Benutzermenü' -> 'Abmelden' on DKB and close the browser."""
        async with self._lock:
            if self._page is not None:
                try:
                    url = self._page.url or ""
                    if "/timeout" in url or "/login" in url:
                        self._log("info", "DKB-Session war bereits abgemeldet.")
                    else:
                        menu_btn = self._page.get_by_role("button", name="Benutzermenü")
                        await menu_btn.wait_for(state="visible", timeout=3000)
                        await menu_btn.click()
                        logout_item = self._page.get_by_role("menuitem", name="Abmelden")
                        await logout_item.wait_for(state="visible", timeout=3000)
                        await logout_item.click()
                        await asyncio.sleep(1.0)
                        self._log("info", "Bei DKB erfolgreich abgemeldet.")
                except Exception:  # noqa: BLE001
                    self._log("warn", "Abmelden-Menü nicht gefunden – schließe Browser direkt.")
            await self._close_browser()
            self._instruction = "Browser geschlossen. Bereit für den nächsten Import."
            await self._broadcast_state()
            return self.get_state()

    async def cancel(self) -> dict[str, Any]:
        """Cancel any active import task and close Chromium cleanly."""
        async with self._lock:
            self._credentials = None
            task = self._runner_task
            self._runner_task = None
            if task and not task.done():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
            await self._close_browser()
            if self._status != "completed":
                self._status = "cancelled"
                self._instruction = "Import abgebrochen. Du kannst jederzeit neu starten."
                self._log("warn", "Import-Session wurde abgebrochen.")
            await self._broadcast_state()
            return self.get_state()

    async def shutdown(self) -> None:
        """Gracefully close browser resources on FastAPI shutdown."""
        with contextlib.suppress(Exception):
            await self.cancel()

    async def handle_browser_input(self, msg: dict[str, Any]) -> None:
        """Forward mouse, wheel, keyboard, and navigation actions to the live Playwright page."""
        if self._cdp is None or self._page is None:
            return
        action = str(msg.get("type", ""))
        try:
            if action in ("mouse_move", "mouse_down", "mouse_up"):
                x = float(msg.get("x", 0))
                y = float(msg.get("y", 0))
                button = str(msg.get("button", "left"))
                click_count = int(msg.get("clickCount", 1))
                cdp_type = {
                    "mouse_move": "mouseMoved",
                    "mouse_down": "mousePressed",
                    "mouse_up": "mouseReleased",
                }[action]
                await self._cdp.send(
                    "Input.dispatchMouseEvent",
                    {
                        "type": cdp_type,
                        "x": x,
                        "y": y,
                        "button": button if action != "mouse_move" else "none",
                        "clickCount": click_count if action != "mouse_move" else 0,
                    },
                )
            elif action == "wheel":
                await self._cdp.send(
                    "Input.dispatchMouseEvent",
                    {
                        "type": "mouseWheel",
                        "x": float(msg.get("x", 0)),
                        "y": float(msg.get("y", 0)),
                        "deltaX": float(msg.get("deltaX", 0)),
                        "deltaY": float(msg.get("deltaY", 0)),
                    },
                )
            elif action == "key_down":
                key = str(msg.get("key", ""))
                text = str(msg.get("text", ""))
                code = str(msg.get("code", ""))
                vk = SPECIAL_KEY_CODES.get(key, 0)
                if len(key) == 1 and not msg.get("ctrlKey") and not msg.get("altKey"):
                    await self._cdp.send(
                        "Input.dispatchKeyEvent",
                        {"type": "keyDown", "key": key, "code": code, "text": text or key},
                    )
                else:
                    await self._cdp.send(
                        "Input.dispatchKeyEvent",
                        {
                            "type": "rawKeyDown",
                            "key": key,
                            "code": code,
                            "windowsVirtualKeyCode": vk,
                            "nativeVirtualKeyCode": vk,
                        },
                    )
            elif action == "key_up":
                key = str(msg.get("key", ""))
                code = str(msg.get("code", ""))
                vk = SPECIAL_KEY_CODES.get(key, 0)
                await self._cdp.send(
                    "Input.dispatchKeyEvent",
                    {
                        "type": "keyUp",
                        "key": key,
                        "code": code,
                        "windowsVirtualKeyCode": vk,
                        "nativeVirtualKeyCode": vk,
                    },
                )
            elif action == "paste":
                text = str(msg.get("text", ""))
                if text:
                    await self._cdp.send("Input.insertText", {"text": text})
            elif action == "reload":
                await self._page.reload(wait_until="domcontentloaded")
                await self._refresh_page_meta()
            elif action in ("back", "go_back"):
                await self._page.go_back(wait_until="domcontentloaded")
                await self._refresh_page_meta()
        except Exception as exc:  # noqa: BLE001
            logger.debug("Ignoring browser input error (%s): %s", action, exc)

    async def _run_flow(self) -> None:
        """Execute the 7-step DKB export and ETL flow."""
        try:
            from playwright.async_api import TimeoutError as PlaywrightTimeoutError
            from playwright.async_api import async_playwright
        except ImportError as exc:
            self._fail(
                "Playwright ist nicht installiert. Bitte `pip install -e .[web]` und `playwright install chromium` ausführen."
            )
            logger.error("Playwright import error: %s", exc)
            await self._broadcast_state()
            return

        try:
            self._data_dir.mkdir(parents=True, exist_ok=True)
            self._profile_dir.mkdir(parents=True, exist_ok=True)

            self._playwright = await async_playwright().start()
            self._context = await self._playwright.chromium.launch_persistent_context(
                user_data_dir=str(self._profile_dir),
                headless=not self._external_window,
                accept_downloads=True,
                viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            )
            self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
            await self._start_screencast()

            # Step 0: Open banking.dkb.de/login + Cookie banner
            self._log("info", f"Öffne {START_URL} …")
            await self._page.goto(START_URL, wait_until="domcontentloaded")
            await self._refresh_page_meta()

            if await self._click_if_visible(self._page.locator("#deny"), PlaywrightTimeoutError, timeout_ms=5000):
                self._log("info", "Cookie-Banner abgelehnt (#deny).")

            # Step 1: Login + Friendly Captcha + DKB-App 2FA
            self._status = "waiting_login"
            self._step_index = 1
            if self._credentials is not None:
                prefilled = await self._prefill_login_form(self._credentials)
                self._credentials = None
                if prefilled:
                    self._instruction = (
                        "Anmeldename & Passwort wurden aus dem Keystore eingefügt. "
                        "Bitte im Live-Browser auf „Anmelden“ klicken und die DKB-App-Freigabe bestätigen – "
                        "der Export startet automatisch, sobald der Finanzstatus geladen ist."
                    )
                else:
                    self._instruction = (
                        "Bitte im Live-Browser bei DKB einloggen und die DKB-App-Freigabe bestätigen."
                    )
            else:
                self._instruction = (
                    "Bitte im Live-Browser bei DKB einloggen (Anmeldename, Passwort, ggf. Captcha & DKB-App-Freigabe). "
                    "Der Export startet automatisch, sobald die Kontenübersicht geladen ist."
                )
            await self._broadcast_state()

            await self._wait_for_overview_loaded()

            # Step 2: Screenshot + Girokonto + Date filter
            self._status = "navigating"
            self._step_index = 2
            self._instruction = "Erstelle Screenshot des Finanzstatus, öffne das DKB Girokonto und setze den Zeitraum …"
            await self._broadcast_state()
            await self._refresh_page_meta()

            screenshot = await self._save_screenshot("finanzstatus")
            self._screenshot_file = str(screenshot)
            self._log("info", f"Screenshot gespeichert: {screenshot.name}")

            self._log("info", "Öffne DKB Girokonto (Umsatzliste) …")
            giro_link = self._page.locator('a[data-t-id="transactions-list-button"]').first
            if not await self._click_if_visible(giro_link, PlaywrightTimeoutError, timeout_ms=5000):
                await self._page.get_by_role(
                    "link", name=re.compile(r"Umsatzliste von DKB Girokonto")
                ).first.click()
            with contextlib.suppress(PlaywrightTimeoutError):
                await self._page.wait_for_url("**/account/**", timeout=15_000)
            with contextlib.suppress(PlaywrightTimeoutError):
                await self._page.wait_for_load_state("networkidle", timeout=10_000)
            await self._refresh_page_meta()

            await self._apply_date_filter(PlaywrightTimeoutError)

            # Step 3: Wait for transactions & CSV export button (or 2FA if prompted)
            self._status = "waiting_tan"
            self._step_index = 3
            self._instruction = (
                "Warte auf geladene Umsätze (falls eine DKB-App-Freigabe angefordert wird, "
                "bitte auf dem Handy bestätigen) …"
            )
            await self._broadcast_state()

            await self._wait_for_export_ready(PlaywrightTimeoutError)

            # Step 4: CSV Export
            self._status = "exporting"
            self._step_index = 4
            self._instruction = "Lade CSV-Export herunter …"
            await self._broadcast_state()

            self._log("info", "Klicke „CSV“ unter „Exportieren“ …")
            async with self._page.expect_download(timeout=60_000) as download_info:
                await self._page.get_by_role("button", name="CSV", exact=True).click()
            download = await download_info.value
            today = datetime.now().strftime("%Y-%m-%d")
            target_path = self._data_dir / f"dkb_umsaetze_{today}.csv"
            await download.save_as(str(target_path))
            self._downloaded_file = str(target_path)
            self._log("info", f"CSV gespeichert: {target_path.name}")

            # Step 5: Automatic ETL_DKB
            self._status = "importing"
            self._step_index = 5
            self._instruction = "Führe ETL_DKB (home_office_core) aus …"
            await self._broadcast_state()

            etl_result = await asyncio.to_thread(
                self._bridge.run_etl_dkb,
                input_path=str(target_path),
                include_pending=self._include_pending,
                dry_run=False,
            )
            self._etl_result = etl_result
            self._log(
                "info",
                f"ETL_DKB fertig: {etl_result.get('inserted', 0)} neu, "
                f"{etl_result.get('skipped_duplicate', 0)} Duplikate, "
                f"{etl_result.get('skipped_pending', 0)} vorgemerkt.",
            )

            # Step 6: Done
            self._status = "completed"
            self._step_index = 6
            self._instruction = (
                f"Import abgeschlossen! {etl_result.get('inserted', 0)} neue Buchung(en) übernommen. "
                "Du kannst dich jetzt über „Abmelden & Schließen“ sicher bei DKB abmelden."
            )
            await self._refresh_page_meta()
            await self._broadcast_state()

        except asyncio.CancelledError:
            self._credentials = None
            raise
        except Exception as exc:
            self._credentials = None
            logger.exception("DKB import flow failed")
            self._fail(str(exc))
            await self._broadcast_state()

    def _fail(self, message: str) -> None:
        self._status = "error"
        self._error = message
        self._instruction = f"Fehler im Ablauf: {message}"
        self._log("error", message)

    @staticmethod
    def _format_de_date(iso_date: str) -> str:
        """Format ISO YYYY-MM-DD as German DD.MM.YYYY for DKB date inputs."""
        parsed = date.fromisoformat(iso_date)
        return parsed.strftime("%d.%m.%Y")

    async def _prefill_login_form(self, credentials: KeystoreCredentials) -> bool:
        """Pre-fill DKB #username and #password fields from Windows Keystore."""
        if self._page is None:
            return False
        try:
            user_input = self._page.locator("#username").first
            pass_input = self._page.locator("#password").first
            await user_input.wait_for(state="visible", timeout=10_000)
            await user_input.fill(credentials.username)
            await pass_input.fill(credentials.password)
            self._log("info", "Anmeldename und Passwort aus Keystore vorausgefüllt.")
            return True
        except Exception as exc:  # noqa: BLE001
            self._log("warn", f"Keystore-Vorbelegung übersprungen: {exc}")
            return False

    async def _wait_for_overview_loaded(self) -> None:
        """Wait until the DKB account overview (Home / Konten & Karten) is visible."""
        if self._page is None:
            return
        overview_link = self._page.locator('a[data-t-id="transactions-list-button"]').first
        fallback_link = self._page.get_by_role(
            "link", name=re.compile(r"Umsatzliste von DKB Girokonto")
        ).first

        loop = asyncio.get_running_loop()
        deadline = loop.time() + LOGIN_WAIT_TIMEOUT_SECONDS
        while loop.time() < deadline:
            if self._continue_event.is_set():
                self._continue_event.clear()
                return
            for candidate in (overview_link, fallback_link):
                visible = False
                with contextlib.suppress(Exception):
                    visible = await candidate.is_visible()
                if visible:
                    self._log("info", "DKB-Finanzstatus erkannt – fahre automatisch fort.")
                    await asyncio.sleep(0.6)
                    return
            await asyncio.sleep(0.8)

        raise TimeoutError("Zeitüberschreitung beim Warten auf den DKB-Finanzstatus nach Login.")

    async def _apply_date_filter(self, timeout_exc: type[Exception]) -> None:
        """Open 'Zeitraum festlegen' and select either custom Delta date_from or '180 Tage'."""
        if self._page is None:
            return
        self._log("info", "Öffne Zeitraum-Dialog …")
        await self._page.get_by_role("button", name=re.compile(r"^Zeitraum festlegen")).click()

        if self._date_from:
            from_de = self._format_de_date(self._date_from)
            to_de = datetime.now().strftime("%d.%m.%Y")
            self._log("info", f"Setze Delta-Zeitraum {from_de} bis {to_de} …")
            date_from_input = self._page.locator("#dateFrom")
            date_to_input = self._page.locator("#dateTo")
            await date_from_input.wait_for(state="visible", timeout=5_000)
            await date_from_input.fill(from_de)
            await date_to_input.fill(to_de)
        else:
            self._log("info", "Wähle Zeitraum-Preset „180 Tage“ (6 Monate) …")
            await self._page.get_by_role("button", name="180 Tage", exact=True).click()

        await self._page.get_by_role("button", name="Umsätze anzeigen", exact=True).click()
        with contextlib.suppress(timeout_exc):
            await self._page.wait_for_load_state("networkidle", timeout=10_000)
        await self._refresh_page_meta()

    async def _wait_for_export_ready(self, timeout_exc: type[Exception]) -> None:
        """Wait until the sidebar CSV export button is visible and enabled (or 2FA finishes)."""
        if self._page is None:
            return
        csv_btn = self._page.get_by_role("button", name="CSV", exact=True).first
        tan_indicator = self._page.get_by_text(
            re.compile(r"(DKB-App|Freigabe|Bestätige.*App|TAN)", re.IGNORECASE)
        ).first

        loop = asyncio.get_running_loop()
        deadline = loop.time() + TAN_WAIT_TIMEOUT_SECONDS
        tan_logged = False

        while loop.time() < deadline:
            if self._continue_event.is_set():
                self._continue_event.clear()
                return
            tan_visible = False
            with contextlib.suppress(Exception):
                tan_visible = await tan_indicator.is_visible()
            if tan_visible:
                if not tan_logged:
                    self._log("info", "DKB-App-Freigabe erkannt – warte auf Bestätigung …")
                    tan_logged = True
                await asyncio.sleep(1.0)
                continue

            btn_ready = False
            with contextlib.suppress(Exception):
                btn_ready = await csv_btn.is_visible() and await csv_btn.is_enabled()
            if btn_ready:
                with contextlib.suppress(timeout_exc):
                    await self._page.wait_for_load_state("networkidle", timeout=5_000)
                await asyncio.sleep(0.4)
                return

            await asyncio.sleep(0.8)

        raise TimeoutError("Zeitüberschreitung beim Warten auf den DKB CSV-Export-Button.")

    async def _start_screencast(self) -> None:
        """Attach a CDP session to stream live JPEG frames of the active page."""
        if self._context is None or self._page is None:
            return
        self._cdp = await self._context.new_cdp_session(self._page)

        def _on_frame(params: dict[str, Any]) -> None:
            asyncio.create_task(self._handle_screencast_frame(params))

        self._cdp.on("Page.screencastFrame", _on_frame)
        await self._cdp.send(
            "Page.startScreencast",
            {
                "format": "jpeg",
                "quality": 75,
                "maxWidth": VIEWPORT_WIDTH,
                "maxHeight": VIEWPORT_HEIGHT,
                "everyNthFrame": 1,
            },
        )

    async def _handle_screencast_frame(self, params: dict[str, Any]) -> None:
        session_id = params.get("sessionId")
        data = params.get("data")
        if self._cdp is not None and session_id is not None:
            with contextlib.suppress(Exception):
                await self._cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
        if not data:
            return
        self._last_frame_b64 = data
        if self._page is not None:
            with contextlib.suppress(Exception):
                self._current_url = self._page.url
        payload = {
            "type": "frame",
            "data": data,
            "width": VIEWPORT_WIDTH,
            "height": VIEWPORT_HEIGHT,
            "url": self._current_url,
            "title": self._page_title,
        }
        await self._broadcast(payload)

    async def _refresh_page_meta(self) -> None:
        if self._page is None:
            return
        with contextlib.suppress(Exception):
            self._current_url = self._page.url
            self._page_title = await self._page.title()

    async def _save_screenshot(self, label: str) -> Path:
        self._data_dir.mkdir(parents=True, exist_ok=True)
        timestamp = datetime.now().strftime("%Y-%m-%d_%H-%M-%S")
        path = self._data_dir / f"dkb_{label}_{timestamp}.png"
        await self._page.screenshot(path=str(path), full_page=True)
        return path

    @staticmethod
    async def _click_if_visible(
        locator: Any, timeout_exc: type[Exception], timeout_ms: int = 3000
    ) -> bool:
        try:
            await locator.wait_for(state="visible", timeout=timeout_ms)
            await locator.click()
            return True
        except timeout_exc:
            return False

    async def _close_browser(self) -> None:
        if self._cdp is not None:
            with contextlib.suppress(Exception):
                await self._cdp.send("Page.stopScreencast")
            with contextlib.suppress(Exception):
                await self._cdp.detach()
            self._cdp = None
        if self._context is not None:
            with contextlib.suppress(Exception):
                await self._context.close()
            self._context = None
        if self._playwright is not None:
            with contextlib.suppress(Exception):
                await self._playwright.stop()
            self._playwright = None
        self._page = None
        self._current_url = ""
        self._page_title = ""

    def _log(self, level: str, message: str) -> None:
        ts = datetime.now().strftime("%H:%M:%S")
        self._logs.append({"ts": ts, "level": level, "message": message})
        if len(self._logs) > 100:
            self._logs = self._logs[-100:]

    async def _broadcast_state(self) -> None:
        await self._broadcast({"type": "state", "state": self.get_state()})

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        if not self._clients:
            return
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            ok = await self._send_safe(ws, payload)
            if not ok:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)

    @staticmethod
    async def _send_safe(ws: WebSocket, payload: dict[str, Any]) -> bool:
        try:
            await ws.send_json(payload)
            return True
        except Exception:  # noqa: BLE001
            return False
