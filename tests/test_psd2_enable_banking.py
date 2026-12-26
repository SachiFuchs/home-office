"""Tests for Enable Banking PSD2 client, ETL pipeline and banking router endpoints."""

from __future__ import annotations

from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from core.banking.dkb_psd2_etl import SskmPsd2Etl
from core.banking.enable_banking_client import EnableBankingClient, EnableBankingError
from web.app import create_app


def _generate_rsa_pem() -> tuple[str, Any]:
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    pem_bytes = private_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    )
    return pem_bytes.decode("utf-8"), private_key.public_key()


def test_enable_banking_config_jwt_and_shared_credentials(tmp_path: Path) -> None:
    pem_text, public_key = _generate_rsa_pem()
    sskm_client = EnableBankingClient(tmp_path, bank_id="sskm")

    initial = sskm_client.get_status()
    assert initial["configured"] is False
    assert initial["connected"] is False
    assert initial["bank_id"] == "sskm"
    assert initial["aspsp_name"] == "Stadtsparkasse München"

    updated = sskm_client.update_config(
        application_id="2d04d855-a743-4028-9ff3-42660286afb2",
        private_key_pem=pem_text,
        redirect_url="https://127.0.0.1:8004/api/import/dkb/psd2/callback",
    )
    assert updated["configured"] is True
    assert updated["has_private_key"] is True
    assert "PRIVATE KEY" not in str(updated)

    # Shared app credentials are immediately visible to DKB client too
    dkb_client = EnableBankingClient(tmp_path, bank_id="dkb")
    dkb_status = dkb_client.get_status()
    assert dkb_status["configured"] is True
    assert dkb_status["application_id"] == "2d04d855-a743-4028-9ff3-42660286afb2"
    assert dkb_status["aspsp_name"] == "DKB"

    # Verify RS256 JWT signature and claims
    token = sskm_client.build_jwt()
    header = jwt.get_unverified_header(token)
    assert header["alg"] == "RS256"
    assert header["kid"] == "2d04d855-a743-4028-9ff3-42660286afb2"
    decoded = jwt.decode(
        token,
        public_key,
        algorithms=["RS256"],
        audience="api.enablebanking.com",
        issuer="enablebanking.com",
    )
    assert decoded["iss"] == "enablebanking.com"


