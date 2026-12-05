"""Interactive SSKM Playwright import session with live CDP browser screencast."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from web.core_bridge import CoreBridge

logger = logging.getLogger(__name__)

START_URL = "https://www.sskm.de/de/home.html"
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 820

SSKM_STEPS: list[dict[str, Any]] = [
    {
        "index": 0,
        "id": "open",
        "title": "SSKM öffnen & Login vorbereiten",
        "description": "Startet Chromium mit persistentem Profil, öffnet sskm.de, bestätigt ggf. das Cookie-Banner und öffnet das Anmelde-Formular.",
    },
    {
        "index": 1,
        "id": "login",
        "title": "Manueller Login",
        "description": "Im Browser rechts einloggen und warten, bis die Finanzübersicht geladen ist. Danach auf „Login erledigt – Weiter“ klicken.",
    },
    {
        "index": 2,
        "id": "filter",
        "title": "Konto & 6-Monats-Filter",
        "description": "Erstellt einen Screenshot der Finanzübersicht, öffnet das Konto „Privatgiro Online Neu“ und wählt den Zeitraum „6 Monate“.",
    },
    {
        "index": 3,
        "id": "tan",
        "title": "Freigabe (pushTAN / Mobile)",
        "description": "Falls eine pushTAN/Mobile-Freigabe angefordert wird, auf dem Handy bestätigen und warten, bis die Umsätze geladen sind. Danach auf „Freigabe erledigt – Export starten“ klicken.",
    },
    {
        "index": 4,
        "id": "export",
        "title": "CSV-Export (CAMT V8)",
        "description": "Klickt „Exportieren“ → „Excel (CSV-CAMT V8)“ und speichert die Datei unter data/sskm_umsaetze_YYYY-MM-DD.csv.",
    },
    {
        "index": 5,
        "id": "etl",
        "title": "Automatischer ETL-Import",
        "description": "Führt ETL_SSKM aus home_office_core aus und übernimmt neue Buchungen idempotent in data/banken/transactions.jsonl.",
    },
    {
        "index": 6,
        "id": "done",
        "title": "Abschluss & Abmelden",
        "description": "Import abgeschlossen. Optional über „Abmelden & Browser schließen“ sicher bei SSKM abmelden.",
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


class SskmImportSession:
    """Manages one guided Playwright SSKM import session and streams frames over WebSocket."""

    def __init__(self, bridge: CoreBridge, project_root: Path) -> None:
        self._bridge = bridge
        self._project_root = project_root
        self._profile_dir = project_root / "scripts" / ".browser-profile"
        self._data_dir = bridge.home_dir / "data"

        self._status: str = "idle"
        self._step_index: int = -1
        self._instruction: str = (
            "Klicke auf „SSKM-Import starten“, um den Browser zu öffnen und den geführten Export zu beginnen."
        )
        self._external_window: bool = False
        self._include_pending: bool = False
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
        """Return the read-only source of scripts/sskm_export.py."""
        script_path = self._project_root / "scripts" / "sskm_export.py"
        if not script_path.exists():
            return "# scripts/sskm_export.py nicht gefunden"
        return script_path.read_text(encoding="utf-8")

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
            "steps": SSKM_STEPS,
            "instruction": self._instruction,
            "external_window": self._external_window,
            "include_pending": self._include_pending,
            "current_url": self._current_url,
            "page_title": self._page_title,
            "browser_active": browser_open,
            "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            "can_start": not active,
            "can_continue": self._status in ("waiting_login", "waiting_tan"),
            "continue_label": (
                "Login erledigt – Weiter"
                if self._status == "waiting_login"
                else "Freigabe erledigt – Export starten"
                if self._status == "waiting_tan"
                else "Weiter"
            ),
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
    ) -> dict[str, Any]:
        """Start a new guided SSKM browser import session."""
        async with self._lock:
            if self._runner_task and not self._runner_task.done():
                raise RuntimeError("Ein SSKM-Import läuft bereits.")
            await self._close_browser()

            self._external_window = external_window
            self._include_pending = include_pending
            self._error = None
            self._etl_result = None
            self._downloaded_file = None
            self._screenshot_file = None
            self._last_frame_b64 = None
            self._logs = []
            self._continue_event.clear()
            self._status = "starting"
            self._step_index = 0
            self._instruction = "Browser wird gestartet und sskm.de wird geöffnet …"
            self._log(
                "info",
                f"Starte SSKM-Import ({'externes Fenster' if external_window else 'eingebetteter Browser'}).",
            )
            await self._broadcast_state()

            self._runner_task = asyncio.create_task(self._run_flow())
            return self.get_state()

    async def continue_step(self) -> dict[str, Any]:
        """Resume the workflow after a manual login or pushTAN step."""
        if self._status not in ("waiting_login", "waiting_tan"):
            raise RuntimeError("Aktuell wartet kein Schritt auf eine Bestätigung.")
        self._log("info", f"Benutzer-Bestätigung erhalten ({self._status}).")
        self._continue_event.set()
        return self.get_state()

    async def logout_and_close(self) -> dict[str, Any]:
        """Attempt to click 'Abmelden' on SSKM and close the browser."""
        async with self._lock:
            if self._page is not None:
                try:
                    btn = self._page.get_by_role("button", name=re.compile(r"Abmelden"))
                    await btn.wait_for(state="visible", timeout=3000)
                    await btn.click()
                    await asyncio.sleep(1.0)
                    self._log("info", "Bei SSKM erfolgreich abgemeldet.")
                except Exception:  # noqa: BLE001
                    self._log("warn", "Abmelden-Button nicht gefunden – schließe Browser direkt.")
            await self._close_browser()
            self._instruction = "Browser geschlossen. Bereit für den nächsten Import."
            await self._broadcast_state()
            return self.get_state()

    async def cancel(self) -> dict[str, Any]:
        """Cancel any active import task and close Chromium cleanly."""
        async with self._lock:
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
                if not key:
                    return
                if len(key) == 1 and not msg.get("ctrlKey") and not msg.get("altKey") and not msg.get("metaKey"):
                    await self._cdp.send("Input.insertText", {"text": key})
                else:
                    vk = SPECIAL_KEY_CODES.get(key, 0)
                    await self._cdp.send(
                        "Input.dispatchKeyEvent",
                        {
                            "type": "rawKeyDown",
                            "key": key,
                            "code": str(msg.get("code", key)),
                            "windowsVirtualKeyCode": vk,
                            "nativeVirtualKeyCode": vk,
                            "modifiers": self._compute_modifiers(msg),
                        },
                    )
                    await self._cdp.send(
                        "Input.dispatchKeyEvent",
                        {
                            "type": "keyUp",
                            "key": key,
                            "code": str(msg.get("code", key)),
                            "windowsVirtualKeyCode": vk,
                            "nativeVirtualKeyCode": vk,
                            "modifiers": self._compute_modifiers(msg),
                        },
                    )
            elif action == "reload":
                await self._page.reload(wait_until="domcontentloaded")
            elif action == "go_back":
                await self._page.go_back(wait_until="domcontentloaded")
        except Exception as exc:  # noqa: BLE001
            logger.debug("Browser input forwarding error (%s): %s", action, exc)

    @staticmethod
    def _compute_modifiers(msg: dict[str, Any]) -> int:
        mods = 0
        if msg.get("altKey"):
            mods |= 1
        if msg.get("ctrlKey"):
            mods |= 2
        if msg.get("metaKey"):
            mods |= 4
        if msg.get("shiftKey"):
            mods |= 8
        return mods

    async def _run_flow(self) -> None:
        """Main Playwright state machine mirroring scripts/sskm_export.py."""
        try:
            from playwright.async_api import TimeoutError as PlaywrightTimeoutError
            from playwright.async_api import async_playwright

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

            # Step 0: Open SSKM
            self._log("info", f"[1/6] Öffne {START_URL} …")
            await self._page.goto(START_URL, wait_until="domcontentloaded")
            await self._refresh_page_meta()

            if await self._click_if_visible(self._page.get_by_role("link", name="Zustimmen"), PlaywrightTimeoutError):
                self._log("info", "Cookie-Banner bestätigt.")

            await self._click_if_visible(
                self._page.get_by_role("button", name="Anmelden - Melden Sie sich an"),
                PlaywrightTimeoutError,
                timeout_ms=5000,
            )
            await self._refresh_page_meta()

            # Step 1: Wait for manual login
            self._status = "waiting_login"
            self._step_index = 1
            self._instruction = (
                "Bitte im Browser rechts manuell einloggen und warten, bis die Finanzübersicht "
                "geladen ist. Danach links auf „Login erledigt – Weiter“ klicken."
            )
            self._log("info", "Warte auf manuellen Login …")
            await self._broadcast_state()

            self._continue_event.clear()
            await self._continue_event.wait()

            # Step 2: Screenshot, select account, apply 6-month filter
            self._status = "navigating"
            self._step_index = 2
            self._instruction = "Erstelle Screenshot, öffne Konto und setze 6-Monats-Filter …"
            await self._broadcast_state()

            shot_path = await self._save_screenshot("finanzuebersicht")
            self._screenshot_file = str(shot_path)
            self._log("info", f"Screenshot gespeichert: {shot_path.name}")

            self._log("info", "[2/6] Wähle Konto 'Privatgiro Online Neu' …")
            await self._page.get_by_role("link", name=re.compile(r"Privatgiro Online Neu")).first.click()
            await self._page.wait_for_load_state("networkidle")
            await self._refresh_page_meta()

            self._log("info", "[3/6] Öffne Filter …")
            await self._page.get_by_role("button", name="Filter", exact=True).click()

            self._log("info", "[4/6] Wähle Zeitraum '6 Monate' und wende Filter an …")
            zeitraum = self._page.get_by_role("combobox", name="Zeitraum", exact=True)
            await zeitraum.click()

            option_6m = self._page.get_by_role("option", name=re.compile(r"6 Monate")).first
            if not await self._click_if_visible(option_6m, PlaywrightTimeoutError, timeout_ms=2000):
                fallback_6m = self._page.get_by_text(re.compile(r"^6 Monate")).last
                if not await self._click_if_visible(fallback_6m, PlaywrightTimeoutError, timeout_ms=2000):
                    await zeitraum.click()

            await self._page.get_by_role("button", name="Filter anwenden", exact=True).click()
            await self._refresh_page_meta()

            # Step 3: Wait for pushTAN / Mobile confirmation
            self._status = "waiting_tan"
            self._step_index = 3
            self._instruction = (
                "Falls eine Freigabe (pushTAN / Mobile) angefordert wird, bitte jetzt auf dem Handy "
                "bestätigen und warten, bis die Umsätze geladen sind. Danach auf „Freigabe erledigt – Export starten“ klicken."
            )
            self._log("info", "Warte auf Freigabe / geladene Umsätze …")
            await self._broadcast_state()

            self._continue_event.clear()
            await self._continue_event.wait()

            # Step 4: Export CSV-CAMT V8
            self._status = "exporting"
            self._step_index = 4
            self._instruction = "Exportiere Umsätze als Excel (CSV-CAMT V8) …"
            self._log("info", "[5/6] Öffne Exportieren-Menü und lade 'Excel (CSV-CAMT V8)' herunter …")
            await self._broadcast_state()

            await self._page.get_by_role("button", name="Exportieren", exact=True).click()
            async with self._page.expect_download(timeout=60_000) as download_info:
                await self._page.get_by_role("link", name="Excel (CSV-CAMT V8)", exact=True).click()

            download = await download_info.value
            today = datetime.now().strftime("%Y-%m-%d")
            target_path = self._data_dir / f"sskm_umsaetze_{today}.csv"
            await download.save_as(str(target_path))
            self._downloaded_file = str(target_path)
            self._log("info", f"[6/6] CSV gespeichert unter: {target_path.name}")

            # Step 5: Automatic ETL_SSKM
            self._status = "importing"
            self._step_index = 5
            self._instruction = "Führe automatischen ETL-Import (ETL_SSKM) aus …"
            await self._broadcast_state()

            etl_result = await asyncio.to_thread(
                self._bridge.run_etl_sskm,
                input_path=str(target_path),
                include_pending=self._include_pending,
                dry_run=False,
            )
            self._etl_result = etl_result
            self._log(
                "info",
                f"ETL abgeschlossen: {etl_result.get('inserted', 0)} neu, "
                f"{etl_result.get('skipped_duplicate', 0)} Duplikate, "
                f"{etl_result.get('skipped_pending', 0)} vorgemerkt.",
            )

            # Step 6: Completed
            self._status = "completed"
            self._step_index = 6
            self._instruction = (
                "Import erfolgreich abgeschlossen! Du kannst dich jetzt über „Abmelden & Browser schließen“ "
                "abmelden oder direkt zu den Konten wechseln."
            )
            await self._broadcast_state()

        except asyncio.CancelledError:
            raise
        except Exception as exc:
            logger.exception("SSKM import flow failed")
            self._status = "error"
            self._error = str(exc)
            self._instruction = f"Fehler im SSKM-Import: {exc}"
            self._log("error", f"Fehler: {exc}")
            await self._broadcast_state()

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
        path = self._data_dir / f"sskm_{label}_{timestamp}.png"
        await self._page.screenshot(path=str(path), full_page=True)
        return path

    @staticmethod
    async def _click_if_visible(locator: Any, timeout_exc: type[Exception], timeout_ms: int = 3000) -> bool:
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
