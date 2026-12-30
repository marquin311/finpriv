from datetime import date, timedelta
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.database import get_db
from app.models.investments import GoalInvestmentLink, Investment, InvestmentSnapshot, InvestmentYield
from app.models.user import User
from app.privacy.sanitizer import _month_date_range, _shift_month, _to_float
from app.security.auth import get_current_user
from app.services.analytics import compute_goal_links_summary
from app.services.investor_profile import build_investor_profile_view, upsert_investor_profile
from app.services.market_data import (
    build_diversification_suggestion,
    estimate_portfolio_yields,
    fetch_bcb_macro_rates,
    fetch_market_opportunities,
    record_investment_snapshot,
    search_b3_tickers,
)

router = APIRouter(prefix="/investments", tags=["investments"])

ASSET_CLASS_META: dict[str, tuple[str, str]] = {
    "fixed_income": ("Renda Fixa", "#10B981"),
    "equity": ("Ações", "#8B5CF6"),
    "real_estate": ("FIIs", "#F59E0B"),
    "etf": ("ETFs", "#06B6D4"),
    "mutual_fund": ("Fundos", "#3B82F6"),
    "pension": ("Previdência", "#EC4899"),
    "crypto": ("Cripto", "#F97316"),
    "other": ("Outros", "#64748B"),
}


class InvestmentCreate(BaseModel):
    name: str = Field(min_length=2, max_length=200)
    code: str | None = None
    institution_raw: str = Field(default="Carteira Pessoal", min_length=2, max_length=160)
    asset_class: str = Field(
        default="fixed_income",
        pattern="^(fixed_income|equity|real_estate|etf|mutual_fund|pension|crypto|other)$",
    )
    subtype: str | None = None
    amount_invested: Decimal = Field(ge=0)
    current_balance: Decimal = Field(ge=0)
    annual_rate: Decimal | None = None
    rate_type: str | None = None
    due_date: date | None = None
    is_liquid: bool = False
    notes: str | None = None


class InvestmentUpdate(BaseModel):
    name: str | None = None
    amount_invested: Decimal | None = Field(default=None, ge=0)
    current_balance: Decimal | None = Field(default=None, ge=0)
    annual_rate: Decimal | None = None
    rate_type: str | None = None
    due_date: date | None = None
    is_liquid: bool | None = None
    notes: str | None = None


class YieldCreate(BaseModel):
    date: date
    amount: Decimal = Field(gt=0)
    yield_type: str = Field(
        default="dividend",
        pattern="^(dividend|jcp|fii_rent|interest|redemption_profit|other)$",
    )
    notes: str | None = None


class QuizSubmitRequest(BaseModel):
    answers: dict[str, int]


def _next_inst_alias(db: Session, user_id: int, inst_raw: str) -> str:
    norm = inst_raw.strip().lower()
    existing = list(db.scalars(select(Investment).where(Investment.user_id == user_id)).all())
    aliases: dict[str, str] = {}
    for inv in existing:
        aliases[inv.institution_raw.strip().lower()] = inv.clean_institution_alias
    if norm in aliases:
        return aliases[norm]
    return f"Corretora_{chr(ord('A') + (len(aliases) % 26))}"


def _serialize_inv(inv: Investment) -> dict:
    invested = _to_float(inv.amount_invested)
    balance = _to_float(inv.current_balance)
    profit = _to_float(inv.profit_amount)
    pct = round((profit / invested * 100.0), 2) if invested > 0 else 0.0
    label, color = ASSET_CLASS_META.get(inv.asset_class, ("Outros", "#64748B"))
    return {
        "id": inv.id,
        "name": inv.name,
        "code": inv.code,
        "institution_raw": inv.institution_raw,
        "clean_institution_alias": inv.clean_institution_alias,
        "asset_class": inv.asset_class,
        "asset_class_label": label,
        "asset_class_color": color,
        "subtype": inv.subtype,
        "amount_invested": invested,
        "current_balance": balance,
        "profit_amount": profit,
        "profit_percent": pct,
        "annual_rate": _to_float(inv.annual_rate) if inv.annual_rate is not None else None,
        "rate_type": inv.rate_type,
        "due_date": inv.due_date.isoformat() if inv.due_date else None,
        "is_liquid": inv.is_liquid,
        "notes": inv.notes,
        "from_pluggy": bool(inv.external_id and inv.external_id.startswith("pluggy:")),
        "last_synced_at": inv.last_synced_at.isoformat() if inv.last_synced_at else None,
    }


