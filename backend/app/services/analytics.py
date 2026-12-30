import re
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import Account, Category, Transaction
from app.models.investments import GoalInvestmentLink, Investment, InvestmentYield, InvestorProfile
from app.models.planning import Budget, Debt, Goal
from app.privacy.sanitizer import _month_date_range, _shift_month, _to_float, normalize_text
from app.services.market_data import estimate_portfolio_yields, get_cached_bcb_rates

RECURRING_KEYWORDS = (
    "netflix", "spotify", "disney", "hbo", "max", "prime video", "youtube", "icloud",
    "google one", "aluguel", "condominio", "iptu", "internet", "telecom", "vivo", "claro", "tim",
    "enel", "light", "cemig", "sabesp", "sanepar", "comgas", "academia", "smart fit",
    "bluefit", "plano de saude", "unimed", "educacional", "faculdade", "escola", "seguro",
)

VARIABLE_CATEGORIES = frozenset({
    "Transferências Pix",
    "Transporte",
    "Supermercado",
    "Restaurantes & Delivery",
    "Compras",
    "Outros",
    "Rendimentos",
})


def _root_category_name(cat_id: int | None, cats: dict[int, Category]) -> tuple[str, str]:
    if cat_id is None or cat_id not in cats:
        return "Sem categoria", "#64748B"
    cat = cats[cat_id]
    if cat.parent_id and cat.parent_id in cats:
        parent = cats[cat.parent_id]
        return parent.name, parent.color
    return cat.name, cat.color


def detect_recurring_bills(db: Session, user_id: int, month: str) -> dict:
    """Detect recurring bills/subscriptions across last 3 months + active debts."""
    _, end = _month_date_range(month)
    # Anchor recurring scan on current or selected month (whichever is earlier/has data)
    anchor_month = min(month, date.today().strftime("%Y-%m"))
    _, anchor_end = _month_date_range(anchor_month)
    rec_start, _ = _month_date_range(_shift_month(anchor_month, -2))

    acc_ids = list(
        db.scalars(select(Account.id).where(Account.user_id == user_id, Account.is_active.is_(True))).all()
    )
    cats = {c.id: c for c in db.scalars(select(Category)).all()}
    debts = list(
        db.scalars(
            select(Debt)
            .where(Debt.user_id == user_id, Debt.is_active.is_(True))
            .order_by(Debt.remaining_balance.desc())
        ).all()
    )

    rec_txs = (
        list(
            db.scalars(
                select(Transaction).where(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.date >= rec_start,
                    Transaction.date <= max(end, anchor_end),
                    Transaction.type == "expense",
                )
            ).all()
        )
        if acc_ids
        else []
    )
    groups: dict[str, dict] = {}
    for rt in rec_txs:
        norm = normalize_text(rt.description_raw or "")
        key = re.sub(r"[\d/*\-.,]+", " ", norm)
        key = re.sub(r"\s+", " ", key).strip()[:32]
        if len(key) < 3:
            continue
        g = groups.setdefault(
            key,
            {
                "name": rt.description_raw.strip()[:42],
                "category": _root_category_name(rt.category_id, cats)[0],
                "months": set(),
                "amounts": [],
                "days": [],
            },
        )
        g["months"].add(rt.date.strftime("%Y-%m"))
        g["amounts"].append(abs(_to_float(rt.amount)))
        g["days"].append(rt.date.day)

    recurring_items: list[dict] = []
    for key, g in groups.items():
        is_known = any(kw in key for kw in RECURRING_KEYWORDS)
        if not is_known:
            if g["category"] in VARIABLE_CATEGORIES:
                continue
            if key.startswith(("pix enviado", "uber", "99app", "mercadinho", "supermercado")):
                continue
            if len(g["months"]) < 2:
                continue
            min_a, max_a = min(g["amounts"]), max(g["amounts"])
            avg_a = sum(g["amounts"]) / len(g["amounts"])
            if avg_a < 15.0 or (min_a > 0 and max_a > min_a * 1.25):
                continue

        avg_amt = round(sum(g["amounts"]) / len(g["amounts"]), 2)
        typical_day = round(sum(g["days"]) / len(g["days"]))
        recurring_items.append(
            {
                "name": g["name"],
                "category": g["category"],
                "estimated_amount": avg_amt,
                "due_day": max(1, min(31, int(typical_day))),
                "source": "subscription",
            }
        )
    for d in debts:
        recurring_items.append(
            {
                "name": d.name,
                "category": "Dívidas & Parcelas",
                "estimated_amount": _to_float(d.monthly_payment),
                "due_day": d.due_day,
                "source": "debt",
            }
        )
    recurring_items.sort(key=lambda x: x["due_day"])
    total_fixed_monthly = round(sum(r["estimated_amount"] for r in recurring_items), 2)
    return {
        "total_fixed_monthly": total_fixed_monthly,
        "count": len(recurring_items),
        "items": recurring_items[:12],
    }


