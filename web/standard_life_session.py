"""Interactive My Standard Life Playwright session with live CDP screencast and automated contract extraction."""

from __future__ import annotations

import asyncio
import contextlib
import logging
import re
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from fastapi import WebSocket

from web.core_bridge import CoreBridge

logger = logging.getLogger(__name__)

STANDARD_LIFE_START_URL = "https://my.standardlife.de/slcontroller/login/page.login.xhtml"
VIEWPORT_WIDTH = 1280
VIEWPORT_HEIGHT = 820
DESKTOP_CHROME_USER_AGENT = (
    "Mozilla/5.0 (Windows NT 5.1; Win64; x64) "
    "AppleWebKit/537.36 (KHTML, like Gecko) "
    "Chrome/134.0.0.0 Safari/537.36"
)

TAB_CONTRACT_LINK = 'a[href="#slContentForm:contractTabView:contractTab"]'
TAB_CONTRACT_PANEL = '[id="slContentForm:contractTabView:contractTab"]'
TAB_VALUES_LINK = 'a[href="#slContentForm:contractTabView:illValuesTab"]'
TAB_VALUES_PANEL = '[id="slContentForm:contractTabView:illValuesTab"]'
TAB_HISTORY_LINK = 'a[href="#slContentForm:contractTabView:historyTab"]'
TAB_HISTORY_PANEL = '[id="slContentForm:contractTabView:historyTab"]'
LOGOUT_BUTTON = 'a[id="j_idt16:logoutButton"]'

