from datetime import date, timedelta
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import httpx
import pytest
from sqlalchemy import select

from app.ai.pipeline import _extract_goal_or_budget_actions
from app.models.finance import Account, Category, Transaction
from app.models.investments import GoalInvestmentLink, Investment, InvestmentSnapshot
from app.models.planning import Budget, Goal
from app.models.user import User
from app.privacy.sanitizer import CleanCopyService, assert_clean_payload
from app.services.market_data import (
    DEFAULT_MACRO_RATES,
    _BCB_CACHE,
    _OPPS_CACHE,
    _compute_dy_from_brapi,
    build_diversification_suggestion,
    estimate_portfolio_yields,
    fetch_bcb_macro_rates,
    fetch_market_opportunities,
    record_investment_snapshot,
)
from app.services import market_data as md_module


def _get_or_create_user(db_session) -> User:
    user = db_session.scalars(select(User)).first()
    assert user is not None
    return user


def _auth_headers(client) -> dict:
    resp = client.post(
        "/api/v1/auth/login",
        json={"email": "admin@finpriv.local", "password": "FinPriv@2026!"},
    )
    assert resp.status_code == 200
    return {}


def test_goal_and_budget_delete_endpoints(client, db_session):
    _auth_headers(client)
    # Create & delete goal
    g_resp = client.post(
        "/api/v1/goals",
        json={"name": "Meta Temporaria", "target_amount": 5000, "current_amount": 100},
    )
    assert g_resp.status_code == 201
    goal_id = g_resp.json()["id"]
    del_g = client.delete(f"/api/v1/goals/{goal_id}")
    assert del_g.status_code == 200
    goals_list = client.get("/api/v1/goals").json()["items"]
    assert all(g["id"] != goal_id for g in goals_list)

    # Create budgets for 2027-02 and delete one + clear month
    cats = [c for c in db_session.scalars(select(Category).where(Category.type == "expense", Category.parent_id.is_(None))).all()]
    assert len(cats) >= 2
    assert client.put("/api/v1/budgets", json={"month": "2027-02", "category_id": cats[0].id, "planned_amount": 600}).status_code == 200
    assert client.put("/api/v1/budgets", json={"month": "2027-02", "category_id": cats[1].id, "planned_amount": 400}).status_code == 200

    b_data = client.get("/api/v1/budgets?month=2027-02").json()
    assert len(b_data["items"]) == 2
    assert "month_equation" in b_data

    first_id = b_data["items"][0]["id"]
    assert client.delete(f"/api/v1/budgets/{first_id}").status_code == 200
    assert len(client.get("/api/v1/budgets?month=2027-02").json()["items"]) == 1

    cleared = client.delete("/api/v1/budgets?month=2027-02")
    assert cleared.status_code == 200
    assert cleared.json()["deleted"] == 1
    assert len(client.get("/api/v1/budgets?month=2027-02").json()["items"]) == 0


def test_goal_investment_links_and_no_double_counting(client, db_session):
    _auth_headers(client)
    user = _get_or_create_user(db_session)

    # Create a liquid CDB investment of R$ 10.000
    inv_resp = client.post(
        "/api/v1/investments",
        json={
            "name": "CDB Liquidez Diaria",
            "institution_raw": "Banco Teste Invest",
            "asset_class": "fixed_income",
            "subtype": "CDB",
            "amount_invested": 9500,
            "current_balance": 10000,
            "annual_rate": 102,
            "rate_type": "CDI",
            "is_liquid": True,
        },
    )
    assert inv_resp.status_code == 201
    inv_id = inv_resp.json()["id"]

    # Create a custom goal and link R$ 3.000 of the CDB
    g_resp = client.post(
        "/api/v1/goals",
        json={"name": "Comprar Moto", "target_amount": 12000, "current_amount": 500},
    )
    goal_id = g_resp.json()["id"]
    lnk_resp = client.post(
        f"/api/v1/goals/{goal_id}/links",
        json={"investment_id": inv_id, "allocated_amount": 3000},
    )
    assert lnk_resp.status_code == 201

    goals_payload = client.get("/api/v1/goals").json()
    moto = next(g for g in goals_payload["items"] if g["id"] == goal_id)
    assert moto["linked_investments_total"] == 3000.0
    assert moto["effective_current_amount"] == 3500.0
    assert goals_payload["portfolio_earmarked_total"] >= 3000.0
    assert goals_payload["portfolio_free_total"] >= 7000.0

    # Emergency fund should NOT double-count the R$ 3.000 already earmarked to Comprar Moto
    ef_resp = client.post(
        "/api/v1/goals",
        json={
            "name": "Reserva de Emergência",
            "is_emergency_fund": True,
            "emergency_months_target": 6,
            "target_amount": 15000,
            "current_amount": 0,
        },
    )
    ef_id = ef_resp.json()["id"]
    goals_after = client.get("/api/v1/goals").json()
    ef = next(g for g in goals_after["items"] if g["id"] == ef_id)
    total_liquid = goals_after["liquid_investments_total"]
    assert abs(ef["liquid_investments_included"] - (total_liquid - 3000.0)) < 0.01

    # Unlink removes earmark
    link_id = moto["linked_investments"][0]["link_id"]
    assert client.delete(f"/api/v1/goals/{goal_id}/links/{link_id}").status_code == 200
    moto_after = next(g for g in client.get("/api/v1/goals").json()["items"] if g["id"] == goal_id)
    assert moto_after["linked_investments_total"] == 0.0


