from decimal import Decimal

from fastapi.testclient import TestClient
import httpx
import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

import app.api.v1.integrations as integrations_module
from app.config import settings
from app.main import app as main_app
from app.models.ai import SyncLog
from app.models.finance import Transaction
from app.services.pluggy import PluggyService


def test_connect_token_requires_auth(client: TestClient):
    resp = client.post("/api/v1/pluggy/connect-token", json={"clientUserId": "user-test"})
    assert resp.status_code == 401


def test_connect_token_returns_503_when_unconfigured(auth_client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "pluggy_client_id", "")
    monkeypatch.setattr(settings, "pluggy_client_secret", "")
    monkeypatch.setattr(settings, "client_id", "")
    monkeypatch.setattr(settings, "client_secret", "")

    resp = auth_client.post("/api/v1/pluggy/connect-token", json={})
    assert resp.status_code == 503
    assert "PLUGGY_CLIENT_ID" in resp.json()["detail"]


def test_connect_token_success_keeps_secrets_server_side(auth_client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "pluggy_client_id", "secret-client-id")
    monkeypatch.setattr(settings, "pluggy_client_secret", "super-secret-value")
    monkeypatch.setattr(settings, "pluggy_webhook_url", "https://example.com/webhooks/pluggy")

    captured: dict = {}

    async def fake_authenticate(self):
        return "temp-server-api-key"

    class FakeResponse:
        def raise_for_status(self):
            return None

        def json(self):
            return {"accessToken": "mock-connect-token"}

    async def fake_post(self, url, headers=None, json=None, **kwargs):
        captured["url"] = url
        captured["headers"] = headers
        captured["json"] = json
        return FakeResponse()

    monkeypatch.setattr(PluggyService, "authenticate", fake_authenticate)
    monkeypatch.setattr(httpx.AsyncClient, "post", fake_post)

    # Without explicit clientUserId -> defaults to opaque user-<id>
    resp = auth_client.post("/api/v1/pluggy/connect-token", json={})
    assert resp.status_code == 200
    data = resp.json()
    assert data == {"accessToken": "mock-connect-token"}
    assert "secret-client-id" not in str(data)
    assert "super-secret-value" not in str(data)
    assert "temp-server-api-key" not in str(data)

    assert captured["url"] == "https://api.pluggy.ai/connect_token"
    assert captured["headers"]["X-API-KEY"] == "temp-server-api-key"
    assert captured["json"]["options"]["clientUserId"].startswith("user-")
    assert captured["json"]["options"]["avoidDuplicates"] is True
    assert captured["json"]["options"]["webhookUrl"] == "https://example.com/webhooks/pluggy"


def test_webhook_responds_immediately_and_schedules_background_task(
    client: TestClient, monkeypatch
):
    monkeypatch.setattr(settings, "pluggy_webhook_secret", "")
    received_payloads: list[dict] = []

    async def fake_bg(payload: dict):
        received_payloads.append(payload)

    monkeypatch.setattr(integrations_module, "process_pluggy_webhook_background", fake_bg)

    event = {"event": "item/updated", "eventId": "evt-123", "itemId": "item-abc"}
    resp = client.post("/api/v1/webhooks/pluggy", json=event)
    assert resp.status_code == 200
    assert resp.json() == {"received": True, "event": "item/updated", "eventId": "evt-123"}
    assert received_payloads == [event]


def test_webhook_rejects_invalid_signature(client: TestClient, monkeypatch):
    monkeypatch.setattr(settings, "pluggy_webhook_secret", "whsec_test_secret")
    resp = client.post(
        "/api/v1/webhooks/pluggy",
        headers={"X-Pluggy-Signature": "bad-signature"},
        json={"event": "item/updated", "eventId": "evt-999", "itemId": "item-xyz"},
    )
    assert resp.status_code == 401


@pytest.mark.asyncio
async def test_webhook_handles_item_error_and_logs_sync_error(db_session: Session):
    result = await PluggyService().handle_webhook(
        db_session,
        {
            "event": "item/error",
            "eventId": "evt-err",
            "itemId": "item-99",
            "error": {"code": "INVALID_CREDENTIALS"},
        },
    )
    assert result["status"] == "error_logged"
    log = db_session.scalars(
        select(SyncLog).where(SyncLog.source == "pluggy", SyncLog.status == "error").order_by(SyncLog.id.desc())
    ).first()
    assert log is not None
    assert "INVALID_CREDENTIALS" in (log.error_message or "")


