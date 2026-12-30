from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.user import User
from app.security.auth import get_current_user
from app.services.analytics import build_home_analytics, build_panel_analytics

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


@router.get("/home")
def get_home(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return build_home_analytics(db, user_id=current_user.id, month=month)


@router.get("/panel")
def get_panel(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return build_panel_analytics(db, user_id=current_user.id, month=month)
