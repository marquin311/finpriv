import hmac
from datetime import datetime, timezone

from fastapi import APIRouter, Depends, Header, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.notifications import AlertLog, NotificationPreference, PushSubscription
from app.models.user import User
from app.security.auth import get_current_user
from app.services.notifications import (
    evaluate_and_dispatch_alerts,
    get_or_create_preferences,
    is_push_configured,
    send_web_push_to_user,
)
from app.services.scheduler import run_daily_pluggy_sync

router = APIRouter(prefix="/notifications", tags=["notifications"])


class PushKeys(BaseModel):
    p256dh: str
    auth: str


class SubscribeRequest(BaseModel):
    endpoint: str = Field(min_length=10, max_length=1000)
    p256dh: str | None = None
    auth: str | None = None
    keys: PushKeys | None = None
    device_label: str = Field(default="Dispositivo", max_length=160)


class PreferencesUpdate(BaseModel):
    enabled: bool | None = None
    show_amounts: bool | None = None
    bill_due_days_before: int | None = Field(default=None, ge=0, le=14)
    budget_warn_80: bool | None = None
    budget_over_100: bool | None = None
    pending_review_alert: bool | None = None
    daily_summary_enabled: bool | None = None
    daily_summary_hour: int | None = Field(default=None, ge=0, le=23)


class MarkReadRequest(BaseModel):
    alert_id: int | None = None


def _serialize_pref(pref: NotificationPreference, active_devices: int) -> dict:
    return {
        "enabled": pref.enabled,
        "show_amounts": pref.show_amounts,
        "bill_due_days_before": pref.bill_due_days_before,
        "budget_warn_80": pref.budget_warn_80,
        "budget_over_100": pref.budget_over_100,
        "pending_review_alert": pref.pending_review_alert,
        "daily_summary_enabled": pref.daily_summary_enabled,
        "daily_summary_hour": pref.daily_summary_hour,
        "active_devices_count": active_devices,
        "push_configured": is_push_configured(),
    }


@router.get("/vapid-public-key")
def get_vapid_public_key(_: User = Depends(get_current_user)):
    return {
        "configured": is_push_configured(),
        "public_key": settings.vapid_public_key.strip(),
    }


@router.post("/subscribe")
def subscribe_push(
    payload: SubscribeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    p256dh = payload.p256dh or (payload.keys.p256dh if payload.keys else "")
    auth = payload.auth or (payload.keys.auth if payload.keys else "")
    if not p256dh or not auth:
        raise HTTPException(status_code=400, detail="Chaves Push (p256dh/auth) obrigatórias.")

    existing = db.scalars(
        select(PushSubscription).where(PushSubscription.endpoint == payload.endpoint.strip())
    ).first()
    if existing:
        existing.user_id = current_user.id
        existing.p256dh = p256dh
        existing.auth = auth
        existing.device_label = payload.device_label.strip() or "Dispositivo"
        existing.is_active = True
        existing.last_used_at = datetime.now(timezone.utc)
    else:
        db.add(
            PushSubscription(
                user_id=current_user.id,
                endpoint=payload.endpoint.strip(),
                p256dh=p256dh,
                auth=auth,
                device_label=payload.device_label.strip() or "Dispositivo",
                is_active=True,
            )
        )
    db.commit()
    active_count = len(
        list(
            db.scalars(
                select(PushSubscription.id).where(
                    PushSubscription.user_id == current_user.id,
                    PushSubscription.is_active.is_(True),
                )
            ).all()
        )
    )
    return {"ok": True, "active_devices_count": active_count}


@router.delete("/subscribe")
def unsubscribe_push(
    endpoint: str | None = Query(default=None),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(PushSubscription).where(
        PushSubscription.user_id == current_user.id,
        PushSubscription.is_active.is_(True),
    )
    if endpoint:
        stmt = stmt.where(PushSubscription.endpoint == endpoint.strip())
    rows = list(db.scalars(stmt).all())
    for row in rows:
        row.is_active = False
    db.commit()
    return {"ok": True, "deactivated": len(rows)}


@router.get("/preferences")
def get_preferences(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pref = get_or_create_preferences(db, current_user.id)
    active_devices = len(
        list(
            db.scalars(
                select(PushSubscription.id).where(
                    PushSubscription.user_id == current_user.id,
                    PushSubscription.is_active.is_(True),
                )
            ).all()
        )
    )
    return _serialize_pref(pref, active_devices)


@router.put("/preferences")
def update_preferences(
    payload: PreferencesUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pref = get_or_create_preferences(db, current_user.id)
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(pref, field, value)
    db.commit()
    db.refresh(pref)
    active_devices = len(
        list(
            db.scalars(
                select(PushSubscription.id).where(
                    PushSubscription.user_id == current_user.id,
                    PushSubscription.is_active.is_(True),
                )
            ).all()
        )
    )
    return _serialize_pref(pref, active_devices)


@router.get("/alerts")
def list_alerts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list(
        db.scalars(
            select(AlertLog)
            .where(AlertLog.user_id == current_user.id)
            .order_by(AlertLog.created_at.desc(), AlertLog.id.desc())
            .limit(30)
        ).all()
    )
    unread_count = len(
        list(
            db.scalars(
                select(AlertLog.id).where(
                    AlertLog.user_id == current_user.id,
                    AlertLog.is_read.is_(False),
                )
            ).all()
        )
    )
    return {
        "unread_count": unread_count,
        "items": [
            {
                "id": a.id,
                "category": a.category,
                "severity": a.severity,
                "title": a.title,
                "body": a.body,
                "target_page": a.target_page,
                "is_read": a.is_read,
                "push_sent": a.push_sent,
                "created_at": a.created_at.isoformat(),
            }
            for a in rows
        ],
    }


@router.post("/alerts/read")
def mark_alerts_read(
    payload: MarkReadRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    stmt = select(AlertLog).where(
        AlertLog.user_id == current_user.id,
        AlertLog.is_read.is_(False),
    )
    if payload.alert_id is not None:
        stmt = stmt.where(AlertLog.id == payload.alert_id)
    rows = list(db.scalars(stmt).all())
    for row in rows:
        row.is_read = True
    db.commit()
    return {"ok": True, "marked": len(rows)}


@router.post("/test")
def test_push_notification(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    sent = send_web_push_to_user(
        db,
        current_user.id,
        title="FinPriv — Notificação de teste",
        body="Alertas ativados com sucesso neste dispositivo (modo privacidade).",
        url="/?tab=home",
    )
    return {"ok": True, "sent": sent, "push_configured": is_push_configured()}


@router.post("/evaluate")
def evaluate_now(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return evaluate_and_dispatch_alerts(db, current_user.id, month=month, send_push=True)


@router.post("/cron/run")
def run_scheduled_cron(
    x_cron_secret: str | None = Header(default=None),
    db: Session = Depends(get_db),
):
    expected = settings.cron_secret.strip()
    if not expected or not x_cron_secret or not hmac.compare_digest(expected, x_cron_secret.strip()):
        raise HTTPException(status_code=403, detail="Acesso negado: X-Cron-Secret inválido.")

    run_daily_pluggy_sync()
    users = list(db.scalars(select(User).where(User.is_active.is_(True))).all())
    total_created = 0
    total_pushed = 0
    for u in users:
        res = evaluate_and_dispatch_alerts(db, u.id, send_push=True)
        total_created += res["created"]
        total_pushed += res["push_sent"]
    return {
        "ok": True,
        "users_checked": len(users),
        "alerts_created": total_created,
        "push_sent": total_pushed,
    }