def test_yield_estimation_and_snapshot_upsert(db_session):
    user = _get_or_create_user(db_session)
    cdb = Investment(
        user_id=user.id,
        name="CDB 102%",
        institution_raw="Corretora Secreta",
        clean_institution_alias="Corretora_A",
        asset_class="fixed_income",
        subtype="CDB",
        amount_invested=Decimal("10000.00"),
        current_balance=Decimal("10000.00"),
        profit_amount=Decimal("0.00"),
        annual_rate=Decimal("102.00"),
        rate_type="CDI",
        is_liquid=True,
        is_active=True,
    )
    ipca = Investment(
        user_id=user.id,
        name="Tesouro IPCA+",
        institution_raw="Corretora Secreta",
        clean_institution_alias="Corretora_A",
        asset_class="fixed_income",
        subtype="TREASURY",
        amount_invested=Decimal("5000.00"),
        current_balance=Decimal("5000.00"),
        profit_amount=Decimal("0.00"),
        annual_rate=Decimal("6.50"),
        rate_type="IPCA",
        is_liquid=False,
        is_active=True,
    )
    db_session.add_all([cdb, ipca])
    db_session.commit()

    est = estimate_portfolio_yields(
        [cdb, ipca],
        rates={"selic_annual": 14.25, "cdi_annual": 14.15, "ipca_12m": 4.85, "source": "bcb"},
    )
    assert est["daily_gross"] > 0
    assert est["weekly_gross"] > est["daily_gross"]
    assert est["monthly_gross"] > est["weekly_gross"]
    assert est["annual_gross"] > est["monthly_gross"]
    assert 0 < est["monthly_net_est"] < est["monthly_gross"]

    today = date.today()
    s1 = record_investment_snapshot(db_session, user.id, snapshot_date=today)
    s2 = record_investment_snapshot(db_session, user.id, snapshot_date=today)
    assert s1.id == s2.id
    assert float(s2.total_balance) >= 15000.0


@pytest.mark.asyncio
async def test_market_data_fallback_on_network_error():
    md_module._BCB_CACHE = None
    md_module._OPPS_CACHE.clear()

    with patch("app.services.market_data.httpx.AsyncClient.get", new_callable=AsyncMock) as mock_get:
        mock_get.side_effect = httpx.ConnectError("offline")
        rates = await fetch_bcb_macro_rates()
        assert rates["source"] == "fallback"
        assert rates["cdi_annual"] == DEFAULT_MACRO_RATES["cdi_annual"]

        opps = await fetch_market_opportunities(
            profile_type="moderado",
            underweight_classes=["real_estate", "etf"],
            brapi_token="",
            rates=rates,
        )
        assert len(opps) > 0
        assert any(o["helps_diversify"] for o in opps)


