import csv
import io
import json
from datetime import date

from fastapi import APIRouter, Depends
from fastapi.responses import JSONResponse, Response
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.ai import AiMemory
from app.models.finance import Account, CategorizationRule, Category, Transaction
from app.models.investments import Investment, InvestmentYield
from app.models.planning import Budget, Debt, Goal
from app.models.user import User
from app.privacy.sanitizer import _to_float
from app.security.auth import get_current_user

router = APIRouter(prefix="/settings", tags=["settings"])

SEED_ACCOUNT_NAMES = {
    "Conta Corrente Nubank",
    "Conta Itaú Personnalité",
    "Cartão Ultravioleta",
    "Cartão Itaú Black",
}


@router.post("/cleanup-seed")
def cleanup_seed_data(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    """Safely remove ONLY fictional seed records, preserving all Pluggy and manual data."""
    tx_res = db.execute(
        delete(Transaction).where(Transaction.external_id.like("seed:%"))
    )
    removed_tx = tx_res.rowcount or 0

    removed_accounts = 0
    accounts = list(
        db.scalars(select(Account).where(Account.user_id == current_user.id)).all()
    )
    for acc in accounts:
        if acc.external_id and acc.external_id.startswith("pluggy:"):
            continue
        if acc.name in SEED_ACCOUNT_NAMES:
            remaining_tx = db.scalars(
                select(Transaction.id).where(Transaction.account_id == acc.id).limit(1)
            ).first()
            if remaining_tx is None:
                db.delete(acc)
                removed_accounts += 1

    db.commit()
    return {
        "ok": True,
        "removed_seed_transactions": removed_tx,
        "removed_seed_accounts": removed_accounts,
    }


@router.get("/export/json")
def export_backup_json(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    accounts = list(db.scalars(select(Account).where(Account.user_id == current_user.id)).all())
    acc_ids = [a.id for a in accounts]
    txs = (
        list(db.scalars(select(Transaction).where(Transaction.account_id.in_(acc_ids)).order_by(Transaction.date.desc())).all())
        if acc_ids
        else []
    )
    investments = list(db.scalars(select(Investment).where(Investment.user_id == current_user.id)).all())
    yields = list(db.scalars(select(InvestmentYield).where(InvestmentYield.user_id == current_user.id)).all())
    debts = list(db.scalars(select(Debt).where(Debt.user_id == current_user.id)).all())
    goals = list(db.scalars(select(Goal).where(Goal.user_id == current_user.id)).all())
    budgets = list(db.scalars(select(Budget).where(Budget.user_id == current_user.id)).all())
    rules = list(db.scalars(select(CategorizationRule)).all())
    memories = list(db.scalars(select(AiMemory)).all())

    payload = {
        "exported_at": date.today().isoformat(),
        "accounts": [
            {
                "id": a.id,
                "name": a.name,
                "institution_name": a.institution_name,
                "account_type": a.account_type,
                "current_balance": _to_float(a.current_balance),
                "credit_limit": _to_float(a.credit_limit),
                "external_id": a.external_id,
            }
            for a in accounts
        ],
        "transactions": [
            {
                "id": t.id,
                "account_id": t.account_id,
                "date": t.date.isoformat(),
                "amount": _to_float(t.amount),
                "type": t.type,
                "description_raw": t.description_raw,
                "category_id": t.category_id,
                "mcc_code": t.mcc_code,
            }
            for t in txs
        ],
        "investments": [
            {
                "id": i.id,
                "name": i.name,
                "code": i.code,
                "institution_raw": i.institution_raw,
                "asset_class": i.asset_class,
                "subtype": i.subtype,
                "amount_invested": _to_float(i.amount_invested),
                "current_balance": _to_float(i.current_balance),
                "profit_amount": _to_float(i.profit_amount),
                "is_liquid": i.is_liquid,
            }
            for i in investments
        ],
        "investment_yields": [
            {
                "id": y.id,
                "investment_id": y.investment_id,
                "date": y.date.isoformat(),
                "amount": _to_float(y.amount),
                "yield_type": y.yield_type,
            }
            for y in yields
        ],
        "debts": [
            {
                "name": d.name,
                "creditor_raw": d.creditor_raw,
                "remaining_balance": _to_float(d.remaining_balance),
                "monthly_payment": _to_float(d.monthly_payment),
            }
            for d in debts
        ],
        "goals": [
            {
                "name": g.name,
                "is_emergency_fund": g.is_emergency_fund,
                "target_amount": _to_float(g.target_amount),
                "current_amount": _to_float(g.current_amount),
            }
            for g in goals
        ],
        "budgets": [
            {"month": b.month, "category_id": b.category_id, "planned_amount": _to_float(b.planned_amount)}
            for b in budgets
        ],
        "rules": [
            {"name": r.name, "match_field": r.match_field, "match_type": r.match_type, "pattern": r.pattern, "category_id": r.category_id}
            for r in rules
        ],
        "ai_memory": [
            {"fact_key": m.fact_key, "content": m.content, "category": m.category}
            for m in memories
        ],
    }

    return JSONResponse(
        content=payload,
        headers={
            "Content-Disposition": f'attachment; filename="finpriv-backup-{date.today().isoformat()}.json"'
        },
    )


@router.get("/export/csv")
def export_transactions_csv(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    accounts = {a.id: a.name for a in db.scalars(select(Account).where(Account.user_id == current_user.id)).all()}
    cats = {c.id: c.name for c in db.scalars(select(Category)).all()}
    acc_ids = list(accounts.keys())
    txs = (
        list(
            db.scalars(
                select(Transaction)
                .where(Transaction.account_id.in_(acc_ids))
                .order_by(Transaction.date.desc(), Transaction.id.desc())
            ).all()
        )
        if acc_ids
        else []
    )

    buf = io.StringIO()
    writer = csv.writer(buf, delimiter=";")
    writer.writerow(["Data", "Conta", "Tipo", "Valor", "Categoria", "Descrição", "MCC"])
    for t in txs:
        writer.writerow([
            t.date.strftime("%d/%m/%Y"),
            accounts.get(t.account_id, ""),
            t.type,
            f"{_to_float(t.amount):.2f}".replace(".", ","),
            cats.get(t.category_id, "Sem categoria") if t.category_id else "Sem categoria",
            t.description_raw,
            t.mcc_code or "",
        ])

    content = "\ufeff" + buf.getvalue()
    return Response(
        content=content.encode("utf-8"),
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": f'attachment; filename="finpriv-lancamentos-{date.today().isoformat()}.csv"'
        },
    )