def compute_goal_links_summary(db: Session, user_id: int) -> dict:
    """Compute earmarked vs free portfolio balances across GoalInvestmentLink rows (no double-counting)."""
    goals = list(
        db.scalars(
            select(Goal).where(Goal.user_id == user_id, Goal.is_active.is_(True))
        ).all()
    )
    goal_map = {g.id: g for g in goals}
    invs = list(
        db.scalars(
            select(Investment).where(Investment.user_id == user_id, Investment.is_active.is_(True))
        ).all()
    )
    inv_map = {i.id: i for i in invs}
    links = list(
        db.scalars(
            select(GoalInvestmentLink).where(GoalInvestmentLink.user_id == user_id)
        ).all()
    )

    by_goal_items: dict[int, list[dict]] = {g.id: [] for g in goals}
    by_goal_total: dict[int, float] = {g.id: 0.0 for g in goals}
    by_inv_goals: dict[int, list[dict]] = {i.id: [] for i in invs}
    inv_claimed: dict[int, float] = {}
    inv_claimed_custom_liquid: dict[int, float] = {}

    for lnk in links:
        g = goal_map.get(lnk.goal_id)
        inv = inv_map.get(lnk.investment_id)
        if not g or not inv:
            continue
        inv_bal = _to_float(inv.current_balance)
        if lnk.allocated_amount is not None:
            effective = round(min(_to_float(lnk.allocated_amount), inv_bal), 2)
        else:
            effective = inv_bal

        by_goal_items[g.id].append(
            {
                "link_id": lnk.id,
                "investment_id": inv.id,
                "investment_name": inv.name,
                "asset_class": inv.asset_class,
                "allocated_amount": _to_float(lnk.allocated_amount) if lnk.allocated_amount is not None else None,
                "effective_amount": effective,
                "investment_balance": inv_bal,
            }
        )
        by_goal_total[g.id] = round(by_goal_total[g.id] + effective, 2)
        by_inv_goals[inv.id].append(
            {
                "link_id": lnk.id,
                "goal_id": g.id,
                "goal_name": g.name,
                "effective_amount": effective,
                "is_emergency_fund": g.is_emergency_fund,
            }
        )
        inv_claimed[inv.id] = min(inv_bal, inv_claimed.get(inv.id, 0.0) + effective)
        if not g.is_emergency_fund and inv.is_liquid:
            inv_claimed_custom_liquid[inv.id] = min(
                inv_bal, inv_claimed_custom_liquid.get(inv.id, 0.0) + effective
            )

    total_portfolio = round(sum(_to_float(i.current_balance) for i in invs), 2)
    liquid_total = round(sum(_to_float(i.current_balance) for i in invs if i.is_liquid), 2)
    earmarked_total = round(sum(inv_claimed.values()), 2)
    liquid_earmarked_custom = round(sum(inv_claimed_custom_liquid.values()), 2)
    free_total = round(max(0.0, total_portfolio - earmarked_total), 2)

    by_goal_summary = [
        {
            "goal_id": g.id,
            "goal_name": g.name,
            "amount": by_goal_total.get(g.id, 0.0),
        }
        for g in goals
        if by_goal_total.get(g.id, 0.0) > 0
    ]

    return {
        "by_goal_items": by_goal_items,
        "by_goal_total": by_goal_total,
        "by_inv_goals": by_inv_goals,
        "by_goal_summary": by_goal_summary,
        "total_portfolio": total_portfolio,
        "liquid_total": liquid_total,
        "liquid_earmarked_custom": liquid_earmarked_custom,
        "unearmarked_liquid": round(max(0.0, liquid_total - liquid_earmarked_custom), 2),
        "earmarked_total": earmarked_total,
        "free_total": free_total,
    }


