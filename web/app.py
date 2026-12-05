"""Unified FastAPI application for Home-Office (Banking + Aerzte/Documents)."""

from __future__ import annotations

from contextlib import asynccontextmanager
from pathlib import Path
from typing import Any

from fastapi import FastAPI, HTTPException
from fastapi.responses import HTMLResponse
from fastapi.staticfiles import StaticFiles

from web.core_bridge import PROJECT_ROOT, CoreBridge, CoreBridgeError
from web.routers.aerzte import create_aerzte_router
from web.routers.banking import create_banking_router
from web.sskm_session import SskmImportSession

STATIC_DIR = Path(__file__).resolve().parent / "static"


def create_app(home_dir: Path | None = None) -> FastAPI:
    """Create the unified Home-Office FastAPI app bound to `home_dir` (or HOME_OFFICE_HOME)."""
    bridge = CoreBridge(home_dir=home_dir)
    sskm_session = SskmImportSession(bridge=bridge, project_root=PROJECT_ROOT)

    @asynccontextmanager
    async def lifespan(_app: FastAPI):
        try:
            yield
        finally:
            await sskm_session.shutdown()

    app = FastAPI(
        title="Home-Office",
        version="0.2.0",
        description="Vereintes Web-Frontend für Home-Office (Banken, SSKM-Import & Ärzte/Dokumente).",
        lifespan=lifespan,
    )

    if STATIC_DIR.exists():
        app.mount("/static", StaticFiles(directory=str(STATIC_DIR)), name="static")

    @app.get("/", response_class=HTMLResponse)
    def index() -> HTMLResponse:
        index_file = STATIC_DIR / "index.html"
        if not index_file.exists():
            raise HTTPException(status_code=404, detail="Frontend nicht gefunden")
        return HTMLResponse(index_file.read_text(encoding="utf-8"))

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
                f"{counts.get('documents', 0)} Dokumente"
            )

        return {
            "state": overall,
            "message": msg,
            "validation": validation,
            "import_status": imp_status,
            "home_dir": str(bridge.home_dir),
        }

    app.include_router(create_banking_router(bridge, sskm_session))
    app.include_router(create_aerzte_router(bridge))
    return app


app = create_app()
