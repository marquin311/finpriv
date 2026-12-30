from datetime import date

from fastapi import APIRouter, Depends, Query
from sqlalchemy.orm import Session

from app.database import get_db
from app.privacy.sanitizer import CleanCopyService, assert_clean_payload
from app.security.readonly_auth import verify_readonly_api_key

router = APIRouter(
    prefix="/readonly",
    tags=["readonly-clean-copy"],
    dependencies=[Depends(verify_readonly_api_key)],
)


@router.get("/health")
def readonly_health():
    return {"status": "ok", "mode": "readonly-clean-copy", "pii_exposed": False}


@router.get("/summary")
def readonly_summary(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    service = CleanCopyService(db)
    summary = service.get_monthly_summary(month).model_dump(mode="json")
    accounts = [a.model_dump(mode="json") for a in service.get_clean_accounts()]
    payload = {"clean_copy_verified": True, "summary": summary, "accounts": accounts}
    assert_clean_payload(payload, service.registry)
    return payload


@router.get("/transactions")
def readonly_transactions(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    category: str | None = None,
    limit: int = Query(default=100, ge=1, le=500),
    db: Session = Depends(get_db),
):
    service = CleanCopyService(db)
    items = [
        t.model_dump(mode="json")
        for t in service.get_clean_transactions(month=month, category_name=category, limit=limit)
    ]
    payload = {"clean_copy_verified": True, "count": len(items), "items": items}
    assert_clean_payload(payload, service.registry)
    return payload


@router.get("/budgets")
def readonly_budgets(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    service = CleanCopyService(db)
    items = [b.model_dump(mode="json") for b in service.get_clean_budgets(month)]
    payload = {"clean_copy_verified": True, "month": month, "items": items}
    assert_clean_payload(payload, service.registry)
    return payload


@router.get("/goals")
def readonly_goals(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    service = CleanCopyService(db)
    items = [g.model_dump(mode="json") for g in service.get_clean_goals(month)]
    payload = {"clean_copy_verified": True, "items": items}
    assert_clean_payload(payload, service.registry)
    return payload


@router.get("/debts")
def readonly_debts(db: Session = Depends(get_db)):
    service = CleanCopyService(db)
    items = [d.model_dump(mode="json") for d in service.get_clean_debts()]
    payload = {"clean_copy_verified": True, "items": items}
    assert_clean_payload(payload, service.registry)
    return payload


@router.get("/investments")
def readonly_investments(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    db: Session = Depends(get_db),
):
    service = CleanCopyService(db)
    summary = service.get_clean_investments_summary(month).model_dump(mode="json")
    items = [i.model_dump(mode="json") for i in service.get_clean_investments()]
    payload = {"clean_copy_verified": True, "month": month, "summary": summary, "items": items}
    assert_clean_payload(payload, service.registry)
    return payload


@router.get("/memory")
def readonly_memory(db: Session = Depends(get_db)):
    service = CleanCopyService(db)
    items = [m.model_dump(mode="json") for m in service.get_clean_memories()]
    payload = {"clean_copy_verified": True, "items": items}
    assert_clean_payload(payload, service.registry)
    return payload