def test_enable_banking_auth_flow_and_sskm_etl_idempotency(tmp_path: Path) -> None:
    pem_text, _ = _generate_rsa_pem()
    calls: list[tuple[str, str, dict[str, Any] | None]] = []

    def fake_request(
        method: str, url: str, headers: dict[str, str], body: dict[str, Any] | None
    ) -> dict[str, Any]:
        assert headers["Authorization"].startswith("Bearer ")
        calls.append((method, url, body))
        if "/aspsps" in url:
            return {
                "aspsps": [
                    {"name": "DKB", "country": "DE"},
                    {"name": "Stadtsparkasse München", "country": "DE"},
                ]
            }
        if url.endswith("/auth"):
            assert body is not None
            assert body["aspsp"]["name"] == "Stadtsparkasse München"
            return {"url": "https://tilisy.enablebanking.com/auth/test-flow"}
        if url.endswith("/sessions"):
            assert body == {"code": "auth-code-123"}
            return {
                "session_id": "sess-sskm-1",
                "access": {"valid_until": "2099-01-01T00:00:00+00:00"},
                "accounts": [
                    {
                        "uid": "acc-uid-1",
                        "account_id": {"iban": "DE89 7015 0000 0000 1234 56"},
                        "name": "Girokonto SSKM",
                        "currency": "EUR",
                    }
                ],
            }
        if "/accounts/acc-uid-1/transactions" in url:
            return {
                "transactions": [
                    {
                        "entry_reference": "ref-001",
                        "booking_date": "2026-12-10",
                        "value_date": "2026-12-10",
                        "transaction_amount": {"amount": "42.50", "currency": "EUR"},
                        "credit_debit_indicator": "DBIT",
                        "status": "BOOK",
                        "creditor": {"name": "REWE Markt"},
                        "creditor_account": {"iban": "DE11111111111111111111"},
                        "remittance_information": ["Einkauf", "Filiale 12"],
                    },
                    {
                        "entry_reference": "ref-002",
                        "booking_date": "2026-12-11",
                        "value_date": "2026-12-11",
                        "transaction_amount": {"amount": "1500.00", "currency": "EUR"},
                        "credit_debit_indicator": "CRDT",
                        "status": "BOOK",
                        "debtor": {"name": "Arbeitgeber GmbH"},
                        "remittance_information": ["Gehalt Dezember"],
                    },
                    {
                        "entry_reference": "ref-003",
                        "booking_date": "2026-12-12",
                        "transaction_amount": {"amount": "19.99", "currency": "EUR"},
                        "credit_debit_indicator": "DBIT",
                        "status": "PDNG",
                        "creditor": {"name": "Streaming Abo"},
                    },
                ]
            }
        raise AssertionError(f"Unexpected API call: {method} {url}")

    client = EnableBankingClient(tmp_path, bank_id="sskm", request_fn=fake_request)
    client.update_config(application_id="app-123", private_key_pem=pem_text)

    auth = client.start_auth()
    assert auth["auth_url"] == "https://tilisy.enablebanking.com/auth/test-flow"
    assert auth["aspsp_name"] == "Stadtsparkasse München"

    # Reject wrong state
    with pytest.raises(EnableBankingError, match="State"):
        client.complete_auth_from_url(
            "https://127.0.0.1:8004/api/import/dkb/psd2/callback?code=auth-code-123&state=wrong"
        )

    # Complete with pasted HTTPS redirect URL
    status = client.complete_auth_from_url(
        f"https://127.0.0.1:8004/api/import/dkb/psd2/callback?code=auth-code-123&state={auth['state']}"
    )
    assert status["connected"] is True
    assert status["account_count"] == 1
    assert status["accounts"][0]["iban"] == "DE89701500000000123456"

    # First ETL run (skip pending)
    etl = SskmPsd2Etl(tmp_path, client=client)
    res1 = etl.run(date_from="2026-12-01", include_pending=False)
    assert res1["ok"] is True
    assert res1["source"] == "sskm"
    assert res1["inserted"] == 2
    assert res1["skipped_pending"] == 1
    assert res1["skipped_duplicate"] == 0

    # Verify stored amounts (DBIT negative, CRDT positive)
    stored = etl._transaction_store.load()
    amounts = sorted(t["amount"] for t in stored)
    assert amounts == [-42.5, 1500.0]

    # Second ETL run must be idempotent
    res2 = etl.run(date_from="2026-12-01", include_pending=False)
    assert res2["inserted"] == 0
    assert res2["skipped_duplicate"] == 2
    assert res2["skipped_pending"] == 1


def test_psd2_router_endpoints(tmp_path: Path) -> None:
    pem_text, _ = _generate_rsa_pem()
    client = TestClient(create_app(home_dir=tmp_path))

    r_status = client.get("/api/import/sskm/psd2/status")
    assert r_status.status_code == 200
    assert r_status.json()["configured"] is False
    assert r_status.json()["bank_id"] == "sskm"

    r_bad = client.get("/api/import/unknown/psd2/status")
    assert r_bad.status_code == 404

    r_pp = client.get("/api/import/paypal/psd2/status")
    assert r_pp.status_code == 200
    assert r_pp.json()["bank_id"] == "paypal"
    assert r_pp.json()["aspsp_name"] == "PayPal"

    r_cfg = client.put(
        "/api/import/sskm/psd2/config",
        json={
            "application_id": "2d04d855-a743-4028-9ff3-42660286afb2",
            "private_key_pem": pem_text,
            "redirect_url": "https://127.0.0.1:8004/api/import/dkb/psd2/callback",
        },
    )
    assert r_cfg.status_code == 200
    body = r_cfg.json()
    assert body["configured"] is True
    assert body["has_private_key"] is True
    assert "PRIVATE KEY" not in r_cfg.text
