from datetime import date
from decimal import Decimal
from unittest.mock import MagicMock, patch

from sqlalchemy import select

from app.config import settings
from app.database import normalize_database_url
from app.models.finance import Account, Category, Transaction
from app.models.notifications import AlertLog, PushSubscription
from app.models.planning import Budget, Goal
from app.models.user import User
from app.privacy.sanitizer import build_alias_registry, assert_clean_payload
from app.services.notifications import evaluate_and_dispatch_alerts, send_web_push_to_user


def _login(client) -> None:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert resp.status_code == 200


def test_normalize_database_url_supabase_and_sqlite():
    assert normalize_database_url("sqlite:///./data/finance.db") == "sqlite:///./data/finance.db"
    assert (
        normalize_database_url("postgres://user:pass@aws-0-sa-east-1.pooler.supabase.com:5432/postgres")
        == "postgresql+psycopg://user:pass@aws-0-sa-east-1.pooler.supabase.com:5432/postgres?sslmode=require"
    )
    assert (
        normalize_database_url("postgresql://user:pass@db.example.com:5432/app?sslmode=verify-full")
        == "postgresql+psycopg://user:pass@db.example.com:5432/app?sslmode=verify-full"
    )
    assert (
        normalize_database_url("postgresql://user:pass@localhost:5432/finpriv")
        == "postgresql+psycopg://user:pass@localhost:5432/finpriv"
    )


def test_push_subscribe_and_default_discreet_preferences(client):
    _login(client)
    pref = client.get("/api/v1/notifications/preferences")
    assert pref.status_code == 200
    assert pref.json()["show_amounts"] is False
    assert pref.json()["enabled"] is True

    sub = client.post(
        "/api/v1/notifications/subscribe",
        json={
            "endpoint": "https://fcm.googleapis.com/fcm/send/test-endpoint-123",
            "keys": {"p256dh": "test_p256dh_key", "auth": "test_auth_key"},
            "device_label": "Celular Teste",
        },
    )
    assert sub.status_code == 200
    assert sub.json()["active_devices_count"] >= 1

    updated = client.put("/api/v1/notifications/preferences", json={"show_amounts": True, "bill_due_days_before": 5})
    assert updated.status_code == 200
    assert updated.json()["show_amounts"] is True
    assert updated.json()["bill_due_days_before"] == 5

    unsub = client.delete(
        "/api/v1/notifications/subscribe?endpoint=https://fcm.googleapis.com/fcm/send/test-endpoint-123"
    )
    assert unsub.status_code == 200
    assert unsub.json()["deactivated"] == 1


def test_evaluate_alerts_deduplicated_and_zero_pii(db_session):
    user = db_session.scalars(select(User)).first()
    assert user is not None

    today = date(2026, 12, 10)
    card = Account(
        user_id=user.id,
        name="Cartao Nubank Ultravioleta Joao",
        institution_name="Nubank",
        account_type="credit_card",
        current_balance=Decimal("-1500.00"),
        credit_limit=Decimal("5000.00"),
        due_day=12,
        clean_alias="Cartao_99",
        is_active=True,
    )
    db_session.add(card)
    db_session.flush()

    cat = db_session.scalars(select(Category).where(Category.type == "expense", Category.parent_id.is_(None))).first()
    assert cat is not None
    existing_b = db_session.scalars(
        select(Budget).where(Budget.user_id == user.id, Budget.month == "2026-12", Budget.category_id == cat.id)
    ).first()
    if existing_b:
        existing_b.planned_amount = Decimal("500.00")
    else:
        db_session.add(
            Budget(
                user_id=user.id,
                month="2026-12",
                category_id=cat.id,
                planned_amount=Decimal("500.00"),
            )
        )
    db_session.add(
        Transaction(
            account_id=card.id,
            date=date(2026, 12, 5),
            amount=Decimal("-450.00"),
            type="expense",
            description_raw="Pix enviado - Joao Carlos Mendes CPF 123.456.789-00",
            counterparty_name="Joao Carlos Mendes",
            counterparty_document="123.456.789-00",
            category_id=cat.id,
            categorization_source="manual",
            categorization_confidence=1.0,
            needs_review=False,
        )
    )
    db_session.add(
        Goal(
            user_id=user.id,
            name="Meta 60%",
            target_amount=Decimal("1000.00"),
            current_amount=Decimal("600.00"),
            is_emergency_fund=False,
            is_active=True,
        )
    )
    db_session.commit()

    res1 = evaluate_and_dispatch_alerts(
        db_session,
        user.id,
        month="2026-12",
        send_push=False,
        today_override=today,
    )
    assert res1["created"] >= 3  # card_due + budget_warn + goal_milestone

    # Verify zero PII in generated alerts
    registry = build_alias_registry(db_session, user_id=user.id)
    for alert in res1["alerts"]:
        assert_clean_payload(alert["title"], registry)
        assert_clean_payload(alert["body"], registry)

    # Second run must deduplicate (0 new alerts)
    res2 = evaluate_and_dispatch_alerts(
        db_session,
        user.id,
        month="2026-12",
        send_push=False,
        today_override=today,
    )
    assert res2["created"] == 0


def test_send_web_push_deactivates_410_endpoint(db_session, monkeypatch):
    user = db_session.scalars(select(User)).first()
    assert user is not None
    monkeypatch.setattr(settings, "vapid_public_key", "dummy_pub_key")
    monkeypatch.setattr(settings, "vapid_private_key", "dummy_priv_key")

    sub_ok = PushSubscription(
        user_id=user.id,
        endpoint="https://push.example.com/ok",
        p256dh="k1",
        auth="a1",
        device_label="OK",
        is_active=True,
    )
    sub_gone = PushSubscription(
        user_id=user.id,
        endpoint="https://push.example.com/gone",
        p256dh="k2",
        auth="a2",
        device_label="Gone",
        is_active=True,
    )
    db_session.add_all([sub_ok, sub_gone])
    db_session.commit()

    from pywebpush import WebPushException

    def fake_webpush(subscription_info, **_kwargs):
        if "gone" in subscription_info["endpoint"]:
            resp = MagicMock()
            resp.status_code = 410
            raise WebPushException("Gone", response=resp)
        return None

    with patch("pywebpush.webpush", side_effect=fake_webpush):
        sent = send_web_push_to_user(db_session, user.id, "FinPriv", "Teste discreto", "/?tab=home")

    assert sent == 1
    db_session.refresh(sub_gone)
    assert sub_gone.is_active is False


def test_cron_endpoint_protected_by_secret(client, monkeypatch):
    monkeypatch.setattr(settings, "cron_secret", "super-secret-cron-token")

    bad1 = client.post("/api/v1/notifications/cron/run")
    assert bad1.status_code == 403

    bad2 = client.post("/api/v1/notifications/cron/run", headers={"X-Cron-Secret": "wrong"})
    assert bad2.status_code == 403

    with patch("app.api.v1.notifications.run_daily_pluggy_sync"):
        ok = client.post("/api/v1/notifications/cron/run", headers={"X-Cron-Secret": "super-secret-cron-token"})
    assert ok.status_code == 200
    assert ok.json()["ok"] is True


def test_migration_table_order_matches_sqlalchemy_metadata():
    import importlib.util
    from pathlib import Path
    from app.database import Base
    import app.models  # noqa: F401

    script_path = Path(__file__).resolve().parent.parent / "scripts" / "migrate_sqlite_to_postgres.py"
    spec = importlib.util.spec_from_file_location("migrate_sqlite_to_postgres", script_path)
    assert spec and spec.loader
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)

    assert set(mod.TABLE_ORDER) == set(Base.metadata.tables.keys())
