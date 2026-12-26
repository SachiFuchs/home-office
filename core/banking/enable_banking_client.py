"""Enable Banking PSD2 / Open-Banking REST client (RS256 JWT) for SSKM & DKB."""

from __future__ import annotations

import json
import logging
import os
import secrets
import tempfile
import time
import urllib.error
import urllib.parse
import urllib.request
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from core.constants import (
    BANKING_SUBDIR,
    DKB_PSD2_CONFIG_FILENAME,
    ENABLE_BANKING_CONFIG_FILENAME,
    ENABLE_BANKING_DEFAULT_PEM_FILENAME,
    SCHEMA_VERSION,
)

logger = logging.getLogger(__name__)

ENABLE_BANKING_API_BASE = "https://api.enablebanking.com"
DEFAULT_REDIRECT_URL = "https://127.0.0.1:8004/api/import/dkb/psd2/callback"
DEFAULT_ASPSP_COUNTRY = "DE"
DEFAULT_CONSENT_DAYS = 179
HTTP_TIMEOUT_SECONDS = 30.0

BANK_ASPSP_DEFAULTS: dict[str, dict[str, Any]] = {
    "sskm": {
        "label": "SSKM",
        "aspsp_name": "Stadtsparkasse München",
        "aspsp_country": DEFAULT_ASPSP_COUNTRY,
        "match_keywords": ("stadtsparkasse münchen", "stadtsparkasse muenchen", "sskm"),
    },
    "dkb": {
        "label": "DKB",
        "aspsp_name": "DKB",
        "aspsp_country": DEFAULT_ASPSP_COUNTRY,
        "match_keywords": ("dkb", "deutsche kreditbank"),
    },
    "paypal": {
        "label": "PayPal",
        "aspsp_name": "PayPal",
        "aspsp_country": DEFAULT_ASPSP_COUNTRY,
        "match_keywords": ("paypal",),
    },
}


class EnableBankingError(Exception):
    """Raised when Enable Banking configuration, auth or API calls fail."""


