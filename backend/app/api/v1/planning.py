from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.finance import Account, Category, Transaction
from app.models.investments import GoalInvestmentLink, Investment
from app.models.planning import Budget, Debt, Goal
from app.models.user import User
from app.privacy.sanitizer import _month_date_range, _shift_month, _to_float
from app.schemas.planning import (
    BudgetUpsert,
    DebtCreate,
    DebtUpdate,
    GoalContributionRequest,
    GoalCreate,
    GoalUpdate,
)
from app.security.auth import get_current_user
from app.services.analytics import (
    compute_goal_links_summary,
    compute_goals_monthly_commitment,
    detect_recurring_bills,
)

router = APIRouter(tags=["planning"])


class GoalLinkCreate(BaseModel):
    investment_id: int | None = None
    investment_ids: list[int] = Field(default_factory=list)
    allocated_amount: Decimal | None = Field(default=None, gt=0)


def _avg_expense_3m(db: Session, user_id: int, month: str) -> float:
    acc_ids = list(
        db.scalars(select(Account.id).where(Account.user_id == user_id, Account.is_active.is_(True))).all()
    )
    if not acc_ids:
        return 0.0
    anchor = min(month, date.today().strftime("%Y-%m"))
    totals = []
    for offset in (-2, -1, 0):
        m = _shift_month(anchor, offset)
        ms, me = _month_date_range(m)
        txs = db.scalars(
            select(Transaction).where(
                Transaction.account_id.in_(acc_ids),
                Transaction.date >= ms,
                Transaction.date <= me,
                Transaction.type == "expense",
            )
        ).all()
        s = sum(abs(_to_float(t.amount)) for t in txs)
        if s > 0:
            totals.append(s)
    return round(sum(totals) / len(totals), 2) if totals else 0.0


def _avg_income_3m(db: Session, user_id: int, month: str) -> float:
    acc_ids = list(
        db.scalars(select(Account.id).where(Account.user_id == user_id, Account.is_active.is_(True))).all()
    )
    if not acc_ids:
        return 0.0
    anchor = min(month, date.today().strftime("%Y-%m"))
    totals = []
    for offset in (-2, -1, 0):
        m = _shift_month(anchor, offset)
        ms, me = _month_date_range(m)
        txs = db.scalars(
            select(Transaction).where(
                Transaction.account_id.in_(acc_ids),
                Transaction.date >= ms,
                Transaction.date <= me,
                Transaction.type == "income",
            )
        ).all()
        s = sum(_to_float(t.amount) for t in txs)
        if s > 0:
            totals.append(s)
    return round(sum(totals) / len(totals), 2) if totals else 0.0


def _suggested_monthly(target: float, current: float, target_date: date | None) -> float | None:
    remaining = max(0.0, target - current)
    if remaining == 0:
        return 0.0
    if not target_date:
        return round(remaining / 12.0, 2)
    months = max(1, (target_date.year - date.today().year) * 12 + (target_date.month - date.today().month))
    return round(remaining / months, 2)


# ------------------------------------------------------------------------------
# Debts
# ------------------------------------------------------------------------------
@router.get("/debts")
def list_debts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Debt)
        .where(Debt.user_id == current_user.id, Debt.is_active.is_(True))
        .order_by(Debt.remaining_balance.desc())
    ).all()
    return [
        {
            "id": d.id,
            "name": d.name,
            "creditor_raw": d.creditor_raw,
            "clean_creditor_alias": d.clean_creditor_alias,
            "debt_type": d.debt_type,
            "total_amount": _to_float(d.total_amount),
            "remaining_balance": _to_float(d.remaining_balance),
            "monthly_payment": _to_float(d.monthly_payment),
            "interest_rate_monthly": _to_float(d.interest_rate_monthly),
            "remaining_installments": d.remaining_installments,
            "due_day": d.due_day,
            "expected_payoff_date": d.expected_payoff_date.isoformat() if d.expected_payoff_date else None,
        }
        for d in rows
    ]