@router.get("/profile")
async def get_investor_profile(
    contribution: float = Query(default=1000.0, ge=50.0, le=1000000.0),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    view = build_investor_profile_view(db, current_user.id)
    rates = await fetch_bcb_macro_rates()
    live_ideas: list[dict] = []
    diversification_plan: dict | None = None
    if view.get("has_profile") and view.get("profile"):
        underweight = [
            a["asset_class"]
            for a in view.get("allocation_comparison", [])
            if a.get("status") == "under"
        ]
        live_ideas = await fetch_market_opportunities(
            profile_type=view["profile"]["profile_type"],
            underweight_classes=underweight,
            brapi_token=settings.brapi_token,
            rates=rates,
        )
        total_bal = sum(float(a.get("actual_value", 0.0)) for a in view.get("allocation_comparison", []))
        diversification_plan = build_diversification_suggestion(
            profile_type=view["profile"]["profile_type"],
            total_balance=total_bal,
            allocation_comparison=view.get("allocation_comparison", []),
            live_ideas=live_ideas,
            contribution_amount=contribution,
        )
    view["market_rates"] = rates
    view["live_market_ideas"] = live_ideas
    view["diversification_plan"] = diversification_plan
    view["brapi_token_configured"] = bool(settings.brapi_token.strip())
    return view


@router.get("/market/search")
async def market_search(
    q: str = Query(..., min_length=2, max_length=20),
    _: User = Depends(get_current_user),
):
    items = await search_b3_tickers(q, settings.brapi_token)
    return {"query": q.strip().upper(), "items": items}


@router.post("/profile/quiz")
async def submit_investor_profile_quiz(
    payload: QuizSubmitRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    upsert_investor_profile(db, current_user.id, payload.answers)
    return await get_investor_profile(contribution=1000.0, current_user=current_user, db=db)


@router.get("")
async def list_investments(
    month: str = Query(default_factory=lambda: date.today().strftime("%Y-%m"), pattern=r"^\d{4}-\d{2}$"),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = list(
        db.scalars(
            select(Investment)
            .where(Investment.user_id == current_user.id, Investment.is_active.is_(True))
            .order_by(Investment.current_balance.desc(), Investment.id.desc())
        ).all()
    )
    links_summary = compute_goal_links_summary(db, current_user.id)
    items = []
    for r in rows:
        serialized = _serialize_inv(r)
        serialized["linked_goals"] = links_summary["by_inv_goals"].get(r.id, [])
        items.append(serialized)

    active_count = sum(1 for i in items if i["current_balance"] > 0)
    zero_balance_count = sum(1 for i in items if i["current_balance"] <= 0)

    total_balance = round(sum(i["current_balance"] for i in items), 2)
    total_invested = round(sum(i["amount_invested"] for i in items), 2)
    total_profit = round(sum(i["profit_amount"] for i in items), 2)
    profit_pct = round((total_profit / total_invested * 100.0), 2) if total_invested > 0 else 0.0
    liquid_balance = round(sum(i["current_balance"] for i in items if i["is_liquid"]), 2)

    rates = await fetch_bcb_macro_rates()
    yield_est = estimate_portfolio_yields(rows, rates)

    snapshots = list(
        db.scalars(
            select(InvestmentSnapshot)
            .where(InvestmentSnapshot.user_id == current_user.id)
            .order_by(InvestmentSnapshot.date.asc())
        ).all()
    )[-30:]
    snapshots_history = [
        {
            "date": s.date.isoformat(),
            "total_balance": _to_float(s.total_balance),
            "total_profit": _to_float(s.total_profit),
            "liquid_balance": _to_float(s.liquid_balance),
        }
        for s in snapshots
    ]
    snapshot_delta_7d = None
    snapshot_delta_30d = None
    if len(snapshots) >= 2:
        latest = snapshots[-1]
        today_dt = latest.date
        older_7 = [s for s in snapshots[:-1] if (today_dt - s.date).days >= 6]
        if older_7:
            snapshot_delta_7d = round(_to_float(latest.total_profit) - _to_float(older_7[-1].total_profit), 2)
        older_30 = [s for s in snapshots[:-1] if (today_dt - s.date).days >= 25]
        if older_30:
            snapshot_delta_30d = round(_to_float(latest.total_profit) - _to_float(older_30[-1].total_profit), 2)

    by_cls: dict[str, dict] = {}
    for i in items:
        if i["current_balance"] <= 0:
            continue
        entry = by_cls.setdefault(
            i["asset_class"],
            {
                "asset_class": i["asset_class"],
                "name": i["asset_class_label"],
                "color": i["asset_class_color"],
                "value": 0.0,
            },
        )
        entry["value"] += i["current_balance"]

    allocation = [
        {
            **e,
            "value": round(e["value"], 2),
            "share_percent": round((e["value"] / total_balance * 100.0), 1) if total_balance > 0 else 0.0,
        }
        for e in sorted(by_cls.values(), key=lambda x: x["value"], reverse=True)
    ]

    # Monthly yields summary + 6-month history
    ms, me = _month_date_range(month)
    all_yields = list(
        db.scalars(
            select(InvestmentYield)
            .where(InvestmentYield.user_id == current_user.id)
            .order_by(InvestmentYield.date.desc(), InvestmentYield.id.desc())
            .limit(100)
        ).all()
    )
    inv_names = {r.id: r.name for r in rows}
    monthly_yields_total = round(
        sum(_to_float(y.amount) for y in all_yields if ms <= y.date <= me),
        2,
    )

    yield_history = []
    for offset in range(-5, 1):
        m = _shift_month(month, offset)
        s_m, e_m = _month_date_range(m)
        total_m = round(sum(_to_float(y.amount) for y in all_yields if s_m <= y.date <= e_m), 2)
        yield_history.append({"month": m, "total": total_m})

    return {
        "month": month,
        "summary": {
            "total_balance": total_balance,
            "total_invested": total_invested,
            "total_profit": total_profit,
            "profit_percent": profit_pct,
            "liquid_balance": liquid_balance,
            "monthly_yields": monthly_yields_total,
            "count": len(items),
            "active_count": active_count,
            "zero_balance_count": zero_balance_count,
        },
        "yield_tracking": {
            **yield_est,
            "snapshots_history": snapshots_history,
            "snapshot_delta_7d": snapshot_delta_7d,
            "snapshot_delta_30d": snapshot_delta_30d,
        },
        "allocation_earmarked": {
            "earmarked_total": links_summary["earmarked_total"],
            "free_total": links_summary["free_total"],
            "by_goal": links_summary["by_goal_summary"],
        },
        "by_class": allocation,
        "monthly_yield_history": yield_history,
        "items": items,
        "yields": [
            {
                "id": y.id,
                "investment_id": y.investment_id,
                "investment_name": inv_names.get(y.investment_id, "Ativo"),
                "date": y.date.isoformat(),
                "amount": _to_float(y.amount),
                "yield_type": y.yield_type,
                "notes": y.notes,
            }
            for y in all_yields[:30]
        ],
    }


@router.post("", status_code=status.HTTP_201_CREATED)
def create_investment(
    payload: InvestmentCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    alias = _next_inst_alias(db, current_user.id, payload.institution_raw)
    profit = payload.current_balance - payload.amount_invested
    inv = Investment(
        user_id=current_user.id,
        name=payload.name.strip(),
        code=payload.code.strip() if payload.code else None,
        institution_raw=payload.institution_raw.strip(),
        clean_institution_alias=alias,
        asset_class=payload.asset_class,
        subtype=payload.subtype.strip() if payload.subtype else None,
        amount_invested=payload.amount_invested,
        current_balance=payload.current_balance,
        profit_amount=profit,
        annual_rate=payload.annual_rate,
        rate_type=payload.rate_type,
        due_date=payload.due_date,
        is_liquid=payload.is_liquid,
        notes=payload.notes,
        is_active=True,
    )
    db.add(inv)
    db.commit()
    db.refresh(inv)
    record_investment_snapshot(db, current_user.id)
    return _serialize_inv(inv)


@router.patch("/{investment_id}")
def update_investment(
    investment_id: int,
    payload: InvestmentUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.scalars(
        select(Investment).where(Investment.id == investment_id, Investment.user_id == current_user.id)
    ).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investimento não encontrado.")
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(inv, field, value)
    if "current_balance" in data or "amount_invested" in data:
        inv.profit_amount = inv.current_balance - inv.amount_invested
    db.commit()
    db.refresh(inv)
    record_investment_snapshot(db, current_user.id)
    return _serialize_inv(inv)


@router.delete("/{investment_id}")
def delete_investment(
    investment_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.scalars(
        select(Investment).where(Investment.id == investment_id, Investment.user_id == current_user.id)
    ).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investimento não encontrado.")
    for lnk in db.scalars(
        select(GoalInvestmentLink).where(GoalInvestmentLink.investment_id == inv.id)
    ).all():
        db.delete(lnk)
    inv.is_active = False
    db.commit()
    record_investment_snapshot(db, current_user.id)
    return {"ok": True}


@router.post("/{investment_id}/yields", status_code=status.HTTP_201_CREATED)
def add_yield(
    investment_id: int,
    payload: YieldCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    inv = db.scalars(
        select(Investment).where(Investment.id == investment_id, Investment.user_id == current_user.id)
    ).first()
    if not inv:
        raise HTTPException(status_code=404, detail="Investimento não encontrado.")
    y = InvestmentYield(
        investment_id=inv.id,
        user_id=current_user.id,
        date=payload.date,
        amount=payload.amount,
        yield_type=payload.yield_type,
        notes=payload.notes,
    )
    db.add(y)
    db.commit()
    db.refresh(y)
    return {
        "id": y.id,
        "investment_id": y.investment_id,
        "date": y.date.isoformat(),
        "amount": _to_float(y.amount),
        "yield_type": y.yield_type,
    }


@router.delete("/yields/{yield_id}")
def delete_yield(
    yield_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    y = db.scalars(
        select(InvestmentYield).where(InvestmentYield.id == yield_id, InvestmentYield.user_id == current_user.id)
    ).first()
    if not y:
        raise HTTPException(status_code=404, detail="Rendimento não encontrado.")
    db.delete(y)
    db.commit()
    return {"ok": True}