def test_clean_copy_360_zero_pii_and_future_month_budget_action(db_session):
    user = _get_or_create_user(db_session)
    acc = db_session.scalars(select(Account).where(Account.user_id == user.id)).first()
    cat_food = db_session.scalars(select(Category).where(Category.name == "Alimentação")).first()
    assert acc is not None and cat_food is not None

    # Add a future transaction in 2027-01 so only 1 category exists in that future month
    db_session.add(
        Transaction(
            account_id=acc.id,
            date=date(2027, 1, 15),
            amount=Decimal("-250.00"),
            type="expense",
            description_raw="Pix enviado - Joao Carlos Mendes CPF 123.456.789-00",
            counterparty_name="Joao Carlos Mendes",
            counterparty_document="123.456.789-00",
            category_id=cat_food.id,
            categorization_source="manual",
            categorization_confidence=1.0,
            needs_review=False,
        )
    )
    db_session.commit()

    clean = CleanCopyService(db_session, user_id=user.id)
    snapshot = clean.build_snapshot(month="2027-01", tx_limit=50)
    payload = snapshot.model_dump(mode="json")

    assert "next_month_preview" in payload
    assert "avg_3m_by_category" in payload
    assert "recurring_summary" in payload
    assert "portfolio_yields" in payload
    assert "goals_monthly_commitment" in payload
    # Mandatory zero-PII gate on full 360° snapshot
    assert_clean_payload(payload, clean.registry)

    # Budget planner on future month 2027-01 should use 3m averages (multiple categories, not just 1!)
    actions = _extract_goal_or_budget_actions(
        sanitized_message="Monte um plano de orçamento mensal para 2027-01",
        snapshot=snapshot,
        ref_month="2027-01",
        registry=clean.registry,
    )
    assert len(actions) == 1
    assert actions[0]["action_type"] == "upsert_budget"
    assert len(actions[0]["payload"]["items"]) >= 3


def test_compute_dy_from_brapi_trailing_12m():
    today = date.today()
    recent = (today - timedelta(days=30)).isoformat() + "T03:00:00.000Z"
    older = (today - timedelta(days=60)).isoformat() + "T03:00:00.000Z"
    stale = (today - timedelta(days=400)).isoformat() + "T03:00:00.000Z"
    item = {
        "regularMarketPrice": 100.0,
        "dividendsData": {
            "cashDividends": [
                {"paymentDate": recent, "rate": 1.00},
                {"paymentDate": older, "rate": 1.00},
                {"paymentDate": stale, "rate": 5.00},
            ]
        },
    }
    dy, last_div = _compute_dy_from_brapi(item)
    assert dy == 2.0
    assert last_div == 1.0


def test_diversification_suggestion_builds_whole_share_basket():
    ideas = [
        {"ticker": "MXRF11", "name": "Maxi Renda FII", "asset_class": "real_estate", "asset_class_label": "FIIs", "segment": "Papel", "price": 10.0, "dividend_yield_12m": 11.5, "last_dividend": 0.10, "recommended_for_profile": True},
        {"ticker": "HGLG11", "name": "CSHG Logistica FII", "asset_class": "real_estate", "asset_class_label": "FIIs", "segment": "Logística", "price": 150.0, "dividend_yield_12m": 9.2, "last_dividend": 1.15, "recommended_for_profile": True},
        {"ticker": "BOVA11", "name": "iShares Ibovespa ETF", "asset_class": "etf", "asset_class_label": "ETFs", "segment": "Brasil · Ibovespa", "price": 160.0, "dividend_yield_12m": None, "last_dividend": None, "recommended_for_profile": True},
        {"ticker": "IVVB11", "name": "iShares S&P 500 ETF", "asset_class": "etf", "asset_class_label": "ETFs", "segment": "EUA · S&P 500", "price": 450.0, "dividend_yield_12m": None, "last_dividend": None, "recommended_for_profile": True},
    ]
    alloc = [
        {"asset_class": "fixed_income", "label": "Renda Fixa", "actual_percent": 100.0, "target_percent": 55.0},
        {"asset_class": "real_estate", "label": "FIIs", "actual_percent": 0.0, "target_percent": 25.0},
        {"asset_class": "etf", "label": "ETFs", "actual_percent": 0.0, "target_percent": 20.0},
    ]
    plan = build_diversification_suggestion(
        profile_type="moderado",
        total_balance=16000.0,
        allocation_comparison=alloc,
        live_ideas=ideas,
        contribution_amount=1000.0,
    )
    assert plan["total_allocated"] > 0
    assert plan["total_allocated"] <= 1000.0
    assert plan["estimated_monthly_dividends"] > 0
    assert all(i["shares"] >= 1 for i in plan["suggested_items"])
    tickers = {i["ticker"] for i in plan["suggested_items"]}
    assert any(t in {"MXRF11", "HGLG11"} for t in tickers)
    assert any(t in {"BOVA11", "IVVB11"} for t in tickers)


