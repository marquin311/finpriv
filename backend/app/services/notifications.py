import json
import logging
from datetime import date, datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.ai import SyncLog
from app.models.finance import Account, Category, Transaction
from app.models.notifications import AlertLog, NotificationPreference, PushSubscription
from app.models.planning import Budget, Debt, Goal
from app.privacy.sanitizer import (
    _month_date_range,
    _shift_month,
    _to_float,
    build_alias_registry,
    scrub_pii_text,
)
from app.services.analytics import compute_goal_links_summary

logger = logging.getLogger("finpriv.notifications")


def _utcnow() -> datetime:
    return datetime.now(timezone.utc)


def is_push_configured() -> bool:
    return bool(settings.vapid_public_key.strip() and settings.vapid_private_key.strip())


def get_or_create_preferences(db: Session, user_id: int) -> NotificationPreference:
    pref = db.scalars(
        select(NotificationPreference).where(NotificationPreference.user_id == user_id)
    ).first()
    if pref is None:
        pref = NotificationPreference(
            user_id=user_id,
            enabled=True,
            show_amounts=False,
            bill_due_days_before=3,
            budget_warn_80=True,
            budget_over_100=True,
            pending_review_alert=True,
            daily_summary_enabled=True,
            daily_summary_hour=9,
        )
        db.add(pref)
        db.commit()
        db.refresh(pref)
    return pref


def _days_until_day_of_month(today: date, due_day: int) -> int:
    """Return non-negative days until the next occurrence of due_day (handles month wraparound)."""
    clamped = max(1, min(28, int(due_day)))
    try:
        candidate = today.replace(day=min(due_day, 31))
    except ValueError:
        candidate = today.replace(day=clamped)

    if candidate < today:
        next_month = _shift_month(today.strftime("%Y-%m"), 1)
        year_s, mon_s = next_month.split("-")
        try:
            candidate = date(int(year_s), int(mon_s), min(due_day, 31))
        except ValueError:
            candidate = date(int(year_s), int(mon_s), clamped)

    return (candidate - today).days


def send_web_push_to_user(
    db: Session,
    user_id: int,
    title: str,
    body: str,
    url: str = "/",
) -> int:
    """Send a Web Push notification to all active devices of a user via VAPID."""
    if not is_push_configured():
        return 0

    subs = list(
        db.scalars(
            select(PushSubscription).where(
                PushSubscription.user_id == user_id,
                PushSubscription.is_active.is_(True),
            )
        ).all()
    )
    if not subs:
        return 0

    try:
        from pywebpush import WebPushException, webpush
    except Exception:
        logger.warning("pywebpush not installed; skipping Web Push dispatch.")
        return 0

    payload = json.dumps(
        {
            "title": title,
            "body": body,
            "url": url,
            "icon": "/icons/icon-192.png",
        },
        ensure_ascii=False,
    )
    vapid_claims = {"sub": settings.vapid_subject or "mailto:admin@finpriv.local"}

    sent = 0
    for sub in subs:
        subscription_info = {
            "endpoint": sub.endpoint,
            "keys": {"p256dh": sub.p256dh, "auth": sub.auth},
        }
        try:
            webpush(
                subscription_info=subscription_info,
                data=payload,
                vapid_private_key=settings.vapid_private_key.strip(),
                vapid_claims=vapid_claims,
                timeout=10,
            )
            sub.last_used_at = _utcnow()
            sent += 1
        except WebPushException as exc:
            status_code = getattr(getattr(exc, "response", None), "status_code", None)
            if status_code in {404, 410}:
                sub.is_active = False
                logger.info("Deactivated expired push subscription id=%s (HTTP %s)", sub.id, status_code)
            else:
                logger.warning("Web Push failed for sub id=%s: %s", sub.id, exc)
        except Exception as exc:
            logger.warning("Unexpected Web Push error for sub id=%s: %s", sub.id, exc)

    db.commit()
    return sent


