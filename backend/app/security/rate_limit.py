from datetime import datetime, timedelta, timezone

from fastapi import HTTPException, status
from sqlalchemy import delete, or_, select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.user import LoginAttempt


def _as_utc(dt: datetime) -> datetime:
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(timezone.utc)


def check_login_rate_limit(db: Session, identifier: str, ip_address: str) -> None:
    now = datetime.now(timezone.utc)
    window_start = now - timedelta(minutes=settings.login_lockout_minutes)

    stmt = (
        select(LoginAttempt)
        .where(
            LoginAttempt.success.is_(False),
            LoginAttempt.attempted_at >= window_start,
            or_(
                LoginAttempt.identifier == identifier.lower().strip(),
                LoginAttempt.ip_address == ip_address,
            ),
        )
        .order_by(LoginAttempt.attempted_at.asc())
    )
    failures = list(db.scalars(stmt).all())

    if len(failures) >= settings.login_max_attempts:
        oldest_relevant = _as_utc(failures[-settings.login_max_attempts].attempted_at)
        unlock_at = oldest_relevant + timedelta(minutes=settings.login_lockout_minutes)
        retry_after = max(1, int((unlock_at - now).total_seconds()))
        minutes = max(1, (retry_after + 59) // 60)
        raise HTTPException(
            status_code=status.HTTP_429_TOO_MANY_REQUESTS,
            detail=f"Muitas tentativas de login falhas. Aguarde {minutes} minuto(s) e tente novamente.",
            headers={"Retry-After": str(retry_after)},
        )


def record_login_attempt(db: Session, identifier: str, ip_address: str, success: bool) -> None:
    norm_id = identifier.lower().strip()
    if success:
        db.execute(
            delete(LoginAttempt).where(
                LoginAttempt.success.is_(False),
                or_(
                    LoginAttempt.identifier == norm_id,
                    LoginAttempt.ip_address == ip_address,
                ),
            )
        )
    db.add(
        LoginAttempt(
            identifier=norm_id,
            ip_address=ip_address,
            success=success,
            attempted_at=datetime.now(timezone.utc),
        )
    )
    db.commit()
