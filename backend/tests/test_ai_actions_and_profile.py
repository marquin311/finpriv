import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.pipeline import FinancialAIPipeline
from app.ai.providers import AIClient, RoleCallResult
from app.models.ai import AiMemory
from app.models.investments import InvestorProfile
from app.models.planning import Budget, Goal
from app.privacy.sanitizer import normalize_text


class StaticAIClient(AIClient):
    async def complete(self, role, system_prompt, user_prompt, temperature=0.2):
        if role == "investigator":
            return RoleCallResult("Diagnóstico ok.", "static-mock", "mock")
        if role == "writer":
            return RoleCallResult("Plano pronto! Confirme no card abaixo.", "static-mock", "mock")
        return RoleCallResult("[]", "static-mock", "mock")


@pytest.mark.asyncio
async def test_ai_proposes_and_applies_goal_for_moto_and_financing(
    auth_client: TestClient, db_session: Session
):
    pipeline = FinancialAIPipeline(client=StaticAIClient())

    res_moto = await pipeline.run_chat(
        db_session,
        user_id=1,
        message="Quero comprar uma moto de R$ 12.000",
        context="goals",
    )
    assert len(res_moto["proposed_actions"]) >= 1
    goal_action = next(a for a in res_moto["proposed_actions"] if a["action_type"] == "create_goal")
    assert goal_action["payload"]["target_amount"] == 12000.0
    assert "moto" in normalize_text(goal_action["payload"]["name"])

    apply_resp = auth_client.post(
        "/api/v1/ai/actions/apply",
        json={"action_type": goal_action["action_type"], "payload": goal_action["payload"]},
    )
    assert apply_resp.status_code == 200
    saved = db_session.get(Goal, apply_resp.json()["created_id"])
    assert saved is not None
    assert float(saved.target_amount) == 12000.0

    # Financing intent -> 20% down payment goal
    res_fin = await pipeline.run_chat(
        db_session,
        user_id=1,
        message="Quero financiar um apartamento de R$ 250.000",
        context="goals",
    )
    fin_action = next(a for a in res_fin["proposed_actions"] if a["action_type"] == "create_goal")
    assert fin_action["payload"]["target_amount"] == 50000.0


@pytest.mark.asyncio
async def test_ai_proposes_and_applies_monthly_budget_plan(
    auth_client: TestClient, db_session: Session
):
    pipeline = FinancialAIPipeline(client=StaticAIClient())
    res = await pipeline.run_chat(
        db_session,
        user_id=1,
        message="Monte meu plano de orçamento mensal",
        context="plan",
    )
    budget_action = next(a for a in res["proposed_actions"] if a["action_type"] == "upsert_budget")
    assert len(budget_action["payload"]["items"]) > 0

    apply_resp = auth_client.post(
        "/api/v1/ai/actions/apply",
        json={"action_type": budget_action["action_type"], "payload": budget_action["payload"]},
    )
    assert apply_resp.status_code == 200
    assert apply_resp.json()["count"] > 0
    rows = list(db_session.scalars(select(Budget)).all())
    assert len(rows) > 0


def test_investor_profile_quiz_scores_all_profiles_and_syncs_memory(
    auth_client: TestClient, db_session: Session
):
    cases = [
        (1, "conservador"),
        (2, "moderado"),
        (3, "arrojado"),
    ]
    for ans_val, expected_type in cases:
        resp = auth_client.post(
            "/api/v1/investments/profile/quiz",
            json={
                "answers": {
                    "reaction_drop": ans_val,
                    "main_goal": ans_val,
                    "time_horizon": ans_val,
                    "experience": ans_val,
                    "emergency_status": ans_val,
                }
            },
        )
        assert resp.status_code == 200, resp.text
        data = resp.json()
        assert data["has_profile"] is True
        assert data["profile"]["profile_type"] == expected_type
        assert len(data["opportunities"]) >= 3
        assert len(data["allocation_comparison"]) >= 1

    saved_prof = db_session.scalars(
        select(InvestorProfile).where(InvestorProfile.user_id == 1)
    ).first()
    assert saved_prof is not None and saved_prof.profile_type == "arrojado"

    mem = db_session.scalars(
        select(AiMemory).where(AiMemory.fact_key == "perfil_investidor")
    ).first()
    assert mem is not None
    assert "arrojado" in normalize_text(mem.content)