def _suggested_goal_monthly(target: float, current: float, target_date: date | None) -> float:
    remaining = max(0.0, target - current)
    if remaining <= 0:
        return 0.0
    if not target_date:
        return round(remaining / 12.0, 2)
    months = max(1, (target_date.year - date.today().year) * 12 + (target_date.month - date.today().month))
    return round(remaining / months, 2)


def compute_goals_monthly_commitment(db: Session, user_id: int, month: str) -> float:
    """Total monthly contributions suggested across all active goals."""
    links_summary = compute_goal_links_summary(db, user_id)
    goals = list(
        db.scalars(select(Goal).where(Goal.user_id == user_id, Goal.is_active.is_(True))).all()
    )
    # 3-month average expense for emergency fund sizing
    acc_ids = list(
        db.scalars(select(Account.id).where(Account.user_id == user_id, Account.is_active.is_(True))).all()
    )
    anchor_month = min(month, date.today().strftime("%Y-%m"))
    exp_totals = []
    if acc_ids:
        for offset in (-2, -1, 0):
            ms, me = _month_date_range(_shift_month(anchor_month, offset))
            s = sum(
                abs(_to_float(t.amount))
                for t in db.scalars(
                    select(Transaction).where(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.date >= ms,
                        Transaction.date <= me,
                        Transaction.type == "expense",
                    )
                ).all()
            )
            if s > 0:
                exp_totals.append(s)
    avg_exp = round(sum(exp_totals) / len(exp_totals), 2) if exp_totals else 0.0

    total = 0.0
    for g in goals:
        target = _to_float(g.target_amount)
        if g.is_emergency_fund and avg_exp > 0:
            target = round(avg_exp * max(1, g.emergency_months_target), 2)
        linked = links_summary["by_goal_total"].get(g.id, 0.0)
        if g.is_emergency_fund and linked == 0:
            effective = _to_float(g.current_amount) + links_summary["unearmarked_liquid"]
        else:
            effective = _to_float(g.current_amount) + linked
        if effective >= target:
            continue
        if g.monthly_contribution_suggested is not None and _to_float(g.monthly_contribution_suggested) > 0:
            total += _to_float(g.monthly_contribution_suggested)
        else:
            total += _suggested_goal_monthly(target, effective, g.target_date)
    return round(total, 2)