def test_profile_contribution_and_market_search_endpoints(client):
    _auth_headers(client)
    # Submit profile quiz first
    q_resp = client.post(
        "/api/v1/investments/profile/quiz",
        json={"answers": {"reaction_drop": 2, "main_goal": 2, "time_horizon": 2, "experience": 2, "emergency_status": 2}},
    )
    assert q_resp.status_code == 200

    mock_resp = httpx.Response(
        200,
        json={
            "results": [
                {
                    "symbol": "HGLG11",
                    "shortName": "CSHG LOG FII",
                    "regularMarketPrice": 150.0,
                    "regularMarketChangePercent": 0.5,
                    "fiftyTwoWeekLow": 140.0,
                    "fiftyTwoWeekHigh": 165.0,
                    "dividendsData": {"cashDividends": []},
                }
            ]
        },
    )
    with patch("app.services.market_data.httpx.AsyncClient.get", new_callable=AsyncMock, return_value=mock_resp):
        p_resp = client.get("/api/v1/investments/profile?contribution=1500")
        assert p_resp.status_code == 200
        data = p_resp.json()
        assert "diversification_plan" in data
        assert data["diversification_plan"]["contribution_amount"] == 1500.0

        s_resp = client.get("/api/v1/investments/market/search?q=HGLG11")
        assert s_resp.status_code == 200
        s_data = s_resp.json()
        assert s_data["query"] == "HGLG11"
        assert len(s_data["items"]) >= 1
        assert s_data["items"][0]["ticker"] == "HGLG11"


@pytest.mark.asyncio
async def test_ai_pipeline_injects_fiis_etfs_clean_copy(db_session):
    from app.ai.pipeline import FinancialAIPipeline
    from app.ai.providers import AIClient, RoleCallResult

    user = _get_or_create_user(db_session)
    captured_prompts: list[str] = []

    class CapturingClient(AIClient):
        async def complete(self, role, system_prompt, user_prompt, temperature=0.2):
            captured_prompts.append(user_prompt)
            if role == "memory":
                return RoleCallResult(text="[]", provider_used="mock", model_used="mock")
            return RoleCallResult(text="Sugestão educativa de FIIs e ETFs.", provider_used="mock", model_used="mock")

    pipeline = FinancialAIPipeline(client=CapturingClient())
    with patch(
        "app.ai.pipeline.fetch_market_opportunities",
        new_callable=AsyncMock,
        return_value=[
            {
                "ticker": "MXRF11",
                "asset_class": "real_estate",
                "segment": "Papel (CRI)",
                "price": 9.0,
                "change_percent": 0.2,
                "dividend_yield_12m": 11.4,
                "last_dividend": 0.09,
                "helps_diversify": True,
                "recommended_for_profile": True,
                "name": "Maxi Renda FII",
                "asset_class_label": "FIIs",
            },
            {
                "ticker": "IVVB11",
                "asset_class": "etf",
                "segment": "EUA · S&P 500",
                "price": 470.0,
                "change_percent": 0.3,
                "dividend_yield_12m": None,
                "last_dividend": None,
                "helps_diversify": True,
                "recommended_for_profile": True,
                "name": "iShares S&P 500 ETF",
                "asset_class_label": "ETFs",
            },
        ],
    ):
        res = await pipeline.run_chat(
            db=db_session,
            user_id=user.id,
            message="Me recomende ETFs e FIIs para diversificar minha carteira",
            context="investments",
        )
    assert res["clean_copy_verified"] is True
    assert captured_prompts
    assert "market_reference_fiis_etfs" in captured_prompts[0]
    assert "MXRF11" in captured_prompts[0]
    assert "IVVB11" in captured_prompts[0]