STANDARD_LIFE_STEPS: list[dict[str, Any]] = [
    {
        "index": 0,
        "id": "open",
        "title": "My Standard Life öffnen",
        "description": "Startet Chromium mit persistentem Profil und öffnet die Login-Seite von My Standard Life.",
    },
    {
        "index": 1,
        "id": "login",
        "title": "Im Kundenportal anmelden",
        "description": "Rechts im Live-Browser mit Benutzername & Passwort einloggen, bis „My Standard Life - Vertrag“ sichtbar ist.",
    },
    {
        "index": 2,
        "id": "extract",
        "title": "Vertragsdaten, Werte & Historie auslesen",
        "description": "Klicke auf „Daten jetzt auslesen & speichern“, um Vertragsdaten, Vertragswerte, Prognosen und Historie automatisch zu übernehmen.",
    },
    {
        "index": 3,
        "id": "done",
        "title": "Abmelden & abschließen",
        "description": "Speichert den neuen Snapshot unter data/versicherungen/ und meldet die Portal-Session sauber ab.",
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


def _clean(text: str | None) -> str:
    return re.sub(r"\s+", " ", (text or "")).strip()


def _parse_eur(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"([0-9]{1,3}(?:\.[0-9]{3})*(?:,[0-9]{1,2})?)", text)
    if not m:
        return None
    return float(m.group(1).replace(".", "").replace(",", "."))


def _parse_percent(text: str | None) -> float | None:
    if not text:
        return None
    m = re.search(r"([0-9]+(?:,[0-9]+)?)\s*%", text)
    if not m:
        return None
    return float(m.group(1).replace(",", "."))


class StandardLifeImportSession:
    """Manages one guided Playwright session for my.standardlife.de with CDP screencast."""

    def __init__(self, bridge: CoreBridge, project_root: Path) -> None:
        self._bridge = bridge
        self._project_root = project_root
        self._profile_dir = project_root / "scripts" / ".browser-profile-standard-life"

        self._status: str = "idle"
        self._step_index: int = -1
        self._instruction: str = (
            "Klicke auf „Standard-Life-Portal öffnen“, um dich einzuloggen und Vertragsdaten, "
            "Vertragswerte, Prognosen und Historie auszulesen."
        )
        self._external_window: bool = False
        self._current_url: str = STANDARD_LIFE_START_URL
        self._page_title: str = ""
        self._last_snapshot: dict[str, Any] | None = None
        self._last_saved_path: str | None = None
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
        """Return a JSON-serializable snapshot of the current Standard Life import session."""
        active = self._status in ("starting", "browsing", "extracting")
        return {
            "status": self._status,
            "active": active,
            "browser_open": self._context is not None,
            "step_index": self._step_index,
            "steps": STANDARD_LIFE_STEPS,
            "instruction": self._instruction,
            "external_window": self._external_window,
            "current_url": self._current_url,
            "page_title": self._page_title,
            "last_snapshot": self._last_snapshot,
            "last_saved_path": self._last_saved_path,
            "error": self._error,
            "logs": self._logs[-100:],
            "viewport": {"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
        }

    async def start(self, *, external_window: bool = False) -> dict[str, Any]:
        """Launch Chromium and navigate to My Standard Life login."""
        async with self._lock:
            if self._context is not None:
                raise RuntimeError("Eine Standard-Life-Browser-Session läuft bereits.")

            self._external_window = external_window
            self._status = "starting"
            self._step_index = 0
            self._error = None
            self._last_frame_b64 = None
            self._instruction = f"Starte Browser und öffne {STANDARD_LIFE_START_URL} …"
            self._log("Standard-Life-Portal-Session wird gestartet …")
            await self._broadcast_state()

            try:
                await self._launch_browser()
                self._status = "browsing"
                self._step_index = 1
                self._instruction = (
                    "Bitte rechts im My Standard Life Portal anmelden. Sobald die Vertragsseite geladen ist, "
                    "klicke links auf „Daten jetzt auslesen & speichern“."
                )
                self._log("My Standard Life Login-Seite geladen. Bereit für Anmeldung.")
                await self._broadcast_state()
            except Exception as exc:
                logger.exception("Standard Life portal launch failed")
                self._status = "error"
                self._error = str(exc)
                self._instruction = f"Fehler beim Starten des Browsers: {exc}"
                self._log(f"FEHLER: {exc}")
                await self._close_browser()
                await self._broadcast_state()
            return self.get_state()

    async def extract_now(self) -> dict[str, Any]:
        """Extract Vertragsdaten, Vertragswerte, and Historie from the logged-in page and persist JSON."""
        if not self._page:
            raise RuntimeError("Es ist kein Standard-Life-Browser geöffnet.")

        self._status = "extracting"
        self._step_index = 2
        self._error = None
        self._instruction = "Lese Vertragsdaten, Vertragswerte, Prognosen und Historie aus …"
        self._log("Starte automatische Datenextraktion …")
        await self._broadcast_state()

        try:
            contract = await self._extract_contract_tab(self._page)
            self._log(f"Vertragsdaten ausgelesen (VertragsNr.: {contract.get('policy_number') or '–'}).")

            values = await self._extract_values_tab(self._page)
            self._log(
                f"Vertragswerte ausgelesen (Rückkaufswert: {values.get('surrender_value_text') or '–'})."
            )

            history = await self._extract_history_tab(self._page)
            self._log(f"Historie ausgelesen ({len(history)} Einträge).")

            snapshot = {
                "schema_version": 1,
                "provider": "standard-life",
                "captured_at": datetime.now(timezone.utc).isoformat(),
                "source_url": self._page.url or STANDARD_LIFE_START_URL,
                "contract": contract,
                "values": values,
                "history": history,
            }
            saved_path = await asyncio.to_thread(self._bridge.save_standard_life_snapshot, snapshot)
            self._last_snapshot = snapshot
            self._last_saved_path = str(saved_path)
            self._status = "browsing"
            self._step_index = 3
            self._instruction = (
                f"Daten erfolgreich gespeichert ({saved_path.name}). "
                "Du kannst den Browser jetzt über „Abmelden & schließen“ beenden."
            )
            self._log(f"Snapshot gespeichert: {saved_path}")
        except Exception as exc:
            logger.exception("Standard Life extraction failed")
            self._error = str(exc)
            self._status = "browsing" if self._context is not None else "error"
            self._instruction = (
                f"Extraktion fehlgeschlagen: {exc}. Bitte sicherstellen, dass du eingeloggt bist "
                "und die Vertragsseite sichtbar ist."
            )
            self._log(f"Extraktionsfehler: {exc}")

        await self._broadcast_state()
        return self.get_state()

    async def close_session(self, *, logout: bool = True) -> dict[str, Any]:
        """Optionally click Abmelden in the portal and close Chromium cleanly."""
        if logout and self._page:
            with contextlib.suppress(Exception):
                btn = self._page.locator(LOGOUT_BUTTON)
                if await btn.count() > 0 and await btn.first.is_visible():
                    await btn.first.click(timeout=4000)
                    await asyncio.sleep(1.0)
                    self._log("Im Standard-Life-Portal abgemeldet.")
        await self._close_browser()
        self._status = "done" if self._last_snapshot else "idle"
        self._step_index = 3 if self._last_snapshot else -1
        self._instruction = "Standard-Life-Browser geschlossen."
        self._log("Browser-Session beendet.")
        await self._broadcast_state()
        return self.get_state()

    async def cancel(self) -> dict[str, Any]:
        """Abort session and close browser."""
        await self._close_browser()
        self._status = "idle"
        self._step_index = -1
        self._error = None
        self._instruction = "Session abgebrochen."
        self._log("Session durch Benutzer abgebrochen.")
        await self._broadcast_state()
        return self.get_state()

    async def shutdown(self) -> None:
        await self._close_browser()

    async def register_ws(self, ws: WebSocket) -> None:
        self._clients.add(ws)
        with contextlib.suppress(Exception):
            await ws.send_json({"type": "state", "state": self.get_state()})
            if self._last_frame_b64:
                await ws.send_json({"type": "frame", "data": self._last_frame_b64})

    def unregister_ws(self, ws: WebSocket) -> None:
        self._clients.discard(ws)

    async def handle_ws_input(self, msg: dict[str, Any]) -> None:
        if not self._cdp or not self._page:
            return
        msg_type = msg.get("type")
        try:
            if msg_type in ("mouse_down", "mouse_up", "mouse_move"):
                cdp_type = {
                    "mouse_down": "mousePressed",
                    "mouse_up": "mouseReleased",
                    "mouse_move": "mouseMoved",
                }[msg_type]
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
                        {
                            "type": "keyUp",
                            "key": key,
                            "code": str(msg.get("code") or key),
                            "windowsVirtualKeyCode": code_num,
                        },
                    )
            elif msg_type == "go_back":
                await self._page.go_back(wait_until="domcontentloaded", timeout=10000)
                await self._sync_url()
            elif msg_type == "reload":
                await self._page.reload(wait_until="domcontentloaded", timeout=15000)
                await self._sync_url()
        except Exception as exc:
            logger.debug("Standard Life input forward ignored: %s", exc)

    async def _launch_browser(self) -> None:
        from playwright.async_api import async_playwright

        self._profile_dir.mkdir(parents=True, exist_ok=True)
        self._playwright = await async_playwright().start()
        self._context = await self._playwright.chromium.launch_persistent_context(
            user_data_dir=str(self._profile_dir),
            headless=not self._external_window,
            accept_downloads=True,
            viewport={"width": VIEWPORT_WIDTH, "height": VIEWPORT_HEIGHT},
            locale="de-DE",
            user_agent=DESKTOP_CHROME_USER_AGENT.replace("Windows NT 5.1", "Windows NT 10.0"),
            args=["--disable-blink-features=AutomationControlled"],
        )
        self._page = self._context.pages[0] if self._context.pages else await self._context.new_page()
        self._page.on("framenavigated", lambda _f: asyncio.create_task(self._sync_url()))

        self._cdp = await self._context.new_cdp_session(self._page)
        self._cdp.on("Page.screencastFrame", lambda params: asyncio.create_task(self._on_screencast_frame(params)))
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
        await self._page.goto(STANDARD_LIFE_START_URL, wait_until="domcontentloaded", timeout=30000)
        await self._sync_url()

    async def _extract_contract_tab(self, page: Any) -> dict[str, Any]:
        tab_link = page.locator(TAB_CONTRACT_LINK)
        if await tab_link.count() > 0:
            with contextlib.suppress(Exception):
                await tab_link.first.click(timeout=5000)
        panel = page.locator(TAB_CONTRACT_PANEL)
        await panel.wait_for(state="visible", timeout=15000)

        heading = _clean(await page.locator("#slContentForm h1").first.inner_text())
        m_nr = re.search(r"(\d{5,})", heading)
        policy_number = m_nr.group(1) if m_nr else None

        account_info = ""
        if await page.locator("#accountInfo .sld_header_info-content").count() > 0:
            account_info = _clean(await page.locator("#accountInfo .sld_header_info-content").first.inner_text())

        fields: dict[str, str] = {}
        rows = panel.locator(".ui-g").filter(has=page.locator("label"))
        for i in range(await rows.count()):
            row = rows.nth(i)
            cells = row.locator(".ui-panelgrid-cell")
            if await cells.count() < 2:
                continue
            label = _clean(await cells.nth(0).inner_text()).rstrip(":")
            value = _clean(await cells.nth(1).inner_text())
            if label:
                fields[label] = value

        return {
            "heading": heading,
            "policy_number": policy_number,
            "account_info": account_info,
            "fields": fields,
        }

    async def _extract_matrix_table(self, table: Any) -> list[dict[str, Any]]:
        rows = table.locator("tbody tr")
        if await rows.count() < 2:
            return []
        rate_cells = rows.nth(0).locator("td.value")
        val_cells = rows.nth(1).locator("td.value")
        count = min(await rate_cells.count(), await val_cells.count())
        scenarios: list[dict[str, Any]] = []
        for i in range(count):
            rate_text = _clean(await rate_cells.nth(i).inner_text())
            val_text = _clean(await val_cells.nth(i).inner_text())
            scenarios.append({
                "rate_label": rate_text,
                "rate_percent": _parse_percent(rate_text),
                "value_label": val_text,
                "value_eur": _parse_eur(val_text),
            })
        return scenarios

    async def _extract_values_tab(self, page: Any) -> dict[str, Any]:
        await page.locator(TAB_VALUES_LINK).first.click(timeout=10000)
        panel = page.locator(TAB_VALUES_PANEL)
        await panel.wait_for(state="visible", timeout=15000)
        await page.locator('[id="slContentForm:contractTabView:SURRENDER_VALUE"]').wait_for(
            state="visible", timeout=15000
        )

        surrender_text = _clean(
            await page.locator('[id="slContentForm:contractTabView:SURRENDER_VALUE"]').inner_text()
        )
        gmv_bod_text = _clean(await page.locator('[id="slContentForm:contractTabView:GMV_BOD"]').inner_text())
        gvm_sbd_text = _clean(await page.locator('[id="slContentForm:contractTabView:GVM_SBD"]').inner_text())

        p_loc = panel.locator("p")
        paragraphs = [_clean(await p_loc.nth(i).inner_text()) for i in range(await p_loc.count())]
        return_para = next((p for p in paragraphs if "rendite" in p.lower() and "p.a." in p.lower()), "")
        surrender_para = next((p for p in paragraphs if "rückkaufswert" in p.lower()), "")
        as_of_match = re.search(r"Zum\s+(\d{2}\.\d{2}\.\d{4})", surrender_para)
        period_match = re.search(
            r"Zeitraum\s+(\d{2}\.\d{2}\.\d{4})\s+bis\s+(\d{2}\.\d{2}\.\d{4})", return_para
        )

        tables = panel.locator("table.matrix")
        t_count = await tables.count()
        maturity_scenarios = await self._extract_matrix_table(tables.nth(0)) if t_count >= 1 else []
        call_date_scenarios = await self._extract_matrix_table(tables.nth(1)) if t_count >= 2 else []

        return {
            "as_of_date": as_of_match.group(1) if as_of_match else None,
            "surrender_value_eur": _parse_eur(surrender_text),
            "surrender_value_text": surrender_text,
            "avg_annual_return_percent": _parse_percent(return_para),
            "avg_annual_return_period": (
                {"from": period_match.group(1), "to": period_match.group(2)} if period_match else None
            ),
            "guaranteed_maturity_value_eur": _parse_eur(gmv_bod_text),
            "guaranteed_maturity_value_text": gmv_bod_text,
            "guaranteed_call_date_value_eur": _parse_eur(gvm_sbd_text),
            "guaranteed_call_date_value_text": gvm_sbd_text,
            "illustrative_maturity": maturity_scenarios,
            "illustrative_call_date": call_date_scenarios,
        }

    async def _extract_history_tab(self, page: Any) -> list[dict[str, str]]:
        await page.locator(TAB_HISTORY_LINK).first.click(timeout=10000)
        panel = page.locator(TAB_HISTORY_PANEL)
        await panel.wait_for(state="visible", timeout=15000)

        tbody = page.locator('tbody[id="slContentForm:contractTabView:contractsDatatable_data"]')
        await tbody.wait_for(state="visible", timeout=15000)
        rows = tbody.locator("tr[data-ri]")

        entries: list[dict[str, str]] = []
        for i in range(await rows.count()):
            cells = rows.nth(i).locator('td[role="gridcell"]')
            if await cells.count() < 2:
                continue
            entries.append({
                "effective_date": _clean(await cells.nth(0).inner_text()),
                "reason": _clean(await cells.nth(1).inner_text()),
            })
        return entries

    async def _on_screencast_frame(self, params: dict[str, Any]) -> None:
        session_id = params.get("sessionId")
        data = params.get("data")
        if self._cdp and session_id is not None:
            with contextlib.suppress(Exception):
                await self._cdp.send("Page.screencastFrameAck", {"sessionId": session_id})
        if data:
            self._last_frame_b64 = data
            await self._broadcast({"type": "frame", "data": data})

    async def _sync_url(self) -> None:
        if not self._page:
            return
        with contextlib.suppress(Exception):
            self._current_url = self._page.url or STANDARD_LIFE_START_URL
            self._page_title = await self._page.title()
            await self._broadcast_state()

    async def _close_browser(self) -> None:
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