def build_home_analytics(db: Session, user_id: int, month: str) -> dict:
    start, end = _month_date_range(month)
    accounts = list(
        db.scalars(
            select(Account)
            .where(Account.user_id == user_id, Account.is_active.is_(True))
            .order_by(Account.account_type.asc(), Account.id.asc())
        ).all()
    )
    acc_ids = [a.id for a in accounts]
    cats = {c.id: c for c in db.scalars(select(Category)).all()}

    txs = (
        list(
            db.scalars(
                select(Transaction).where(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.date >= start,
                    Transaction.date <= end,
                )
            ).all()
        )
        if acc_ids
        else []
    )

    income = round(sum(_to_float(t.amount) for t in txs if t.type == "income"), 2)
    expense = round(sum(abs(_to_float(t.amount)) for t in txs if t.type == "expense"), 2)
    free_balance = round(income - expense, 2)
    savings_rate = round((free_balance / income * 100.0), 1) if income > 0 else 0.0

    pending_review_count = (
        len(
            list(
                db.scalars(
                    select(Transaction.id).where(
                        Transaction.account_id.in_(acc_ids),
                        Transaction.needs_review.is_(True),
                    )
                ).all()
            )
        )
        if acc_ids
        else 0
    )

    # Financial Health Score (0-100)
    score = 50
    if income > 0:
        if savings_rate >= 20:
            score += 25
        elif savings_rate >= 10:
            score += 15
        elif savings_rate > 0:
            score += 5
        else:
            score -= 20

    debts = list(
        db.scalars(
            select(Debt)
            .where(Debt.user_id == user_id, Debt.is_active.is_(True))
            .order_by(Debt.remaining_balance.desc())
        ).all()
    )
    total_debt_balance = round(sum(_to_float(d.remaining_balance) for d in debts), 2)
    total_monthly_debt = round(sum(_to_float(d.monthly_payment) for d in debts), 2)

    if income > 0:
        dti = total_monthly_debt / income
        if dti < 0.2:
            score += 15
        elif dti < 0.35:
            score += 5
        else:
            score -= 15

    # Budgets & alerts
    budgets = list(
        db.scalars(
            select(Budget).where(Budget.user_id == user_id, Budget.month == month)
        ).all()
    )
    spent_by_cat: dict[str, float] = {}
    for t in txs:
        if t.type == "expense":
            cname, _ = _root_category_name(t.category_id, cats)
            spent_by_cat[cname] = spent_by_cat.get(cname, 0.0) + abs(_to_float(t.amount))

    alerts: list[dict] = []
    over_budget_count = 0
    for b in budgets:
        cname, _ = _root_category_name(b.category_id, cats)
        planned = _to_float(b.planned_amount)
        actual = round(spent_by_cat.get(cname, 0.0), 2)
        pct = round((actual / planned * 100.0), 1) if planned > 0 else 0.0
        if pct >= 100:
            over_budget_count += 1
            alerts.append(
                {
                    "type": "budget_over",
                    "severity": "red",
                    "title": f"{cname} estourou o orçamento",
                    "description": f"{pct:.0f}% usado (R$ {actual:.2f} de R$ {planned:.2f})",
                    "target": "plan",
                }
            )
        elif pct >= 80:
            alerts.append(
                {
                    "type": "budget_warning",
                    "severity": "yellow",
                    "title": f"{cname} perto do limite",
                    "description": f"{pct:.0f}% usado (R$ {actual:.2f} de R$ {planned:.2f})",
                    "target": "plan",
                }
            )

    if pending_review_count > 0:
        alerts.insert(
            0,
            {
                "type": "pending_review",
                "severity": "indigo",
                "title": f"{pending_review_count} lançamento(s) pendente(s) de revisão",
                "description": "Revise e crie regras automáticas para manter seus gráficos precisos.",
                "target": "transactions_review",
            },
        )

    score -= min(over_budget_count * 5, 15)
    score = max(0, min(100, score))
    health_label = "Excelente" if score >= 80 else ("Saudável" if score >= 60 else ("Atenção" if score >= 40 else "Crítico"))

    liquid_balance = round(
        sum(_to_float(a.current_balance) for a in accounts if a.account_type in {"checking", "savings", "cash"}),
        2,
    )
    open_card_bills = round(
        sum(abs(_to_float(a.current_balance)) for a in accounts if a.account_type == "credit_card"),
        2,
    )

    investments = list(
        db.scalars(
            select(Investment).where(Investment.user_id == user_id, Investment.is_active.is_(True))
        ).all()
    )
    investments_total = round(sum(_to_float(i.current_balance) for i in investments), 2)
    liquid_investments_total = round(sum(_to_float(i.current_balance) for i in investments if i.is_liquid), 2)
    yields_month = list(
        db.scalars(
            select(InvestmentYield).where(
                InvestmentYield.user_id == user_id,
                InvestmentYield.date >= start,
                InvestmentYield.date <= end,
            )
        ).all()
    )
    monthly_yields = round(sum(_to_float(y.amount) for y in yields_month), 2)
    net_worth = round(liquid_balance + investments_total - open_card_bills - total_debt_balance, 2)

    recurring_summary = detect_recurring_bills(db, user_id, month)
    total_fixed_monthly = recurring_summary["total_fixed_monthly"]

    # 360° Decision Cockpit
    links_summary = compute_goal_links_summary(db, user_id)
    yield_est = estimate_portfolio_yields(investments, get_cached_bcb_rates())
    required_goals_monthly = compute_goals_monthly_commitment(db, user_id, month)
    total_card_limit = round(
        sum(_to_float(a.credit_limit) for a in accounts if a.account_type == "credit_card"),
        2,
    )
    card_utilization_pct = (
        round((open_card_bills / total_card_limit * 100.0), 1) if total_card_limit > 0 else 0.0
    )
    safe_free_balance = round(free_balance - required_goals_monthly, 2)

    recommendations: list[dict] = []
    if open_card_bills > 0 and liquid_balance < open_card_bills:
        shortfall = round(open_card_bills - liquid_balance, 2)
        recommendations.append(
            {
                "id": "card_liquidity",
                "severity": "amber",
                "title": "Fatura acima do saldo em conta corrente",
                "detail": f"Faltam R$ {shortfall:,.2f} em conta para cobrir a fatura aberta (R$ {open_card_bills:,.2f}). Considere reservar parte da liquidez na Carteira.",
                "action_label": "Ver Carteira",
                "target_page": "investments",
                "ai_prompt": f"Minha fatura aberta é R$ {open_card_bills:,.2f} e meu saldo em conta corrente é R$ {liquid_balance:,.2f}. Como devo me organizar antes do vencimento?",
            }
        )
    if links_summary["free_total"] > 100 and any(
        _to_float(g.current_amount) == 0 and links_summary["by_goal_total"].get(g.id, 0.0) == 0
        for g in db.scalars(select(Goal).where(Goal.user_id == user_id, Goal.is_active.is_(True), Goal.is_emergency_fund.is_(False))).all()
    ):
        recommendations.append(
            {
                "id": "link_portfolio_goals",
                "severity": "emerald",
                "title": "Você tem saldo livre na Carteira para vincular às Metas",
                "detail": f"R$ {links_summary['free_total']:,.2f} ainda não estão reservados para nenhum objetivo. Vincule parte aos seus sonhos para acompanhar o progresso real.",
                "action_label": "Vincular em Metas",
                "target_page": "goals",
            }
        )
    if investments_total > 0:
        prof = db.scalars(select(InvestorProfile).where(InvestorProfile.user_id == user_id)).first()
        fi_share = sum(_to_float(i.current_balance) for i in investments if i.asset_class == "fixed_income") / investments_total * 100.0
        if prof and prof.profile_type in {"moderado", "arrojado"} and fi_share >= 90.0:
            recommendations.append(
                {
                    "id": "diversify_portfolio",
                    "severity": "violet",
                    "title": f"Carteira {fi_share:.0f}% em Renda Fixa vs. perfil {prof.profile_type.capitalize()}",
                    "detail": "Veja oportunidades de mercado (FIIs, ETFs e BCB) alinhadas ao seu perfil para diversificar gradualmente.",
                    "action_label": "Ver Oportunidades",
                    "target_page": "investments",
                    "ai_prompt": f"Minha carteira está {fi_share:.0f}% em renda fixa, mas meu perfil é {prof.profile_type}. Qual o primeiro passo seguro para diversificar?",
                }
            )
    if not budgets and len(recommendations) < 3:
        recommendations.append(
            {
                "id": "create_budget",
                "severity": "indigo",
                "title": f"Nenhum plano mensal definido para {month}",
                "detail": "Monte um orçamento baseado na sua média real dos últimos 3 meses para controlar o fluxo do mês.",
                "action_label": "Abrir Plano",
                "target_page": "plan",
            }
        )
    elif over_budget_count > 0 and len(recommendations) < 3:
        recommendations.append(
            {
                "id": "adjust_budget",
                "severity": "amber",
                "title": f"{over_budget_count} categoria(s) acima do teto",
                "detail": "Revise seu Plano Mensal para redistribuir limites ou ajustar metas de aporte.",
                "action_label": "Ajustar Plano",
                "target_page": "plan",
            }
        )
    if pending_review_count > 0 and len(recommendations) < 3:
        recommendations.append(
            {
                "id": "review_tx",
                "severity": "indigo",
                "title": f"Revise {pending_review_count} lançamento(s) pendente(s)",
                "detail": "Categorizar os itens pendentes melhora a precisão dos seus gráficos, do plano e da IA.",
                "action_label": "Revisar agora",
                "target_page": "transactions_review",
            }
        )

    return {
        "month": month,
        "health": {
            "score": score,
            "label": health_label,
            "income": income,
            "expense": expense,
            "free_balance": free_balance,
            "savings_rate": savings_rate,
            "liquid_balance": liquid_balance,
            "open_card_bills": open_card_bills,
            "investments_total": investments_total,
            "liquid_investments_total": liquid_investments_total,
            "monthly_yields": monthly_yields,
            "net_worth": net_worth,
        },
        "decision_cockpit": {
            "safe_free_balance": safe_free_balance,
            "committed_fixed_and_card": round(total_fixed_monthly + open_card_bills, 2),
            "required_goals_monthly": required_goals_monthly,
            "estimated_monthly_yield": yield_est["monthly_net_est"],
            "estimated_daily_yield": yield_est["daily_gross"],
            "earmarked_investments": links_summary["earmarked_total"],
            "free_investments": links_summary["free_total"],
            "card_utilization_pct": card_utilization_pct,
            "recommendations": recommendations[:3],
        },
        "recurring_summary": recurring_summary,
        "accounts": [
            {
                "id": a.id,
                "name": a.name,
                "institution_name": a.institution_name,
                "account_type": a.account_type,
                "current_balance": _to_float(a.current_balance),
                "credit_limit": _to_float(a.credit_limit),
                "closing_day": a.closing_day,
                "due_day": a.due_day,
                "clean_alias": a.clean_alias,
            }
            for a in accounts
        ],
        "debts_summary": {
            "total_balance": total_debt_balance,
            "total_monthly_payment": total_monthly_debt,
            "count": len(debts),
            "items": [
                {
                    "id": d.id,
                    "name": d.name,
                    "creditor_raw": d.creditor_raw,
                    "debt_type": d.debt_type,
                    "total_amount": _to_float(d.total_amount),
                    "remaining_balance": _to_float(d.remaining_balance),
                    "monthly_payment": _to_float(d.monthly_payment),
                    "interest_rate_monthly": _to_float(d.interest_rate_monthly),
                    "remaining_installments": d.remaining_installments,
                    "due_day": d.due_day,
                    "expected_payoff_date": d.expected_payoff_date.isoformat() if d.expected_payoff_date else None,
                }
                for d in debts
            ],
        },
        "alerts": alerts,
        "pending_review_count": pending_review_count,
    }


