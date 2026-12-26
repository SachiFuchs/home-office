"""Interactive uniVersa Kundenportal Playwright session with live CDP screencast and auto-download capture."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import datetime
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from web.core_bridge import CoreBridge

logger = logging.getLogger(__name__)

UNIVERSA_START_URL = "https://kundenportal.universa.de/login"
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 820
DESKTOP_CHROME_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)

UNIVERSA_STEPS: list[dict[str, Any]] = [
    {
        "index": 0,
        "id": "open",
        "title": "uniVersa Kundenportal öffnen",
        "description": "Startet Chromium mit persistentem Profil und öffnet https://kundenportal.universa.de/login.",
    },
    {
        "index": 1,
        "id": "login",
        "title": "Im Kundenportal anmelden",
        "description": "Mit E-Mail und Passwort rechts im Live-Browser einloggen und das digitale Postfach / Dokumente öffnen.",
    },
    {
        "index": 2,
        "id": "download",
        "title": "PDFs herunterladen (automatisch abgefangen)",
        "description": "Ziel-Unterordner wählen (Abrechnungen / Vertragsdokumente / Posteingang) und gewünschte PDFs im Portal anklicken. Jeder Download wird konfliktfrei gespeichert.",
    },
    {
        "index": 3,
        "id": "scan",
        "title": "Scan & Übernahme in Home-Office",
        "description": "Klicke auf „Jetzt scannen & übernehmen“ (oder „Browser schließen“), um alle neuen PDFs automatisch zu klassifizieren und in data/versicherungen/ aufzunehmen.",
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


class UniversaImportSession:
    """Manages one guided Playwright session for kundenportal.universa.de with CDP screencast."""

    def __init__(self, bridge: CoreBridge, project_root: Path) -> None:
        self._bridge = bridge
        self._project_root = project_root
        self._profile_dir = project_root / "scripts" / ".browser-profile-universa"

        self._status: str = "idle"
        self._step_index: int = -1
        self._instruction: str = (
            "Klicke auf „uniVersa-Portal öffnen“, um dich im Kundenportal anzumelden und PDFs direkt herunterzuladen."
        )
        self._external_window: bool = False
        self._target_category: str = ""  # "" (Posteingang/auto) | "abrechnung" | "vertragsdokument"
        self._current_url: str = UNIVERSA_START_URL
        self._page_title: str = ""
        self._downloaded_files: list[dict[str, str]] = []
        self._last_scan_result: dict[str, Any] | None = None
        self._error: str | None = None
        self._logs: list[dict[str, str]] = []

        self._playwright: Any = None
        self._context: Any = None
        self._page: Any = None
        self._cdp: Any = None
        self._clients: set[WebSocket] = set()
        self._last_frame_b64: str | None = None
        self._lock = asyncio.Lock()

    def get_state(self) -> dict[str, Any]:
        """Return a JSON-serializable snapshot of the current uniVersa import session."""
        active = self._status in ("starting", "browsing", "scanning")
        return {
            "status": self._status,
            "active": active,
            "browser_open": self._context is not None,
            "step_index": self._step_index,
            "steps": UNIVERSA_STEPS,
            "instruction": self._instruction,
            "external_window": self._external_window,
            "target_category": self._target_category,
            "current_url": self._current_url,
            "page_title": self._page_title,
            "downloaded_files": list(self._downloaded_files),
            "last_scan_result": self._last_scan_result,
            "error": self._error,
            "logs": self._logs[-100:],
            "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
        }

    def set_last_scan_result(self, result: dict[str, Any], message: str) -> None:
        """Record a manual scan or upload result in the session log."""
        self._last_scan_result = result
        self._log(message)
        asyncio.create_task(self._broadcast_state())

    async def set_target_category(self, target_category: str) -> dict[str, Any]:
        """Change target subfolder for upcoming portal downloads."""
        cleaned = (target_category or "").strip().lower()
        if cleaned not in ("", "abrechnung", "vertragsdokument"):
            cleaned = ""
        self._target_category = cleaned
        label = {"abrechnung": "Abrechnungen", "vertragsdokument": "Vertragsdokumente"}.get(cleaned, "Posteingang")
        self._log(f"Ziel-Unterordner für Portal-Downloads gesetzt auf: {label}")
        await self._broadcast_state()
        return self.get_state()

    async def start(self, *, external_window: bool = False, target_category: str = "") -> dict[str, Any]:
        """Launch Chromium and navigate to https://kundenportal.universa.de/login."""
        async with self._lock:
            if self._context is not None:
                raise RuntimeError("Eine uniVersa-Browser-Session läuft bereits.")

            self._external_window = external_window
            self._target_category = (target_category or "").strip().lower()
            self._status = "starting"
            self._step_index = 0
            self._error = None
            self._downloaded_files = []
            self._last_frame_b64 = None
            self._instruction = "Starte Browser und öffne https://kundenportal.universa.de/login …"
            self._log("uniVersa Portal-Session wird gestartet …")
            await self._broadcast_state()

            try:
                await self._launch_browser()
                self._status = "browsing"
                self._step_index = 1
                self._instruction = (
                    "Bitte rechts im uniVersa Kundenportal anmelden, das Postfach öffnen und PDFs anklicken. "
                    "Heruntergeladene PDFs werden automatisch gespeichert."
                )
                self._log("uniVersa Login-Seite geladen. Bereit für Anmeldung & Downloads.")
                await self._broadcast_state()
            except Exception as exc:
                logger.exception("uniVersa portal launch failed")
                self._status = "error"
                self._error = str(exc)
                self._instruction = f"Fehler beim Starten des Browsers: {exc}"
                self._log(f"FEHLER: {exc}")
                await self._close_browser()
                await self._broadcast_state()
            return self.get_state()

    async def scan_now(self) -> dict[str, Any]:
        """Trigger INS_SCAN for provider 'universa' and broadcast updated state."""
        prev = self._status
        self._status = "scanning"
        self._step_index = 3
        self._instruction = "Scanne uniVersa-Ordner und klassifiziere neue Dokumente …"
        await self._broadcast_state()
        try:
            cfg = self._bridge.get_ins_config("universa")
            Path(str(cfg["source_root"])).mkdir(parents=True, exist_ok=True)
            result = await asyncio.to_thread(self._bridge.scan_ins, provider="universa", dry_run=False)
            self._last_scan_result = result
            self._log(
                f"Scan abgeschlossen: {result.get('inserted', 0)} neu, "
                f"{result.get('updated', 0)} aktualisiert, {result.get('unchanged', 0)} unverändert."
            )
            self._status = "browsing" if self._context is not None else "done"
            self._instruction = (
                f"Scan abgeschlossen ({result.get('inserted', 0)} neue Dokumente übernommen). "
                + ("Du kannst weitere PDFs herunterladen oder den Browser schließen." if self._context else "Fertig.")
            )
        except Exception as exc:
            self._error = str(exc)
            self._status = prev if self._context is not None else "error"
            self._log(f"Scan-Fehler: {exc}")
        await self._broadcast_state()
        return self.get_state()

    async def close_and_scan(self) -> dict[str, Any]:
        """Close browser session cleanly and run a final scan if downloads occurred."""
        had_downloads = len(self._downloaded_files) > 0
        await self._close_browser()
        if had_downloads:
            return await self.scan_now()
        self._status = "idle"
        self._step_index = -1
        self._instruction = "uniVersa-Browser geschlossen."
        self._log("Browser-Session beendet.")
        await self._broadcast_state()
        return self.get_state()

    async def cancel(self) -> dict[str, Any]:
        """Abort session and close browser without scanning."""
        await self._close_browser()
        self._status = "idle"
        self._step_index = -1
        self._error = None
        self._instruction = "Session abgebrochen."
        self._log("Session durch Benutzer abgebrochen.")
        await self._broadcast_state()
        return self.get_state()

    async def shutdown(self) -> None:
        """Clean up Playwright browser on FastAPI shutdown."""
        await self._close_browser()

    async def register_ws(self, ws: WebSocket) -> None:
        """Attach a WebSocket client and send current state + latest screencast frame."""
        self._clients.add(ws)
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "state", "state": self.get_state()})
            if self._last_frame_b64:
                await ws.send_json({"type": "frame", "data": self._last_frame_b64})

    def unregister_ws(self, ws: WebSocket) -> None:
        """Detach a disconnected WebSocket client."""
        self._clients.discard(ws)

    async def handle_ws_input(self, msg: dict[str, Any]) -> None:
        """Forward mouse, keyboard, and navigation events from browser canvas to CDP."""
        if not self._cdp or not self._page:
            return
        msg_type = msg.get("type")
        try:
            if msg_type in ("mouse_down", "mouse_up", "mouse_move"):
                cdp_type = {"mouse_down": "mousePressed", "mouse_up": "mouseReleased", "mouse_move": "mouseMoved"}[msg_type]
                await self._cdp.send(
                    "Input.dispatchMouseEvent",
                    {
                        "type": cdp_type,
                        "x": float(msg.get("x", 0)),
                        "y": float(msg.get("y", 0)),
                        "button": msg.get("button", "left"),
                        "clickCount": int(msg.get("clickCount", 1)),
                    },
                )
            elif msg_type == "wheel":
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
            elif msg_type == "key_down":
                key = str(msg.get("key") or "")
                modifiers = (
                    (1 if msg.get("altKey") else 0)
                    | (2 if msg.get("ctrlKey") else 0)
                    | (4 if msg.get("metaKey") else 0)
                    | (8 if msg.get("shiftKey") else 0)
                )
                if len(key) == 1 and not (modifiers & (2 | 4)):
                    await self._cdp.send("Input.insertText", {"text": key})
                elif key in SPECIAL_KEY_CODES:
                    code_num = SPECIAL_KEY_CODES[key]
                    await self._cdp.send(
                        "Input.dispatchKeyEvent",
                        {
                            "type": "rawKeyDown",
                            "key": key,
                            "code": str(msg.get("code") or key),
                            "windowsVirtualKeyCode": code_num,
                            "modifiers": modifiers,
                        },
                    )
                    await self._cdp.send(
                        "Input.dispatchKeyEvent",
                        {"type": "keyUp", "key": key, "code": str(msg.get("code") or key), "windowsVirtualKeyCode": code_num},
                    )
            elif msg_type == "go_back":
                await self._page.go_back(wait_until="domcontentloaded", timeout=10000)
                await self._sync_url()
            elif msg_type == "reload":
                await self._page.reload(wait_until="domcontentloaded", timeout=15000)
                await self._sync_url()
        except Exception as exc:
            logger.debug("uniVersa input forward ignored: %s", exc)

    async def _launch_browser(self) -> None:
        """Start Playwright persistent Chromium context and CDP screencast."""
        from playwright.async_api import async_playwright

        self._profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        self._context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self._profile_dir),
            headless=not self._external_window,
            accept_downloads=True,
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            locale="de-DE",
            user_agent=DESKTOP_CHROME_USER_AGENT,
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
        self._page.on("download", lambda dl: asyncio.create_task(self._handle_download(dl)))
        self._page.on("framenavigated", lambda _f: asyncio.create_task(self._sync_url()))

        self._cdp = await self._context.new_cdp_session(self._page)
        self._cdp.on("Page.screencastFrame", lambda params: asyncio.create_task(self._on_screencast_frame(params)))
        await self._cdp.send(
            "Page.startScreencast",
            {"format": "jpeg", "quality": 75, "maxWidth": VIEWPORT_WIDTH, "maxHeight": VIEWPORT_HEIGHT, "everyNthFrame": 1},
        )
        await self._page.goto(UNIVERSA_START_URL, wait_until="domcontentloaded", timeout=30000)
        await self._sync_url()

    async def _handle_download(self, download: Any) -> None:
        """Capture any file downloaded in the uniVersa portal and save conflict-free."""
        try:
            suggested = download.suggested_filename or f"universa_{datetime.now().strftime('%Y-%m-%d_%H-%M-%S')}.pdf"
            tmp_path = await download.path()
            if not tmp_path:
                self._log(f"Download fehlgeschlagen: {suggested}")
                return
            raw_bytes = Path(tmp_path).read_bytes()
            saved = await asyncio.to_thread(
                self._bridge.save_insurance_file,
                provider="universa",
                target_category=self._target_category or None,
                filename=suggested,
                raw_bytes=raw_bytes,
            )
            self._step_index = 2
            self._downloaded_files.append({
                "filename": saved.name,
                "path": str(saved),
                "saved_at": datetime.now().strftime("%H:%M:%S"),
            })
            self._log(f"Heruntergeladen & gespeichert: {saved.parent.name}/{saved.name}")
            await self._broadcast_state()
        except Exception as exc:
            logger.exception("uniVersa download save failed")
            self._log(f"Download-Fehler: {exc}")
            await self._broadcast_state()

    async def _on_screencast_frame(self, params: dict[str, Any]) -> None:
        """Acknowledge CDP frame and broadcast JPEG data to WebSocket clients."""
        session_id = params.get("sessionId")
        data = params.get("data")
        if self._cdp and session_id is not None:
            with contextlib.suppress(Exception):
                await self._cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
        if data:
            self._last_frame_b64 = data
            await self._broadcast({"type": "frame", "data": data})

    async def _sync_url(self) -> None:
        """Refresh current URL and title from active Playwright page."""
        if not self._page:
            return
        with contextlib.suppress(Exception):
            self._current_url = self._page.url or UNIVERSA_START_URL
            self._page_title = await self._page.title()
            await self._broadcast_state()

    async def _close_browser(self) -> None:
        """Tear down CDP, Chromium context, and Playwright cleanly."""
        if self._cdp:
            with contextlib.suppress(Exception):
                await self._cdp.send("Page.stopScreencast")
            self._cdp = None
        if self._context:
            with contextlib.suppress(Exception):
                await self._context.close()
            self._context = None
        self._page = None
        if self._playwright:
            with contextlib.suppress(Exception):
                await self._playwright.stop()
            self._playwright = None
        self._last_frame_b64 = None

    def _log(self, text: str) -> None:
        """Append a timestamped log line."""
        self._logs.append({"time": datetime.now().strftime("%H:%M:%S"), "text": text})

    async def _broadcast_state(self) -> None:
        await self._broadcast({"type": "state", "state": self.get_state()})

    async def _broadcast(self, payload: dict[str, Any]) -> None:
        dead: list[WebSocket] = []
        for ws in list(self._clients):
            try:
                await ws.send_json(payload)
            except Exception:
                dead.append(ws)
        for ws in dead:
            self._clients.discard(ws)