@router.post("/debts", status_code=status.HTTP_201_CREATED)
def create_debt(
    payload: DebtCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    count = len(list(db.scalars(select(Debt.id).where(Debt.user_id == current_user.id)).all()))
    payoff = date.today() + timedelta(days=30 * payload.remaining_installments) if payload.remaining_installments > 0 else date.today()
    debt = Debt(
        user_id=current_user.id,
        name=payload.name.strip(),
        creditor_raw=payload.creditor_raw.strip(),
        clean_creditor_alias=f"Credor_{count + 1}",
        debt_type=payload.debt_type,
        total_amount=payload.total_amount,
        remaining_balance=payload.remaining_balance,
        monthly_payment=payload.monthly_payment,
        interest_rate_monthly=payload.interest_rate_monthly,
        remaining_installments=payload.remaining_installments,
        due_day=payload.due_day,
        expected_payoff_date=payoff,
    )
    db.add(debt)
    db.commit()
    db.refresh(debt)
    return {
        "id": debt.id,
        "name": debt.name,
        "creditor_raw": debt.creditor_raw,
        "clean_creditor_alias": debt.clean_creditor_alias,
        "debt_type": debt.debt_type,
        "total_amount": _to_float(debt.total_amount),
        "remaining_balance": _to_float(debt.remaining_balance),
        "monthly_payment": _to_float(debt.monthly_payment),
        "interest_rate_monthly": _to_float(debt.interest_rate_monthly),
        "remaining_installments": debt.remaining_installments,
        "due_day": debt.due_day,
        "expected_payoff_date": debt.expected_payoff_date.isoformat() if debt.expected_payoff_date else None,
    }


@router.patch("/debts/{debt_id}")
def update_debt(
    debt_id: int,
    payload: DebtUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    debt = db.scalars(select(Debt).where(Debt.id == debt_id, Debt.user_id == current_user.id)).first()
    if not debt:
        raise HTTPException(status_code=404, detail="Dívida não encontrada.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(debt, field, value)
    if payload.remaining_installments is not None:
        debt.expected_payoff_date = date.today() + timedelta(days=30 * payload.remaining_installments)
    db.commit()
    db.refresh(debt)
    return {"ok": True, "id": debt.id, "remaining_balance": _to_float(debt.remaining_balance)}


@router.delete("/debts/{debt_id}")
def delete_debt(
    debt_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    debt = db.scalars(select(Debt).where(Debt.id == debt_id, Debt.user_id == current_user.id)).first()
    if not debt:
        raise HTTPException(status_code=404, detail="Dívida não encontrada.")
    debt.is_active = False
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------
# Goals (Emergency Fund + Custom Goals)
# ------------------------------------------------------------------------------
@router.get("/goals")
def list_goals(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    ref_month = month or date.today().strftime("%Y-%m")
    avg_exp = _avg_expense_3m(db, current_user.id, ref_month)
    links_summary = compute_goal_links_summary(db, current_user.id)
    liquid_investments_total = links_summary["liquid_total"]

    rows = db.scalars(
        select(Goal)
        .where(Goal.user_id == current_user.id, Goal.is_active.is_(True))
        .order_by(Goal.is_emergency_fund.desc(), Goal.id.asc())
    ).all()

    items = []
    total_monthly_required = 0.0
    for g in rows:
        target = _to_float(g.target_amount)
        if g.is_emergency_fund and avg_exp > 0:
            target = round(avg_exp * max(1, g.emergency_months_target), 2)
        current = _to_float(g.current_amount)
        linked_items = links_summary["by_goal_items"].get(g.id, [])
        linked_total = links_summary["by_goal_total"].get(g.id, 0.0)
        if g.is_emergency_fund:
            liquid_included = linked_total if linked_total > 0 else links_summary["unearmarked_liquid"]
            effective_current = round(current + liquid_included, 2)
        else:
            liquid_included = 0.0
            effective_current = round(current + linked_total, 2)
        pct = round((effective_current / target * 100.0), 1) if target > 0 else 0.0
        months_covered = round(effective_current / avg_exp, 1) if (g.is_emergency_fund and avg_exp > 0) else None
        suggested = (
            _to_float(g.monthly_contribution_suggested)
            if g.monthly_contribution_suggested is not None
            else _suggested_monthly(target, effective_current, g.target_date)
        )
        if effective_current < target and suggested:
            total_monthly_required += suggested
        items.append(
            {
                "id": g.id,
                "name": g.name,
                "is_emergency_fund": g.is_emergency_fund,
                "emergency_months_target": g.emergency_months_target,
                "months_covered": months_covered,
                "target_amount": target,
                "current_amount": current,
                "effective_current_amount": effective_current,
                "liquid_investments_included": liquid_included,
                "linked_investments": linked_items,
                "linked_investments_total": linked_total,
                "progress_percent": min(pct, 100.0),
                "raw_progress_percent": pct,
                "target_date": g.target_date.isoformat() if g.target_date else None,
                "monthly_contribution_suggested": suggested,
                "notes": g.notes,
            }
        )

    return {
        "avg_monthly_expense_3m": avg_exp,
        "liquid_investments_total": liquid_investments_total,
        "portfolio_earmarked_total": links_summary["earmarked_total"],
        "portfolio_free_total": links_summary["free_total"],
        "total_monthly_contribution_required": round(total_monthly_required, 2),
        "items": items,
    }


@router.post("/goals", status_code=status.HTTP_201_CREATED)
def create_goal(
    payload: GoalCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    goal = Goal(
        user_id=current_user.id,
        name=payload.name.strip(),
        is_emergency_fund=payload.is_emergency_fund,
        emergency_months_target=payload.emergency_months_target,
        target_amount=payload.target_amount,
        current_amount=payload.current_amount,
        target_date=payload.target_date,
        monthly_contribution_suggested=payload.monthly_contribution_suggested,
        notes=payload.notes,
    )
    db.add(goal)
    db.commit()
    db.refresh(goal)
    return {"id": goal.id, "name": goal.name, "ok": True}


@router.patch("/goals/{goal_id}")
def update_goal(
    goal_id: int,
    payload: GoalUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    goal = db.scalars(select(Goal).where(Goal.id == goal_id, Goal.user_id == current_user.id)).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Meta não encontrada.")
    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(goal, field, value)
    db.commit()
    return {"ok": True, "id": goal.id}


@router.post("/goals/{goal_id}/contribute")
def contribute_goal(
    goal_id: int,
    payload: GoalContributionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    goal = db.scalars(select(Goal).where(Goal.id == goal_id, Goal.user_id == current_user.id)).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Meta não encontrada.")
    goal.current_amount = goal.current_amount + payload.amount
    db.commit()
    db.refresh(goal)
    return {"ok": True, "id": goal.id, "current_amount": _to_float(goal.current_amount)}


@router.delete("/goals/{goal_id}")
def delete_goal(
    goal_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    goal = db.scalars(select(Goal).where(Goal.id == goal_id, Goal.user_id == current_user.id)).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Meta não encontrada.")
    # Remove linked investment earmarks when deactivating a goal
    for lnk in db.scalars(
        select(GoalInvestmentLink).where(GoalInvestmentLink.goal_id == goal.id)
    ).all():
        db.delete(lnk)
    goal.is_active = False
    db.commit()
    return {"ok": True}


@router.post("/goals/{goal_id}/links", status_code=status.HTTP_201_CREATED)
def link_investment_to_goal(
    goal_id: int,
    payload: GoalLinkCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    goal = db.scalars(
        select(Goal).where(Goal.id == goal_id, Goal.user_id == current_user.id, Goal.is_active.is_(True))
    ).first()
    if not goal:
        raise HTTPException(status_code=404, detail="Meta não encontrada.")

    target_ids = list(dict.fromkeys(([payload.investment_id] if payload.investment_id else []) + list(payload.investment_ids)))
    if not target_ids:
        raise HTTPException(status_code=400, detail="Informe ao menos um investimento para vincular.")

    invs = list(
        db.scalars(
            select(Investment).where(
                Investment.id.in_(target_ids),
                Investment.user_id == current_user.id,
                Investment.is_active.is_(True),
            )
        ).all()
    )
    if not invs:
        raise HTTPException(status_code=404, detail="Investimento(s) não encontrado(s).")

    # Sort descending by balance so partial allocations pack into the largest lots first
    invs.sort(key=lambda i: _to_float(i.current_balance), reverse=True)
    remaining_alloc = payload.allocated_amount
    linked_count = 0

    for inv in invs:
        inv_bal = inv.current_balance or Decimal("0.00")
        if remaining_alloc is not None:
            if remaining_alloc <= 0 or inv_bal <= 0:
                continue
            alloc = min(remaining_alloc, inv_bal).quantize(Decimal("0.01"))
            remaining_alloc = (remaining_alloc - alloc).quantize(Decimal("0.01"))
        else:
            alloc = None

        existing = db.scalars(
            select(GoalInvestmentLink).where(
                GoalInvestmentLink.goal_id == goal.id,
                GoalInvestmentLink.investment_id == inv.id,
            )
        ).first()
        if existing:
            existing.allocated_amount = alloc
        else:
            db.add(
                GoalInvestmentLink(
                    user_id=current_user.id,
                    goal_id=goal.id,
                    investment_id=inv.id,
                    allocated_amount=alloc,
                )
            )
        linked_count += 1

    db.commit()
    return {"ok": True, "linked": linked_count}


@router.delete("/goals/{goal_id}/links/{link_id}")
def unlink_investment_from_goal(
    goal_id: int,
    link_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    lnk = db.scalars(
        select(GoalInvestmentLink).where(
            GoalInvestmentLink.id == link_id,
            GoalInvestmentLink.goal_id == goal_id,
            GoalInvestmentLink.user_id == current_user.id,
        )
    ).first()
    if not lnk:
        raise HTTPException(status_code=404, detail="Vínculo não encontrado.")
    db.delete(lnk)
    db.commit()
    return {"ok": True}


# ------------------------------------------------------------------------------
# Budgets (Monthly Plan)
# ------------------------------------------------------------------------------
@router.get("/budgets")
def list_budgets(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cats = {c.id: c for c in db.scalars(select(Category)).all()}
    budgets = list(
        db.scalars(
            select(Budget).where(Budget.user_id == current_user.id, Budget.month == month)
        ).all()
    )

    accounts = list(
        db.scalars(select(Account).where(Account.user_id == current_user.id, Account.is_active.is_(True))).all()
    )
    acc_ids = [a.id for a in accounts]
    card_acc_ids = {a.id for a in accounts if a.account_type == "credit_card"}
    ms, me = _month_date_range(month)
    txs = (
        list(
            db.scalars(
                select(Transaction).where(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.date >= ms,
                    Transaction.date <= me,
                    Transaction.type == "expense",
                )
            ).all()
        )
        if acc_ids
        else []
    )

    spent_by_root: dict[int, float] = {}
    card_committed_by_root: dict[int, float] = {}
    committed_card_in_month = 0.0
    for t in txs:
        amt = abs(_to_float(t.amount))
        if t.account_id in card_acc_ids:
            committed_card_in_month += amt
        if t.category_id and t.category_id in cats:
            c = cats[t.category_id]
            root_id = c.parent_id if c.parent_id else c.id
            spent_by_root[root_id] = spent_by_root.get(root_id, 0.0) + amt
            if t.account_id in card_acc_ids:
                card_committed_by_root[root_id] = card_committed_by_root.get(root_id, 0.0) + amt

    recurring_summary = detect_recurring_bills(db, current_user.id, month)
    recurring_by_cat_name: dict[str, float] = {}
    for ri in recurring_summary["items"]:
        recurring_by_cat_name[ri["category"]] = recurring_by_cat_name.get(ri["category"], 0.0) + ri["estimated_amount"]

    items = []
    total_planned = 0.0
    total_actual = 0.0
    for b in budgets:
        cat = cats.get(b.category_id)
        cat_name = cat.name if cat else "Categoria"
        planned = _to_float(b.planned_amount)
        actual = round(spent_by_root.get(b.category_id, 0.0), 2)
        committed = round(
            max(card_committed_by_root.get(b.category_id, 0.0), recurring_by_cat_name.get(cat_name, 0.0)),
            2,
        )
        remaining = round(planned - actual, 2)
        pct = round((actual / planned * 100.0), 1) if planned > 0 else 0.0
        bstatus = "red" if pct > 100 else ("yellow" if pct >= 80 else "green")
        total_planned += planned
        total_actual += actual
        items.append(
            {
                "id": b.id,
                "month": b.month,
                "category_id": b.category_id,
                "category_name": cat_name,
                "category_color": cat.color if cat else "#10B981",
                "planned_amount": planned,
                "actual_amount": actual,
                "committed_amount": committed,
                "remaining_amount": remaining,
                "usage_percent": pct,
                "status": bstatus,
            }
        )

    expected_income_3m = _avg_income_3m(db, current_user.id, month)
    required_goals_monthly = compute_goals_monthly_commitment(db, current_user.id, month)
    available_to_budget = round(expected_income_3m - required_goals_monthly, 2)
    projected_surplus = round(expected_income_3m - total_planned - required_goals_monthly, 2)

    items.sort(key=lambda x: x["usage_percent"], reverse=True)
    return {
        "month": month,
        "total_planned": round(total_planned, 2),
        "total_actual": round(total_actual, 2),
        "total_remaining": round(total_planned - total_actual, 2),
        "month_equation": {
            "expected_income_3m": expected_income_3m,
            "committed_recurring": recurring_summary["total_fixed_monthly"],
            "committed_card_in_month": round(committed_card_in_month, 2),
            "required_goals_monthly": required_goals_monthly,
            "available_to_budget": available_to_budget,
            "projected_surplus": projected_surplus,
        },
        "items": items,
    }


@router.put("/budgets")
def upsert_budget(
    payload: BudgetUpsert,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = db.get(Category, payload.category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Categoria não encontrada.")

    existing = db.scalars(
        select(Budget).where(
            Budget.user_id == current_user.id,
            Budget.month == payload.month,
            Budget.category_id == payload.category_id,
        )
    ).first()
    if existing:
        existing.planned_amount = payload.planned_amount
    else:
        db.add(
            Budget(
                user_id=current_user.id,
                month=payload.month,
                category_id=payload.category_id,
                planned_amount=payload.planned_amount,
            )
        )
    db.commit()
    return {"ok": True}


@router.post("/budgets/copy-previous")
def copy_previous_month_budgets(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    prev_month = _shift_month(month, -1)
    prev_budgets = list(
        db.scalars(
            select(Budget).where(Budget.user_id == current_user.id, Budget.month == prev_month)
        ).all()
    )
    if not prev_budgets:
        raise HTTPException(status_code=404, detail=f"Nenhum orçamento encontrado em {prev_month}.")

    copied = 0
    for pb in prev_budgets:
        exists = db.scalars(
            select(Budget).where(
                Budget.user_id == current_user.id,
                Budget.month == month,
                Budget.category_id == pb.category_id,
            )
        ).first()
        if not exists:
            db.add(
                Budget(
                    user_id=current_user.id,
                    month=month,
                    category_id=pb.category_id,
                    planned_amount=pb.planned_amount,
                )
            )
            copied += 1
    db.commit()
    return {"ok": True, "copied": copied, "from_month": prev_month}


@router.delete("/budgets/{budget_id}")
def delete_budget(
    budget_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    budget = db.scalars(
        select(Budget).where(Budget.id == budget_id, Budget.user_id == current_user.id)
    ).first()
    if not budget:
        raise HTTPException(status_code=404, detail="Orçamento não encontrado.")
    db.delete(budget)
    db.commit()
    return {"ok": True, "id": budget_id}


@router.delete("/budgets")
def clear_month_budgets(
    month: str = Query(..., pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list(
        db.scalars(
            select(Budget).where(Budget.user_id == current_user.id, Budget.month == month)
        ).all()
    )
    count = len(rows)
    for b in rows:
        db.delete(b)
    db.commit()
    return {"ok": True, "deleted": count, "month": month}
