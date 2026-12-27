"""Unified FastAPI application for Home-Office (Banking + Aerzte/Documents)."""

from __future__ import annotations

import re
from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, HTMLResponse
from fastapi.staticfiles import StaticFiles
from starlette.types import Scope

from web.ai_suggester import AiDocumentSuggester
from web.core_bridge import PROJECT_ROOT, CoreBridge, CoreBridgeError
from web.dkb_session import DkbImportSession
from web.routers.adac import create_adac_router
from web.routers.aerzte import create_aerzte_router
from web.routers.arbeit import create_arbeit_router
from web.routers.banking import create_banking_router
from web.routers.dienstleister import create_dienstleister_router
from web.routers.huk import create_huk_router
from web.routers.index_client import create_index_client_router
from web.routers.ing import create_ing_router
from web.routers.versicherungen import create_versicherungen_router
from web.routers.volksbank import create_volksbank_router
from web.sskm_session import SskmImportSession
from web.standard_life_session import StandardLifeImportSession
from web.universa_session import UniversaImportSession

STATIC_DIR = Path(__file__).resolve().parent / "static"
_STATIC_REF_RE = re.compile(r'(["\'])/static/([^"\'?]+)\1')


class NoCacheStaticFiles(StaticFiles):
    """Serve static assets with Cache-Control: no-cache so browser updates take effect immediately."""

    async def get_response(self, path: str, scope: Scope):
        response = await super().get_response(path, scope)
        response.headers["Cache-Control"] = "no-cache"
        return response


def _render_index_html(index_file: Path) -> str:
    html = index_file.read_text(encoding="utf-8")

    def _add_version(match: re.Match[str]) -> str:
        quote, rel_path = match.group(1), match.group(2)
        asset = STATIC_DIR / rel_path
        if asset.is_file():
            version = asset.stat().st_mtime_ns
            return f"{quote}/static/{rel_path}?v={version}{quote}"
        return match.group(0)

    return _STATIC_REF_RE.sub(_add_version, html)


def create_app(home_dir: Path | None = None) -> FastAPI:
    """Create the unified Home-Office FastAPI app bound to `home_dir` (or HOME_OFFICE_HOME)."""
    bridge = CoreBridge(home_dir=home_dir)
    sskm_session = SskmImportSession(bridge=bridge, project_root=PROJECT_ROOT)
    dkb_session = DkbImportSession(bridge=bridge, project_root=PROJECT_ROOT)
    universa_session = UniversaImportSession(bridge=bridge, project_root=PROJECT_ROOT)
    standard_life_session = StandardLifeImportSession(bridge=bridge, project_root=PROJECT_ROOT)
    ai_suggester = AiDocumentSuggester()

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await sskm_session.shutdown()
            await dkb_session.shutdown()
            await universa_session.shutdown()
            await standard_life_session.shutdown()

    app = FastAPI(
        title="Home-Office",
        version="0.3.0",
        description="Vereintes Web-Frontend für Home-Office (Banken, Versicherungen, Import & Ärzte/Dokumente).",
        lifespan=lifespan,
    )

    if STATIC_DIR.exists():
        app.mount("/static", NoCacheStaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/favicon.ico", include_in_schema=False)
    def favicon() -> FileResponse:
        favicon_file = STATIC_DIR / "favicon.ico"
        if not favicon_file.is_file():
            raise HTTPException(status_code=404, detail="Favicon nicht gefunden")
        return FileResponse(
            favicon_file,
            media_type="image/x-icon",
            headers={"Cache-Control": "no-cache"},
        )

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Frontend nicht gefunden")
        return HTMLResponse(
            _render_index_html(index_file),
            headers={"Cache-Control": "no-store"},
        )

    @app.get("/api/status")
    def get_status() -> dict[str, Any]:
        try:
            validation = bridge.validate()
        except CoreBridgeError as exc:
            return {
                "state": "error",
                "message": str(exc),
                "validation": None,
                "import_status": sskm_session.get_state()["status"],
            }

        imp_state = sskm_session.get_state()
        imp_status = imp_state["status"]
        if imp_status == "error":
            overall = "error"
            msg = imp_state.get("error") or "Fehler beim SSKM-Import"
        elif imp_status in ("waiting_login", "waiting_tan"):
            overall = "waiting"
            msg = imp_state.get("instruction") or "Wartet auf Benutzereingabe"
        elif imp_status in ("starting", "navigating", "exporting", "importing"):
            overall = "working"
            msg = imp_state.get("instruction") or "Import läuft …"
        elif not validation.get("ok", True):
            overall = "error"
            err_count = len(validation.get("errors", []))
            msg = f"Validierungsfehler in den Daten ({err_count})"
        else:
            counts = validation.get("counts", {})
            overall = "ready"
            msg = (
                f"Bereit · {counts.get('accounts', 0)} Konto(en) · "
                f"{counts.get('transactions', 0)} Buchungen · "
                f"{counts.get('documents', 0)} Ärzte-Dok. · "
                f"{counts.get('insurance_documents', 0)} Versicherungs-Dok. · "
                f"{counts.get('index_inbox', 0)} Scan-Eingang"
            )

        return {
            "state": overall,
            "message": msg,
            "validation": validation,
            "import_status": imp_status,
            "dkb_import_status": dkb_session.get_state()["status"],
            "universa_import_status": universa_session.get_state()["status"],
            "standard_life_import_status": standard_life_session.get_state()["status"],
            "home_dir": str(bridge.home_dir),
        }

    app.include_router(create_banking_router(bridge, sskm_session, dkb_session))
    app.include_router(create_ing_router(bridge))
    app.include_router(create_volksbank_router(bridge))
    app.include_router(create_adac_router(bridge))
    app.include_router(create_aerzte_router(bridge))
    app.include_router(create_versicherungen_router(bridge, universa_session, standard_life_session))
    app.include_router(create_huk_router(bridge))
    app.include_router(create_dienstleister_router(bridge))
    app.include_router(create_arbeit_router(bridge))
    app.include_router(create_index_client_router(bridge, ai_suggester))
    return app


app = create_app()