class EnableBankingClient:
    """Manages Enable Banking PSD2 configuration, OAuth consent and transaction fetches."""

    def __init__(
        self,
        home_dir: Path,
        *,
        bank_id: str = "sskm",
        api_base: str = ENABLE_BANKING_API_BASE,
        request_fn: Any | None = None,
    ) -> None:
        normalized = bank_id.strip().lower()
        if normalized not in BANK_ASPSP_DEFAULTS:
            raise EnableBankingError(f"Unbekannte PSD2-Bank: {bank_id!r}")
        self._home_dir = home_dir
        self._bank_id = normalized
        self._bank_meta = BANK_ASPSP_DEFAULTS[normalized]
        self._api_base = api_base.rstrip("/")
        self._request_fn = request_fn

    @property
    def bank_id(self) -> str:
        return self._bank_id

    @property
    def bank_label(self) -> str:
        return str(self._bank_meta["label"])

    @property
    def banking_dir(self) -> Path:
        return self._home_dir / BANKING_SUBDIR

    @property
    def config_path(self) -> Path:
        return self.banking_dir / ENABLE_BANKING_CONFIG_FILENAME

    @property
    def legacy_dkb_config_path(self) -> Path:
        return self.banking_dir / DKB_PSD2_CONFIG_FILENAME

    @property
    def default_pem_path(self) -> Path:
        return self.banking_dir / ENABLE_BANKING_DEFAULT_PEM_FILENAME

    def _default_bank_section(self, bank_id: str) -> dict[str, Any]:
        meta = BANK_ASPSP_DEFAULTS[bank_id]
        return {
            "aspsp_name": meta["aspsp_name"],
            "aspsp_country": meta["aspsp_country"],
            "session_id": None,
            "valid_until": None,
            "accounts": [],
            "pending_state": None,
        }

    def load_store(self) -> dict[str, Any]:
        """Load the full Enable Banking store (shared app credentials + per-bank sessions)."""
        default_store: dict[str, Any] = {
            "schema_version": SCHEMA_VERSION,
            "provider": "enable_banking",
            "application_id": "",
            "private_key_path": str(BANKING_SUBDIR / ENABLE_BANKING_DEFAULT_PEM_FILENAME),
            "redirect_url": DEFAULT_REDIRECT_URL,
            "banks": {
                bid: self._default_bank_section(bid) for bid in BANK_ASPSP_DEFAULTS
            },
        }
        source_path = (
            self.config_path
            if self.config_path.exists()
            else (self.legacy_dkb_config_path if self.legacy_dkb_config_path.exists() else None)
        )
        if source_path is None:
            return default_store

        try:
            raw = json.loads(source_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            logger.warning("Konnte %s nicht lesen: %s", source_path, exc)
            return default_store
        if not isinstance(raw, dict):
            return default_store

        merged = dict(default_store)
        for key in ("application_id", "private_key_path", "redirect_url"):
            if key in raw and raw[key] is not None:
                merged[key] = raw[key]

        banks: dict[str, dict[str, Any]] = {}
        raw_banks = raw.get("banks") if isinstance(raw.get("banks"), dict) else {}
        for bid in BANK_ASPSP_DEFAULTS:
            section = self._default_bank_section(bid)
            existing_section = raw_banks.get(bid)
            if isinstance(existing_section, dict):
                section.update(existing_section)
            elif bid == "dkb" and not raw_banks:
                # Legacy flat dkb_psd2.json migration
                for field in (
                    "aspsp_name",
                    "aspsp_country",
                    "session_id",
                    "valid_until",
                    "accounts",
                    "pending_state",
                ):
                    if field in raw:
                        section[field] = raw[field]
            if not isinstance(section.get("accounts"), list):
                section["accounts"] = []
            banks[bid] = section
        merged["banks"] = banks
        return merged

    def save_store(self, store: dict[str, Any]) -> dict[str, Any]:
        """Atomically persist the Enable Banking store to data/banken/enable_banking.json."""
        self.banking_dir.mkdir(parents=True, exist_ok=True)
        payload = dict(store)
        payload["schema_version"] = SCHEMA_VERSION
        payload["provider"] = "enable_banking"
        content = json.dumps(payload, indent=2, ensure_ascii=False) + "\n"
        fd, tmp_name = tempfile.mkstemp(
            dir=str(self.banking_dir), prefix=".enable_banking_", suffix=".tmp"
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as fh:
                fh.write(content)
            os.replace(tmp_name, self.config_path)
        except Exception:
            if os.path.exists(tmp_name):
                os.unlink(tmp_name)
            raise
        return payload

    def load_config(self) -> dict[str, Any]:
        """Return merged flat config view (shared credentials + active bank section)."""
        store = self.load_store()
        bank_cfg = store["banks"][self._bank_id]
        return {
            "schema_version": SCHEMA_VERSION,
            "provider": "enable_banking",
            "bank_id": self._bank_id,
            "application_id": store.get("application_id") or "",
            "private_key_path": store.get("private_key_path")
            or str(BANKING_SUBDIR / ENABLE_BANKING_DEFAULT_PEM_FILENAME),
            "redirect_url": store.get("redirect_url") or DEFAULT_REDIRECT_URL,
            "aspsp_name": bank_cfg.get("aspsp_name") or self._bank_meta["aspsp_name"],
            "aspsp_country": bank_cfg.get("aspsp_country") or self._bank_meta["aspsp_country"],
            "session_id": bank_cfg.get("session_id"),
            "valid_until": bank_cfg.get("valid_until"),
            "accounts": list(bank_cfg.get("accounts") or []),
            "pending_state": bank_cfg.get("pending_state"),
        }

    def save_config(self, config: dict[str, Any]) -> dict[str, Any]:
        """Persist a flat bank config view back into the shared Enable Banking store."""
        store = self.load_store()
        for key in ("application_id", "private_key_path", "redirect_url"):
            if key in config:
                store[key] = config[key]
        bank_section = dict(store["banks"][self._bank_id])
        for key in (
            "aspsp_name",
            "aspsp_country",
            "session_id",
            "valid_until",
            "accounts",
            "pending_state",
        ):
            if key in config:
                bank_section[key] = config[key]
        store["banks"][self._bank_id] = bank_section
        self.save_store(store)
        return self.load_config()

    def update_config(
        self,
        *,
        application_id: str | None = None,
        private_key_path: str | None = None,
        private_key_pem: str | None = None,
        aspsp_name: str | None = None,
        aspsp_country: str | None = None,
        redirect_url: str | None = None,
    ) -> dict[str, Any]:
        """Update stored Enable Banking credentials/settings and optionally save uploaded PEM."""
        cfg = self.load_config()
        if application_id is not None:
            cfg["application_id"] = application_id.strip()
        if aspsp_name is not None and aspsp_name.strip():
            cfg["aspsp_name"] = aspsp_name.strip()
        if aspsp_country is not None and aspsp_country.strip():
            cfg["aspsp_country"] = aspsp_country.strip().upper()
        if redirect_url is not None and redirect_url.strip():
            cfg["redirect_url"] = redirect_url.strip()

        if private_key_pem is not None and private_key_pem.strip():
            pem_text = private_key_pem.strip()
            if "PRIVATE KEY" not in pem_text:
                raise EnableBankingError(
                    "Ungültiger Private Key: Erwartet eine PEM-Datei mit 'PRIVATE KEY'-Block."
                )
            self.banking_dir.mkdir(parents=True, exist_ok=True)
            self.default_pem_path.write_text(pem_text + "\n", encoding="utf-8")
            cfg["private_key_path"] = str(BANKING_SUBDIR / ENABLE_BANKING_DEFAULT_PEM_FILENAME)
        elif private_key_path is not None and private_key_path.strip():
            cfg["private_key_path"] = private_key_path.strip()

        self.save_config(cfg)
        return self.get_status()

    def resolve_private_key_path(self, cfg: dict[str, Any] | None = None) -> Path:
        """Resolve configured private key path relative to home_dir if not absolute."""
        active = cfg if cfg is not None else self.load_config()
        raw_path = str(active.get("private_key_path") or "").strip()
        if not raw_path:
            return self.default_pem_path
        candidate = Path(raw_path).expanduser()
        if not candidate.is_absolute():
            candidate = self._home_dir / candidate
        return candidate.resolve()

    def get_status(self) -> dict[str, Any]:
        """Return a safe, UI-ready snapshot of Enable Banking PSD2 status for this bank."""
        cfg = self.load_config()
        app_id = str(cfg.get("application_id") or "").strip()
        pem_path = self.resolve_private_key_path(cfg)
        has_pem = pem_path.is_file()
        configured = bool(app_id and has_pem)

        session_id = cfg.get("session_id")
        valid_until = cfg.get("valid_until")
        accounts = cfg.get("accounts") or []
        expired = self._is_expired(valid_until)
        connected = bool(configured and session_id and accounts and not expired)

        return {
            "provider": "enable_banking",
            "bank_id": self._bank_id,
            "bank_label": self.bank_label,
            "configured": configured,
            "has_application_id": bool(app_id),
            "has_private_key": has_pem,
            "application_id": app_id,
            "private_key_path": str(cfg.get("private_key_path") or ""),
            "aspsp_name": str(cfg.get("aspsp_name") or self._bank_meta["aspsp_name"]),
            "aspsp_country": str(cfg.get("aspsp_country") or DEFAULT_ASPSP_COUNTRY),
            "redirect_url": str(cfg.get("redirect_url") or DEFAULT_REDIRECT_URL),
            "connected": connected,
            "consent_expired": expired if session_id else False,
            "session_id": session_id,
            "valid_until": valid_until,
            "accounts": accounts,
            "account_count": len(accounts),
        }

    def _is_expired(self, valid_until: str | None) -> bool:
        if not valid_until:
            return False
        try:
            text = str(valid_until).strip().replace("Z", "+00:00")
            parsed = datetime.fromisoformat(text)
            if parsed.tzinfo is None:
                parsed = parsed.replace(tzinfo=UTC)
            return datetime.now(UTC) >= parsed.astimezone(UTC)
        except ValueError:
            return False

    def build_jwt(self, cfg: dict[str, Any] | None = None, *, ttl_seconds: int = 3600) -> str:
        """Create an RS256-signed Bearer JWT for Enable Banking API requests."""
        try:
            import jwt
        except ImportError as exc:
            raise EnableBankingError(
                "PyJWT[crypto] ist nicht installiert. Bitte `pip install \"PyJWT[crypto]>=2.9\"` ausführen."
            ) from exc

        active = cfg if cfg is not None else self.load_config()
        app_id = str(active.get("application_id") or "").strip()
        if not app_id:
            raise EnableBankingError(
                "Enable Banking Application ID fehlt. Bitte zuerst in den PSD2-Einstellungen eintragen."
            )
        pem_path = self.resolve_private_key_path(active)
        if not pem_path.is_file():
            raise EnableBankingError(
                f"Enable Banking Private Key (.pem) nicht gefunden unter: {pem_path}"
            )
        private_key = pem_path.read_bytes()
        now = int(time.time())
        payload = {
            "iss": "enablebanking.com",
            "aud": "api.enablebanking.com",
            "iat": now,
            "exp": now + ttl_seconds,
        }
        try:
            token = jwt.encode(
                payload,
                private_key,
                algorithm="RS256",
                headers={"kid": app_id},
            )
        except Exception as exc:
            raise EnableBankingError(f"JWT-Signierung mit Private Key fehlgeschlagen: {exc}") from exc
        return str(token)

    def _api_request(
        self,
        method: str,
        path: str,
        *,
        query: dict[str, str] | None = None,
        body: dict[str, Any] | None = None,
        cfg: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """Execute an authenticated JSON request against Enable Banking."""
        url = f"{self._api_base}{path}"
        if query:
            filtered = {k: v for k, v in query.items() if v is not None and v != ""}
            if filtered:
                url = f"{url}?{urllib.parse.urlencode(filtered)}"

        token = self.build_jwt(cfg)
        headers = {
            "Authorization": f"Bearer {token}",
            "Accept": "application/json",
            "User-Agent": "Home-Office-Banking/0.2",
        }
        data_bytes: bytes | None = None
        if body is not None:
            headers["Content-Type"] = "application/json"
            data_bytes = json.dumps(body, ensure_ascii=False).encode("utf-8")

        if self._request_fn is not None:
            return self._request_fn(method, url, headers, body)

        req = urllib.request.Request(url, data=data_bytes, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=HTTP_TIMEOUT_SECONDS) as resp:
                raw = resp.read().decode("utf-8")
                return json.loads(raw) if raw.strip() else {}
        except urllib.error.HTTPError as exc:
            detail = ""
            try:
                err_body = exc.read().decode("utf-8", errors="replace").strip()
                if err_body:
                    try:
                        parsed = json.loads(err_body)
                        detail = str(
                            parsed.get("message")
                            or parsed.get("detail")
                            or parsed.get("error")
                            or err_body
                        )
                    except json.JSONDecodeError:
                        detail = err_body
            except Exception:  # noqa: BLE001
                detail = str(exc.reason)
            raise EnableBankingError(
                f"Enable Banking API Fehler (HTTP {exc.code}): {detail or exc.reason}"
            ) from exc
        except urllib.error.URLError as exc:
            raise EnableBankingError(
                f"Verbindung zu Enable Banking fehlgeschlagen: {exc.reason}"
            ) from exc

    def list_aspsps(self, country: str = DEFAULT_ASPSP_COUNTRY) -> list[dict[str, Any]]:
        """List available banks (ASPSPs) for a given ISO country code."""
        resp = self._api_request("GET", "/aspsps", query={"country": country.upper()})
        aspsps = resp.get("aspsps")
        return aspsps if isinstance(aspsps, list) else []

    def resolve_aspsp_name(self, cfg: dict[str, Any]) -> str:
        """Resolve exact ASPSP name for the configured bank from Enable Banking if available."""
        configured_name = str(cfg.get("aspsp_name") or self._bank_meta["aspsp_name"]).strip()
        country = str(cfg.get("aspsp_country") or DEFAULT_ASPSP_COUNTRY).strip().upper()
        try:
            aspsps = self.list_aspsps(country)
        except EnableBankingError:
            return configured_name

        names = [str(item.get("name") or "").strip() for item in aspsps if isinstance(item, dict)]
        for name in names:
            if name.lower() == configured_name.lower():
                return name
        keywords: tuple[str, ...] = tuple(self._bank_meta["match_keywords"])
        for name in names:
            lower = name.lower()
            if any(kw in lower for kw in keywords):
                return name
        return configured_name

    def resolve_dkb_aspsp_name(self, cfg: dict[str, Any]) -> str:
        """Backwards-compatible alias for resolve_aspsp_name."""
        return self.resolve_aspsp_name(cfg)

    def start_auth(self, *, consent_days: int = DEFAULT_CONSENT_DAYS) -> dict[str, Any]:
        """Initiate Enable Banking PSU authorization and return the redirect URL."""
        cfg = self.load_config()
        aspsp_name = self.resolve_aspsp_name(cfg)
        aspsp_country = str(cfg.get("aspsp_country") or DEFAULT_ASPSP_COUNTRY).upper()
        redirect_url = str(cfg.get("redirect_url") or DEFAULT_REDIRECT_URL).strip()
        state = secrets.token_urlsafe(24)
        valid_until = (datetime.now(UTC) + timedelta(days=consent_days)).replace(
            microsecond=0
        ).isoformat()

        body = {
            "access": {
                "balances": True,
                "transactions": True,
                "valid_until": valid_until,
            },
            "aspsp": {
                "name": aspsp_name,
                "country": aspsp_country,
            },
            "psu_type": "personal",
            "redirect_url": redirect_url,
            "state": state,
        }
        resp = self._api_request("POST", "/auth", body=body, cfg=cfg)
        auth_url = str(resp.get("url") or "").strip()
        if not auth_url:
            raise EnableBankingError("Enable Banking /auth hat keine Weiterleitungs-URL geliefert.")

        cfg["aspsp_name"] = aspsp_name
        cfg["pending_state"] = state
        self.save_config(cfg)
        return {
            "bank_id": self._bank_id,
            "auth_url": auth_url,
            "state": state,
            "aspsp_name": aspsp_name,
            "valid_until": valid_until,
        }

    def complete_auth_from_url(self, callback_input: str) -> dict[str, Any]:
        """Parse a pasted redirect URL (or raw authorization code) and finish auth."""
        text = (callback_input or "").strip()
        if not text:
            raise EnableBankingError(
                "Bitte die vollständige Weiterleitungs-URL (mit ?code=...) oder den Code einfügen."
            )
        code = text
        state: str | None = None
        if "://" in text or "?" in text or "code=" in text:
            parsed = urllib.parse.urlparse(text)
            query_str = parsed.query if parsed.query else text.lstrip("?")
            params = urllib.parse.parse_qs(query_str)
            err = (params.get("error") or [""])[0].strip()
            if err:
                err_desc = (params.get("error_description") or [err])[0].strip()
                raise EnableBankingError(f"Bank-Freigabe abgebrochen: {err_desc}")
            code = (params.get("code") or [""])[0].strip()
            state_val = (params.get("state") or [""])[0].strip()
            state = state_val or None
            if not code:
                raise EnableBankingError(
                    "In der eingefügten URL wurde kein 'code='-Parameter gefunden."
                )
        return self.complete_auth(code=code, state=state)

    def complete_auth(self, *, code: str, state: str | None = None) -> dict[str, Any]:
        """Exchange the OAuth callback code for an active Enable Banking session."""
        cleaned_code = code.strip()
        if not cleaned_code:
            raise EnableBankingError("Callback enthält keinen Autorisierungs-Code.")

        cfg = self.load_config()
        expected_state = cfg.get("pending_state")
        if expected_state and state and state != expected_state:
            raise EnableBankingError(
                "Ungültiger OAuth-State im Callback – bitte Verbindung neu starten."
            )

        resp = self._api_request("POST", "/sessions", body={"code": cleaned_code}, cfg=cfg)
        session_id = str(resp.get("session_id") or "").strip()
        if not session_id:
            raise EnableBankingError("Enable Banking /sessions hat keine session_id zurückgegeben.")

        raw_accounts = resp.get("accounts") or []
        normalized_accounts: list[dict[str, Any]] = []
        for item in raw_accounts:
            if not isinstance(item, dict):
                continue
            uid = str(item.get("uid") or item.get("account_uid") or item.get("id") or "").strip()
            if not uid:
                continue
            acc_id_obj = item.get("account_id") if isinstance(item.get("account_id"), dict) else {}
            other_obj = (
                acc_id_obj.get("other") if isinstance(acc_id_obj.get("other"), dict) else {}
            )
            iban = str(acc_id_obj.get("iban") or item.get("iban") or "").replace(" ", "").upper()
            account_number = str(
                other_obj.get("identification")
                or item.get("identification")
                or ""
            ).strip()
            name = str(
                item.get("name")
                or item.get("product")
                or item.get("details")
                or f"{self.bank_label} Konto"
            ).strip()
            currency = str(item.get("currency") or "EUR").strip().upper()
            normalized_accounts.append(
                {
                    "uid": uid,
                    "iban": iban,
                    "account_number": account_number,
                    "name": name,
                    "currency": currency,
                }
            )

        access_obj = resp.get("access") if isinstance(resp.get("access"), dict) else {}
        valid_until = access_obj.get("valid_until") or resp.get("valid_until")

        cfg["session_id"] = session_id
        cfg["valid_until"] = valid_until
        cfg["accounts"] = normalized_accounts
        cfg["pending_state"] = None
        self.save_config(cfg)
        if not normalized_accounts:
            raise EnableBankingError(
                f"{self.bank_label}-Session wurde autorisiert, aber Enable Banking hat 0 Konten "
                "zurückgegeben. Prüfe im Enable-Banking-Portal unter 'Linked accounts', ob das "
                "Konto dort für deine App freigeschaltet ist (Restricted Mode)."
            )
        return self.get_status()

    def fetch_account_transactions(
        self,
        account_uid: str,
        *,
        date_from: str | None = None,
        date_to: str | None = None,
        cfg: dict[str, Any] | None = None,
    ) -> list[dict[str, Any]]:
        """Fetch all paginated transactions for a linked Enable Banking account UID."""
        all_txns: list[dict[str, Any]] = []
        continuation_key: str | None = None
        seen_keys: set[str] = set()

        for _ in range(100):
            query: dict[str, str] = {}
            if date_from:
                query["date_from"] = date_from
            if date_to:
                query["date_to"] = date_to
            if continuation_key:
                query["continuation_key"] = continuation_key

            resp = self._api_request(
                "GET",
                f"/accounts/{urllib.parse.quote(account_uid, safe='')}/transactions",
                query=query,
                cfg=cfg,
            )
            page_txns = resp.get("transactions")
            if isinstance(page_txns, list):
                all_txns.extend(t for t in page_txns if isinstance(t, dict))

            next_key = resp.get("continuation_key") or resp.get("continuationKey")
            if not next_key or str(next_key) in seen_keys:
                break
            continuation_key = str(next_key)
            seen_keys.add(continuation_key)

        return all_txns
