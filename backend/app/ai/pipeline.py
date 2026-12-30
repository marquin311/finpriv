import json
import math
import re
import uuid
from datetime import date, timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.ai.prompts import (
    INVESTIGATOR_SYSTEM_PROMPT,
    MEMORY_SYSTEM_PROMPT,
    WRITER_SYSTEM_PROMPT,
)
from app.ai.providers import AIClient
from app.config import settings
from app.models.ai import AiChatMessage, AiMemory
from app.models.investments import InvestorProfile
from app.privacy.sanitizer import (
    CleanCopyService,
    assert_clean_payload,
    normalize_text,
    scrub_pii_text,
)
from app.services.investor_profile import build_investor_profile_view
from app.services.market_data import (
    build_diversification_suggestion,
    fetch_bcb_macro_rates,
    fetch_market_opportunities,
)


def _parse_json_list(raw: str) -> list[dict]:
    cleaned = raw.strip()
    fence = re.search(r"```(?:json)?\s*(\[.*?\])\s*```", cleaned, flags=re.DOTALL)
    if fence:
        cleaned = fence.group(1)
    else:
        bracket = re.search(r"\[.*\]", cleaned, flags=re.DOTALL)
        if bracket:
            cleaned = bracket.group(0)
    try:
        parsed = json.loads(cleaned)
        return parsed if isinstance(parsed, list) else []
    except Exception:
        return []


def _parse_br_amount(text: str) -> float | None:
    """Parse Brazilian amounts like '12000', '12.000', '50.000,00', '250 mil', '300k'."""
    norm = normalize_text(text)
    m_mil = re.search(r"(\d{1,4}(?:[.,]\d{1,2})?)\s*(?:mil|k)\b", norm)
    if m_mil:
        val = float(m_mil.group(1).replace(".", "").replace(",", "."))
        return round(val * 1000.0, 2)

    # Match R$ or standalone large numbers (>= 100)
    m_rs = re.search(r"r\$\s*(\d{1,3}(?:\.\d{3})*(?:,\d{1,2})?|\d+(?:[.,]\d{1,2})?)", norm)
    candidates = [m_rs.group(1)] if m_rs else re.findall(r"\b(\d{1,3}(?:\.\d{3})+(?:,\d{1,2})?|\d{4,7}(?:[.,]\d{1,2})?)\b", norm)
    for raw in candidates:
        s = raw
        if "," in s and "." in s:
            s = s.replace(".", "").replace(",", ".")
        elif "." in s and re.fullmatch(r"\d{1,3}(?:\.\d{3})+", s):
            s = s.replace(".", "")
        elif "," in s:
            s = s.replace(",", ".")
        try:
            num = float(s)
            if num >= 100:
                return round(num, 2)
        except ValueError:
            continue
    return None