def evaluate_and_dispatch_alerts(
    db: Session,
    user_id: int,
    month: str | None = None,
    send_push: bool = True,
    today_override: date | None = None,
) -> dict:
    """Evaluate financial alerts for a user, deduplicate via alert_key, scrub PII, and dispatch Push."""
    today = today_override or date.today()
    ref_month = month or today.strftime("%Y-%m")
    pref = get_or_create_preferences(db, user_id)
    registry = build_alias_registry(db, user_id=user_id)

    existing_keys = set(
        db.scalars(select(AlertLog.alert_key).where(AlertLog.user_id == user_id)).all()
    )

    candidates: list[dict] = []

    def _add(
        alert_key: str,
        category: str,
        severity: str,
        title: str,
        body: str,
        target_page: str,
    ) -> None:
        if alert_key in existing_keys:
            return
        safe_title = scrub_pii_text(title, registry)[:160]
        safe_body = scrub_pii_text(body, registry)[:500]
        candidates.append(
            {
                "alert_key": alert_key,
                "category": category,
                "severity": severity,
                "title": safe_title,
                "body": safe_body,
                "target_page": target_page,
            }
        )

    # 1. Credit card bills due soon
    accounts = list(
        db.scalars(
            select(Account).where(Account.user_id == user_id, Account.is_active.is_(True))
        ).all()
    )
    acc_ids = [a.id for a in accounts]
    for acc in accounts:
        if acc.account_type == "credit_card" and acc.due_day:
            bill = abs(_to_float(acc.current_balance))
            if bill <= 0:
                continue
            days_left = _days_until_day_of_month(today, acc.due_day)
            if 0 <= days_left <= max(0, pref.bill_due_days_before):
                when_txt = "vence hoje" if days_left == 0 else f"vence em {days_left} dia(s)"
                if pref.show_amounts:
                    body = f"Fatura ({acc.clean_alias}) de R$ {bill:,.2f} {when_txt}."
                else:
                    body = f"Fatura do cartão ({acc.clean_alias}) {when_txt}. Abra o FinPriv para conferir."
                _add(
                    alert_key=f"card_due:{ref_month}:{acc.id}",
                    category="card_due",
                    severity="warning" if days_left > 0 else "danger",
                    title="Fatura do cartão próxima do vencimento",
                    body=body,
                    target_page="home",
                )

    # 2. Debts due in next 2 days
    debts = list(
        db.scalars(
            select(Debt).where(Debt.user_id == user_id, Debt.is_active.is_(True))
        ).all()
    )
    for d in debts:
        days_left = _days_until_day_of_month(today, d.due_day)
        if 0 <= days_left <= 2:
            when_txt = "vence hoje" if days_left == 0 else f"vence em {days_left} dia(s)"
            if pref.show_amounts:
                body = f"Parcela de compromisso ({d.clean_creditor_alias}) de R$ {_to_float(d.monthly_payment):,.2f} {when_txt}."
            else:
                body = f"Parcela de compromisso ({d.clean_creditor_alias}) {when_txt}. Abra o app para ver detalhes."
            _add(
                alert_key=f"debt_due:{ref_month}:{d.id}",
                category="debt_due",
                severity="warning",
                title="Parcela próxima do vencimento",
                body=body,
                target_page="home",
            )

    # 3. Budget thresholds (80% warning / 100% over)
    cats = {c.id: c for c in db.scalars(select(Category)).all()}
    budgets = list(
        db.scalars(
            select(Budget).where(Budget.user_id == user_id, Budget.month == ref_month)
        ).all()
    )
    ms, me = _month_date_range(ref_month)
    txs_month = (
        list(
            db.scalars(
                select(Transaction).where(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.date >= ms,
                    Transaction.date <= me,
                )
            ).all()
        )
        if acc_ids
        else []
    )
    spent_by_root: dict[int, float] = {}
    for t in txs_month:
        if t.type == "expense" and t.category_id and t.category_id in cats:
            c = cats[t.category_id]
            root_id = c.parent_id if c.parent_id else c.id
            spent_by_root[root_id] = spent_by_root.get(root_id, 0.0) + abs(_to_float(t.amount))

    for b in budgets:
        planned = _to_float(b.planned_amount)
        if planned <= 0:
            continue
        actual = spent_by_root.get(b.category_id, 0.0)
        pct = (actual / planned) * 100.0
        cat_name = cats[b.category_id].name if b.category_id in cats else "Categoria"

        if pct >= 100.0 and pref.budget_over_100:
            if pref.show_amounts:
                body = f"{cat_name} atingiu {pct:.0f}% do teto (R$ {actual:,.2f} de R$ {planned:,.2f})."
            else:
                body = f"A categoria {cat_name} ultrapassou o teto mensal ({pct:.0f}%)."
            _add(
                alert_key=f"budget_over:{ref_month}:{b.category_id}:100",
                category="budget_over",
                severity="danger",
                title=f"Orçamento excedido: {cat_name}",
                body=body,
                target_page="plan",
            )
        elif 80.0 <= pct < 100.0 and pref.budget_warn_80:
            if pref.show_amounts:
                body = f"{cat_name} atingiu {pct:.0f}% do teto (R$ {actual:,.2f} de R$ {planned:,.2f})."
            else:
                body = f"A categoria {cat_name} atingiu {pct:.0f}% do limite mensal planejado."
            _add(
                alert_key=f"budget_warn:{ref_month}:{b.category_id}:80",
                category="budget_warn",
                severity="warning",
                title=f"Atenção ao teto: {cat_name}",
                body=body,
                target_page="plan",
            )

    # 4. Pending review queue (>= 5 items)
    if pref.pending_review_alert and acc_ids:
        pending_count = len(
            list(
                db.scalars(
                    select(Transaction.id).where(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.needs_review.is_(True),
                    )
                ).all()
            )
        )
        if pending_count >= 5:
            _add(
                alert_key=f"pending_review:{ref_month}",
                category="pending_review",
                severity="info",
                title="Lançamentos pendentes de revisão",
                body=f"Você tem {pending_count} lançamento(s) aguardando revisão de categoria.",
                target_page="transactions",
            )

    # 5. Goal milestones (50%, 80%, 100%)
    goals = list(
        db.scalars(select(Goal).where(Goal.user_id == user_id, Goal.is_active.is_(True))).all()
    )
    if goals:
        links_summary = compute_goal_links_summary(db, user_id)
        for g in goals:
            target = _to_float(g.target_amount)
            if target <= 0:
                continue
            linked = links_summary["by_goal_total"].get(g.id, 0.0)
            if g.is_emergency_fund and linked == 0:
                effective = _to_float(g.current_amount) + links_summary["unearmarked_liquid"]
            else:
                effective = _to_float(g.current_amount) + linked
            pct = (effective / target) * 100.0
            milestone = 100 if pct >= 100 else (80 if pct >= 80 else (50 if pct >= 50 else 0))
            if milestone > 0:
                _add(
                    alert_key=f"goal_milestone:{g.id}:{milestone}",
                    category="goal_milestone",
                    severity="success",
                    title=f"Meta atingiu {milestone}%",
                    body=f"Parabéns! Uma meta financeira alcançou {milestone}% do objetivo planejado.",
                    target_page="goals",
                )

    # 6. Pluggy sync error today
    latest_sync = db.scalars(
        select(SyncLog).where(SyncLog.source == "pluggy").order_by(SyncLog.id.desc())
    ).first()
    if latest_sync and latest_sync.status == "error" and latest_sync.started_at.date() == today:
        _add(
            alert_key=f"pluggy_err:{today.isoformat()}",
            category="sync_error",
            severity="danger",
            title="Falha na sincronização bancária",
            body="Não foi possível sincronizar o Open Finance hoje. Abra Configurações para verificar.",
            target_page="home",
        )

    created_alerts: list[AlertLog] = []
    push_total = 0

    for item in candidates:
        log = AlertLog(
            user_id=user_id,
            alert_key=item["alert_key"],
            category=item["category"],
            severity=item["severity"],
            title=item["title"],
            body=item["body"],
            target_page=item["target_page"],
            is_read=False,
            push_sent=False,
        )
        db.add(log)
        db.flush()
        created_alerts.append(log)

    db.commit()

    if send_push and pref.enabled and is_push_configured() and created_alerts:
        for log in created_alerts:
            url = f"/?tab={log.target_page}" if log.target_page else "/"
            sent_count = send_web_push_to_user(db, user_id, title=log.title, body=log.body, url=url)
            if sent_count > 0:
                log.push_sent = True
                push_total += sent_count
        db.commit()

    return {
        "created": len(created_alerts),
        "push_sent": push_total,
        "alerts": [
            {
                "id": a.id,
                "category": a.category,
                "severity": a.severity,
                "title": a.title,
                "body": a.body,
                "target_page": a.target_page,
                "push_sent": a.push_sent,
            }
            for a in created_alerts
        ],
    }