@pytest.mark.asyncio
async def test_fetch_transactions_uses_v2_and_follows_next_cursor(monkeypatch):
    calls: list[dict] = []
    pages = [
        {
            "results": [{"id": "tx-1", "amount": -10.0}],
            "next": "?accountId=acc-1&after=cursor-2",
        },
        {
            "results": [{"id": "tx-2", "amount": 25.0}],
            "next": None,
        },
    ]

    class FakeResp:
        def __init__(self, payload: dict):
            self._payload = payload

        def raise_for_status(self):
            return None

        def json(self):
            return self._payload

    async def fake_get(self, url, params=None, headers=None, **kwargs):
        calls.append({"url": url, "params": params, "headers": headers})
        return FakeResp(pages[len(calls) - 1])

    monkeypatch.setattr(httpx.AsyncClient, "get", fake_get)

    results = await PluggyService().fetch_transactions("api-key-1", "acc-1", "2026-09-30")
    assert [r["id"] for r in results] == ["tx-1", "tx-2"]
    assert calls[0]["url"] == "https://api.pluggy.ai/v2/transactions"
    assert calls[0]["params"]["dateFrom"] == "2026-09-30"
    assert "from" not in calls[0]["params"]
    assert "pageSize" not in calls[0]["params"]
    assert calls[1]["url"] == "https://api.pluggy.ai/v2/transactions?accountId=acc-1&after=cursor-2"


@pytest.mark.asyncio
async def test_sync_item_handles_null_payment_data_and_owner(db_session: Session, monkeypatch):
    monkeypatch.setattr(settings, "pluggy_client_id", "test-id")
    monkeypatch.setattr(settings, "pluggy_client_secret", "test-secret")

    async def fake_auth(self):
        return "tok"

    async def fake_accounts(self, api_key, item_id):
        return [
            {
                "id": "pluggy-acc-null",
                "name": "Conta Sandbox",
                "owner": None,
                "type": "BANK",
                "balance": 1000.0,
            }
        ]

    async def fake_txs(self, api_key, account_id, from_date):
        return [
            {
                "id": "pluggy-tx-null-1",
                "date": "2026-12-20T12:00:00.000Z",
                "amount": 55.20,
                "type": "DEBIT",
                "description": "Padaria Teste",
                "paymentData": {"receiver": None},
                "creditCardMetadata": None,
            }
        ]

    monkeypatch.setattr(PluggyService, "authenticate", fake_auth)
    monkeypatch.setattr(PluggyService, "fetch_accounts", fake_accounts)
    monkeypatch.setattr(PluggyService, "fetch_transactions", fake_txs)

    result = await PluggyService().sync_item(db_session, "item-123")
    assert result["status"] == "success"
    assert result["imported"] == 1

    saved = db_session.scalars(
        select(Transaction).where(Transaction.external_id == "pluggy:pluggy-tx-null-1")
    ).first()
    assert saved is not None
    assert saved.amount == Decimal("-55.20")
    assert saved.type == "expense"


@pytest.mark.asyncio
async def test_discover_existing_items_recovers_item_id_from_account(
    db_session: Session, monkeypatch
):
    from app.models.finance import Account
    from app.models.investments import PluggyItem

    monkeypatch.setattr(settings, "pluggy_client_id", "test-id")
    monkeypatch.setattr(settings, "pluggy_client_secret", "test-secret")

    acc = Account(
        user_id=1,
        name="Conta Antiga",
        institution_name="Banco Teste",
        account_type="checking",
        external_id="pluggy:acc-uuid-recover-1",
        clean_alias="Banco_Z",
    )
    db_session.add(acc)
    db_session.commit()

    async def fake_auth(self):
        return "tok"

    async def fake_acc_by_id(self, api_key, account_id):
        assert account_id == "acc-uuid-recover-1"
        return {"id": account_id, "itemId": "recovered-item-999"}

    async def fake_item(self, api_key, item_id):
        return {"id": item_id, "connector": {"name": "Banco Recuperado"}}

    monkeypatch.setattr(PluggyService, "authenticate", fake_auth)
    monkeypatch.setattr(PluggyService, "fetch_account_by_id", fake_acc_by_id)
    monkeypatch.setattr(PluggyService, "fetch_item", fake_item)

    found = await PluggyService().discover_existing_items(db_session, user_id=1)
    assert found == ["recovered-item-999"]
    saved = db_session.scalars(
        select(PluggyItem).where(PluggyItem.item_id == "recovered-item-999")
    ).first()
    assert saved is not None
    assert saved.connector_name == "Banco Recuperado"


def test_connect_token_alias_route_on_main_app():
    paths = set(main_app.openapi()["paths"].keys())
    assert "/api/connect-token" in paths
    assert "/api/v1/pluggy/connect-token" in paths
    assert "/api/webhooks/pluggy" in paths
    assert "/api/v1/webhooks/pluggy" in paths