def _extract_goal_or_budget_actions(
    sanitized_message: str,
    snapshot,
    ref_month: str,
    registry,
) -> list[dict]:
    """Deterministic Clean-Copy planner proposing ready-to-apply Goal and Budget cards."""
    norm = normalize_text(sanitized_message)
    actions: list[dict] = []

    monthly_savings_est = max(
        300.0,
        round(max(snapshot.summary.net_balance, snapshot.summary.total_income * 0.15), 2),
    )

    # 1. Detect goal / purchase / financing intent
    goal_catalog = [
        (("apartamento", "ape", "ap ", "casa", "imovel", "imóvel"), "Entrada Imóvel", True, 250000.0),
        (("moto", "motocicleta"), "Comprar Moto", False, 12000.0),
        (("carro", "veiculo", "automovel"), "Comprar Carro", False, 50000.0),
        (("viagem", "europa", "intercambio"), "Viagem", False, 15000.0),
        (("casamento",), "Casamento", False, 30000.0),
        (("notebook", "pc ", "computador", "setup"), "Setup / Notebook", False, 5500.0),
        (("curso", "faculdade", "pos ", "mba"), "Educação / Curso", False, 8000.0),
    ]

    wants_goal = any(
        kw in norm
        for kw in ("quero", "meta", "objetivo", "comprar", "financiar", "juntar", "economizar para", "sonho")
    )
    wants_financing = any(kw in norm for kw in ("financiar", "financiamento", "entrada", "parcelar"))

    if wants_goal:
        matched_label = None
        is_property = False
        default_amount = None
        for keywords, label, prop_flag, def_amt in goal_catalog:
            if any(kw in norm for kw in keywords):
                matched_label = label
                is_property = prop_flag
                default_amount = def_amt
                break

        parsed_amount = _parse_br_amount(sanitized_message)
        if matched_label or parsed_amount:
            base_amount = parsed_amount or default_amount or 10000.0
            if wants_financing or is_property:
                down_payment = round(base_amount * 0.20, 2)
                months = max(6, min(120, math.ceil(down_payment / monthly_savings_est)))
                target_dt = (date.today() + timedelta(days=30 * months)).isoformat()
                monthly_sug = round(down_payment / months, 2)
                goal_name = matched_label or "Entrada Financiamento"
                financed = round(base_amount - down_payment, 2)
                desc = (
                    f"Entrada de 20% sobre R$ {base_amount:,.2f} (saldo financiado estimado: R$ {financed:,.2f}). "
                    f"Aporte sugerido: R$ {monthly_sug:,.2f}/mês por ~{months} meses."
                )
                actions.append(
                    {
                        "id": f"goal-{uuid.uuid4().hex[:8]}",
                        "action_type": "create_goal",
                        "title": scrub_pii_text(f"Criar meta: {goal_name}", registry),
                        "description": scrub_pii_text(desc, registry),
                        "payload": {
                            "name": scrub_pii_text(goal_name, registry),
                            "target_amount": down_payment,
                            "current_amount": 0.0,
                            "target_date": target_dt,
                            "monthly_contribution_suggested": monthly_sug,
                            "is_emergency_fund": False,
                            "notes": scrub_pii_text(
                                f"Meta planejada com IA: entrada 20% de R$ {base_amount:,.2f} (financiamento estimado R$ {financed:,.2f}).",
                                registry,
                            ),
                        },
                    }
                )
            else:
                months = max(3, min(84, math.ceil(base_amount / monthly_savings_est)))
                target_dt = (date.today() + timedelta(days=30 * months)).isoformat()
                monthly_sug = round(base_amount / months, 2)
                goal_name = matched_label or "Objetivo Pessoal"
                desc = (
                    f"Valor alvo: R$ {base_amount:,.2f} · Aporte sugerido: R$ {monthly_sug:,.2f}/mês "
                    f"(previsão em ~{months} meses)."
                )
                actions.append(
                    {
                        "id": f"goal-{uuid.uuid4().hex[:8]}",
                        "action_type": "create_goal",
                        "title": scrub_pii_text(f"Criar meta: {goal_name}", registry),
                        "description": scrub_pii_text(desc, registry),
                        "payload": {
                            "name": scrub_pii_text(goal_name, registry),
                            "target_amount": base_amount,
                            "current_amount": 0.0,
                            "target_date": target_dt,
                            "monthly_contribution_suggested": monthly_sug,
                            "is_emergency_fund": False,
                            "notes": scrub_pii_text(
                                f"Meta planejada com IA para compra à vista de R$ {base_amount:,.2f}.",
                                registry,
                            ),
                        },
                    }
                )

    # 2. Detect budget / monthly plan intent (360°: uses 3-month averages + committed future floor!)
    wants_budget = any(
        kw in norm
        for kw in ("orcamento", "plano mensal", "teto por categoria", "montar plano", "monte meu plano", "monte um plano", "definir tetos")
    )
    source_cats = snapshot.avg_3m_by_category or snapshot.summary.top_categories
    if wants_budget and source_cats:
        committed_in_ref = {c.category_name: c.total for c in snapshot.summary.top_categories}
        items = []
        total_planned = 0.0
        for cat in source_cats:
            if cat.category_name in {"Transferências Pix", "Sem categoria", "Rendimentos"}:
                continue
            base_avg = cat.total
            committed_floor = committed_in_ref.get(cat.category_name, 0.0)
            target_raw = max(base_avg * 0.90, committed_floor)
            suggested = max(100.0, round(target_raw / 50.0) * 50.0)
            if suggested < committed_floor:
                suggested = round((committed_floor + 49.0) / 50.0) * 50.0
            items.append({"category_name": cat.category_name, "planned_amount": float(suggested)})
            total_planned += suggested

        if items:
            basis = "média dos últimos 3 meses" if snapshot.avg_3m_by_category else "gastos recentes"
            actions.append(
                {
                    "id": f"budget-{uuid.uuid4().hex[:8]}",
                    "action_type": "upsert_budget",
                    "title": f"Aplicar plano mensal ({len(items)} categorias)",
                    "description": (
                        f"Define tetos mensais em {ref_month} somando R$ {total_planned:,.2f} "
                        f"(baseado na {basis}, respeitando parcelas já comprometidas)."
                    ),
                    "payload": {
                        "month": ref_month,
                        "items": items,
                    },
                }
            )

    return actions