def build_panel_analytics(db: Session, user_id: int, month: str) -> dict:
    start, end = _month_date_range(month)
    prev_month = _shift_month(month, -1)
    prev_start, prev_end = _month_date_range(prev_month)

    accounts = list(
        db.scalars(select(Account).where(Account.user_id == user_id, Account.is_active.is_(True))).all()
    )
    acc_ids = [a.id for a in accounts]
    cats = {c.id: c for c in db.scalars(select(Category)).all()}

    txs_curr = (
        list(
            db.scalars(
                select(Transaction)
                .where(Transaction.account_id.in_(acc_ids), Transaction.date >= start, Transaction.date <= end)
                .order_by(Transaction.date.asc())
            ).all()
        )
        if acc_ids
        else []
    )
    txs_prev = (
        list(
            db.scalars(
                select(Transaction).where(
                    Transaction.account_id.in_(acc_ids),
                    Transaction.date >= prev_start,
                    Transaction.date <= prev_end,
                )
            ).all()
        )
        if acc_ids
        else []
    )

    # Category breakdown (current vs previous)
    curr_by_cat: dict[str, dict] = {}
    for t in txs_curr:
        if t.type == "expense":
            cname, color = _root_category_name(t.category_id, cats)
            entry = curr_by_cat.setdefault(cname, {"name": cname, "color": color, "total": 0.0})
            entry["total"] += abs(_to_float(t.amount))

    prev_by_cat: dict[str, float] = {}
    for t in txs_prev:
        if t.type == "expense":
            cname, _ = _root_category_name(t.category_id, cats)
            prev_by_cat[cname] = prev_by_cat.get(cname, 0.0) + abs(_to_float(t.amount))

    total_expense = sum(v["total"] for v in curr_by_cat.values())
    category_breakdown = []
    for entry in sorted(curr_by_cat.values(), key=lambda x: x["total"], reverse=True):
        prev_val = round(prev_by_cat.get(entry["name"], 0.0), 2)
        curr_val = round(entry["total"], 2)
        delta_pct = round(((curr_val - prev_val) / prev_val * 100.0), 1) if prev_val > 0 else None
        category_breakdown.append(
            {
                "name": entry["name"],
                "color": entry["color"],
                "value": curr_val,
                "previous_value": prev_val,
                "delta_percent": delta_pct,
                "share_percent": round((curr_val / total_expense * 100.0), 1) if total_expense > 0 else 0.0,
            }
        )

    # Daily cash flow & cumulative balance evolution
    daily_map: dict[str, dict] = {}
    cursor = start
    while cursor <= end:
        key = cursor.isoformat()
        daily_map[key] = {"day": cursor.strftime("%d/%m"), "date": key, "income": 0.0, "expense": 0.0}
        cursor += timedelta(days=1)

    for t in txs_curr:
        key = t.date.isoformat()
        if key not in daily_map:
            continue
        if t.type == "income":
            daily_map[key]["income"] += _to_float(t.amount)
        elif t.type == "expense":
            daily_map[key]["expense"] += abs(_to_float(t.amount))

    running = 0.0
    daily_cash_flow = []
    balance_evolution = []
    for item in daily_map.values():
        inc = round(item["income"], 2)
        exp = round(item["expense"], 2)
        running = round(running + inc - exp, 2)
        daily_cash_flow.append({"day": item["day"], "income": inc, "expense": exp, "net": round(inc - exp, 2)})
        balance_evolution.append({"day": item["day"], "balance": running})

    # 3-month / 6-month trend
    monthly_history = []
    for offset in range(-5, 1):
        m = _shift_month(month, offset)
        ms, me = _month_date_range(m)
        m_txs = (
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
        m_inc = round(sum(_to_float(t.amount) for t in m_txs if t.type == "income"), 2)
        m_exp = round(sum(abs(_to_float(t.amount)) for t in m_txs if t.type == "expense"), 2)
        if m_inc > 0 or m_exp > 0 or offset >= -2:
            monthly_history.append(
                {"month": m, "income": m_inc, "expense": m_exp, "net": round(m_inc - m_exp, 2)}
            )

    prev_income = round(sum(_to_float(t.amount) for t in txs_prev if t.type == "income"), 2)
    prev_expense = round(sum(abs(_to_float(t.amount)) for t in txs_prev if t.type == "expense"), 2)
    curr_income = round(sum(_to_float(t.amount) for t in txs_curr if t.type == "income"), 2)
    curr_expense = round(total_expense, 2)

    return {
        "month": month,
        "previous_month": prev_month,
        "comparison": {
            "current_income": curr_income,
            "previous_income": prev_income,
            "current_expense": curr_expense,
            "previous_expense": prev_expense,
            "expense_delta_percent": round(((curr_expense - prev_expense) / prev_expense * 100.0), 1)
            if prev_expense > 0
            else None,
            "income_delta_percent": round(((curr_income - prev_income) / prev_income * 100.0), 1)
            if prev_income > 0
            else None,
        },
        "category_breakdown": category_breakdown,
        "daily_cash_flow": daily_cash_flow,
        "balance_evolution": balance_evolution,
        "monthly_history": monthly_history,
    }