class FinancialAIPipeline:
    """3-role AI pipeline (Investigator -> Writer + Memory) operating strictly over Clean Copy."""

    def __init__(self, client: AIClient | None = None) -> None:
        self.client = client or AIClient()

    async def run_chat(
        self,
        db: Session,
        user_id: int,
        message: str,
        month: str | None = None,
        session_id: str = "default",
        context: str | None = None,
    ) -> dict:
        ref_month = month or date.today().strftime("%Y-%m")
        await fetch_bcb_macro_rates()
        clean_service = CleanCopyService(db, user_id=user_id)

        # 1. Build strictly anonymized Clean Copy snapshot (compact 360° payload)
        snapshot = clean_service.build_snapshot(month=ref_month, tx_limit=60)
        snap_dict = snapshot.model_dump(mode="json")
        invs = snap_dict.get("investments") or []
        active_invs = [i for i in invs if (i.get("current_balance") or 0) > 0]
        if len(active_invs) > 12:
            grouped_map: dict[tuple, dict] = {}
            for i in active_invs:
                key = (
                    i.get("asset_class"),
                    i.get("subtype"),
                    i.get("institution_alias"),
                    i.get("annual_rate"),
                    i.get("rate_type"),
                    i.get("is_liquid"),
                )
                g = grouped_map.get(key)
                if not g:
                    grouped_map[key] = {
                        "asset_class": i.get("asset_class"),
                        "subtype": i.get("subtype"),
                        "institution_alias": i.get("institution_alias"),
                        "annual_rate": i.get("annual_rate"),
                        "rate_type": i.get("rate_type"),
                        "is_liquid": i.get("is_liquid"),
                        "lot_count": 1,
                        "amount_invested": round(i.get("amount_invested") or 0.0, 2),
                        "current_balance": round(i.get("current_balance") or 0.0, 2),
                        "profit_amount": round(i.get("profit_amount") or 0.0, 2),
                    }
                else:
                    g["lot_count"] += 1
                    g["amount_invested"] = round(g["amount_invested"] + (i.get("amount_invested") or 0.0), 2)
                    g["current_balance"] = round(g["current_balance"] + (i.get("current_balance") or 0.0), 2)
                    g["profit_amount"] = round(g["profit_amount"] + (i.get("profit_amount") or 0.0), 2)
            snap_dict["investments"] = sorted(
                grouped_map.values(), key=lambda x: x["current_balance"], reverse=True
            )
            snap_dict["investments_grouped_from_lots"] = len(active_invs)
        else:
            snap_dict["investments"] = active_invs

        prof = db.scalars(
            select(InvestorProfile).where(InvestorProfile.user_id == user_id)
        ).first()
        if prof:
            snap_dict["investor_profile"] = {
                "profile_type": prof.profile_type,
                "score": prof.score,
                "horizon_months": prof.horizon_months,
            }

        snapshot_json = json.dumps(snap_dict, ensure_ascii=False)

        # 2. Sanitize the user's incoming message (prevents PII typed in chat from leaking)
        sanitized_message = clean_service.sanitize_user_text(message)

        # 2b. Attach PII-free live FII/ETF market context on investment/diversification questions
        norm_msg = normalize_text(sanitized_message)
        is_invest_intent = (context == "investments") or any(
            kw in norm_msg
            for kw in (
                "etf", "fii", "fiis", "etfs", "fundo imobiliario", "fundos imobiliarios",
                "diversific", "carteira", "investir", "investimento", "recomend",
                "aporte", "dividendo", "renda variavel", "acao", "acoes",
            )
        )
        if is_invest_intent:
            try:
                view = build_investor_profile_view(db, user_id)
                profile_type = (
                    view["profile"]["profile_type"]
                    if (view.get("has_profile") and view.get("profile"))
                    else "moderado"
                )
                alloc_comp = view.get("allocation_comparison") or []
                underweight = [a["asset_class"] for a in alloc_comp if a.get("status") == "under"]
                if not underweight and not alloc_comp:
                    underweight = ["real_estate", "etf"]
                rates = await fetch_bcb_macro_rates()
                opps = await fetch_market_opportunities(
                    profile_type=profile_type,
                    underweight_classes=underweight,
                    brapi_token=settings.brapi_token,
                    rates=rates,
                )
                fii_etf_refs = []
                for o in opps:
                    if o.get("asset_class") not in {"real_estate", "etf"}:
                        continue
                    fii_etf_refs.append(
                        {
                            "ticker": o.get("ticker"),
                            "asset_class": o.get("asset_class"),
                            "segment": scrub_pii_text(str(o.get("segment") or ""), clean_service.registry),
                            "price": o.get("price"),
                            "change_percent": o.get("change_percent"),
                            "dividend_yield_12m": o.get("dividend_yield_12m"),
                            "last_dividend": o.get("last_dividend"),
                            "helps_diversify": bool(o.get("helps_diversify")),
                            "recommended_for_profile": bool(o.get("recommended_for_profile")),
                        }
                    )
                snap_dict["market_reference_fiis_etfs"] = fii_etf_refs[:12]
                snap_dict["allocation_gaps"] = [
                    {
                        "asset_class": a.get("asset_class"),
                        "actual_percent": a.get("actual_percent"),
                        "target_percent": a.get("target_percent"),
                        "delta_percent": a.get("delta_percent"),
                    }
                    for a in alloc_comp
                ]
                total_bal = sum(float(a.get("actual_value", 0.0)) for a in alloc_comp)
                basket = build_diversification_suggestion(
                    profile_type=profile_type,
                    total_balance=total_bal,
                    allocation_comparison=alloc_comp,
                    live_ideas=opps,
                    contribution_amount=1000.0,
                )
                snap_dict["suggested_basket_example"] = {
                    "contribution_amount": basket["contribution_amount"],
                    "total_allocated": basket["total_allocated"],
                    "estimated_monthly_dividends": basket["estimated_monthly_dividends"],
                    "items": [
                        {
                            "ticker": it["ticker"],
                            "asset_class": it["asset_class"],
                            "shares": it["shares"],
                            "price": it["price"],
                            "estimated_cost": it["estimated_cost"],
                            "dividend_yield_12m": it.get("dividend_yield_12m"),
                        }
                        for it in basket["suggested_items"]
                    ],
                }
                snapshot_json = json.dumps(snap_dict, ensure_ascii=False)
            except Exception:
                pass

        # 3. Extract actionable goal/budget cards from the sanitized prompt + Clean Copy
        proposed_actions = _extract_goal_or_budget_actions(
            sanitized_message=sanitized_message,
            snapshot=snapshot,
            ref_month=ref_month,
            registry=clean_service.registry,
        )

        # 4. Step 1 — Investigator
        ctx_line = f"CONTEXTO_DA_TELA: {context}\n" if context else ""
        investigator_prompt = (
            f"{ctx_line}PERGUNTA_DO_USUARIO: {sanitized_message}\n\n"
            f"COPIA_LIMPA_JSON:\n{snapshot_json}"
        )
        assert_clean_payload(investigator_prompt, clean_service.registry)
        inv_result = await self.client.complete(
            role="investigator",
            system_prompt=INVESTIGATOR_SYSTEM_PROMPT,
            user_prompt=investigator_prompt,
            temperature=0.2,
        )

        # 5. Step 2 — Writer
        writer_prompt = (
            f"PERGUNTA_DO_USUARIO: {sanitized_message}\n\n"
            f"DIAGNOSTICO_INVESTIGADOR: {scrub_pii_text(inv_result.text, clean_service.registry)}"
        )
        assert_clean_payload(writer_prompt, clean_service.registry)
        writer_result = await self.client.complete(
            role="writer",
            system_prompt=WRITER_SYSTEM_PROMPT,
            user_prompt=writer_prompt,
            temperature=0.4,
        )
        final_reply = scrub_pii_text(writer_result.text, clean_service.registry)

        # 6. Step 3 — Memory extractor (long-term PII-free facts)
        existing_memories = [
            {"fact_key": m.fact_key, "content": m.content, "category": m.category}
            for m in snapshot.memories
        ]
        memory_prompt = (
            f"MEMORIAS_ATUAIS: {json.dumps(existing_memories, ensure_ascii=False)}\n"
            f"MENSAGEM_USUARIO: {sanitized_message}\n"
            f"RESPOSTA_ASSISTENTE: {final_reply}"
        )
        assert_clean_payload(memory_prompt, clean_service.registry)
        mem_result = await self.client.complete(
            role="memory",
            system_prompt=MEMORY_SYSTEM_PROMPT,
            user_prompt=memory_prompt,
            temperature=0.1,
        )

        memories_updated = 0
        for item in _parse_json_list(mem_result.text):
            if not isinstance(item, dict) or item.get("action") != "upsert":
                continue
            fact_key = re.sub(r"[^a-z0-9_]+", "_", str(item.get("fact_key", "")).lower()).strip("_")[:100]
            raw_content = str(item.get("content", "")).strip()
            category = str(item.get("category", "general")).strip()
            if category not in {"preference", "goal", "debt_strategy", "budget_rule", "general"}:
                category = "general"
            if not fact_key or len(raw_content) < 4:
                continue

            clean_content = scrub_pii_text(raw_content, clean_service.registry)
            try:
                assert_clean_payload(clean_content, clean_service.registry)
            except Exception:
                continue

            existing = db.scalars(select(AiMemory).where(AiMemory.fact_key == fact_key)).first()
            if existing:
                existing.content = clean_content
                existing.category = category
                existing.is_active = True
            else:
                db.add(
                    AiMemory(
                        fact_key=fact_key,
                        content=clean_content,
                        category=category,
                        confidence=0.9,
                        is_active=True,
                    )
                )
            memories_updated += 1

        # Save sanitized chat history
        provider_label = f"inv:{inv_result.provider_used} | wri:{writer_result.provider_used} | mem:{mem_result.provider_used}"
        db.add(
            AiChatMessage(
                session_id=session_id,
                role="user",
                content=sanitized_message,
                clean_copy_verified=True,
            )
        )
        db.add(
            AiChatMessage(
                session_id=session_id,
                role="assistant",
                content=final_reply,
                investigator_summary=scrub_pii_text(inv_result.text, clean_service.registry),
                provider_used=provider_label,
                clean_copy_verified=True,
            )
        )
        db.commit()

        return {
            "reply": final_reply,
            "investigator_summary": scrub_pii_text(inv_result.text, clean_service.registry),
            "clean_copy_verified": True,
            "provider_used": provider_label,
            "memories_updated": memories_updated,
            "month": ref_month,
            "proposed_actions": proposed_actions,
        }
