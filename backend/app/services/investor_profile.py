import json
from datetime import datetime, timezone

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.ai import AiMemory
from app.models.investments import Investment, InvestorProfile
from app.privacy.sanitizer import _to_float

CLASS_LABELS: dict[str, tuple[str, str]] = {
    "fixed_income": ("Renda Fixa", "#10B981"),
    "real_estate": ("FIIs", "#F59E0B"),
    "etf": ("ETFs", "#06B6D4"),
    "equity": ("Ações", "#8B5CF6"),
    "mutual_fund": ("Fundos", "#3B82F6"),
    "crypto": ("Cripto", "#F97316"),
}

QUIZ_QUESTIONS: list[dict] = [
    {
        "id": "reaction_drop",
        "question": "Se seus investimentos caíssem 15% em um mês, o que você faria?",
        "options": [
            {"value": 1, "label": "Resgataria tudo para evitar perder mais"},
            {"value": 2, "label": "Manteria a calma e aguardaria recuperar"},
            {"value": 3, "label": "Aproveitaria para aportar mais barato"},
        ],
    },
    {
        "id": "main_goal",
        "question": "Qual é o seu principal objetivo ao investir hoje?",
        "options": [
            {"value": 1, "label": "Proteger meu dinheiro e ter segurança"},
            {"value": 2, "label": "Equilibrar segurança com crescimento"},
            {"value": 3, "label": "Maximizar o retorno no longo prazo"},
        ],
    },
    {
        "id": "time_horizon",
        "question": "Por quanto tempo pretende deixar a maior parte investida?",
        "options": [
            {"value": 1, "label": "Menos de 1 ano"},
            {"value": 2, "label": "Entre 1 e 5 anos"},
            {"value": 3, "label": "Mais de 5 anos"},
        ],
    },
    {
        "id": "experience",
        "question": "Qual sua experiência com renda variável (ações, FIIs, ETFs)?",
        "options": [
            {"value": 1, "label": "Nenhuma ou muito pouca"},
            {"value": 2, "label": "Já invisto ou conheço o básico"},
            {"value": 3, "label": "Invisto com frequência e aceito volatilidade"},
        ],
    },
    {
        "id": "emergency_status",
        "question": "Como está sua Reserva de Emergência (6 meses de gastos)?",
        "options": [
            {"value": 1, "label": "Ainda estou começando a montar"},
            {"value": 2, "label": "Parcialmente formada (2 a 5 meses)"},
            {"value": 3, "label": "Completa (6 meses ou mais)"},
        ],
    },
]

PROFILE_META: dict[str, dict] = {
    "conservador": {
        "label": "Seguro (Conservador)",
        "color": "#10B981",
        "summary": "Prioriza preservação de capital, previsibilidade e alta liquidez.",
        "targets": {
            "fixed_income": 85.0,
            "real_estate": 10.0,
            "etf": 5.0,
            "equity": 0.0,
            "mutual_fund": 0.0,
            "crypto": 0.0,
        },
    },
    "moderado": {
        "label": "Moderado",
        "color": "#06B6D4",
        "summary": "Busca equilíbrio entre renda fixa previsível e renda variável geradora de renda.",
        "targets": {
            "fixed_income": 55.0,
            "real_estate": 20.0,
            "etf": 15.0,
            "equity": 10.0,
            "mutual_fund": 0.0,
            "crypto": 0.0,
        },
    },
    "arrojado": {
        "label": "Risco (Arrojado)",
        "color": "#8B5CF6",
        "summary": "Aceita maior volatilidade no curto prazo em busca de crescimento patrimonial acelerado.",
        "targets": {
            "fixed_income": 25.0,
            "real_estate": 20.0,
            "etf": 25.0,
            "equity": 20.0,
            "mutual_fund": 0.0,
            "crypto": 10.0,
        },
    },
}

OPPORTUNITIES_BY_PROFILE: dict[str, list[dict]] = {
    "conservador": [
        {
            "id": "cons_selic",
            "title": "Tesouro Selic / CDB Liquidez Diária (100%+ CDI)",
            "asset_class": "fixed_income",
            "risk_level": "Muito baixo",
            "liquidity": "D+0 / D+1",
            "tax_info": "IR regressivo (22,5% a 15%)",
            "why_it_fits": "Base ideal para Reserva de Emergência e objetivos de curto prazo (ex.: moto ou entrada).",
            "ai_prompt": "Tenho perfil conservador. Quanto devo manter em Tesouro Selic / CDB de liquidez diária considerando meus gastos e metas?",
        },
        {
            "id": "cons_lci_lca",
            "title": "LCI / LCA de Bancos Sólidos",
            "asset_class": "fixed_income",
            "risk_level": "Baixo",
            "liquidity": "No vencimento (9 a 24m)",
            "tax_info": "Isento de IR para PF",
            "why_it_fits": "Aumenta o retorno líquido sem abrir mão da proteção do FGC (até R$ 250 mil por instituição).",
            "ai_prompt": "Como encaixar LCI e LCA isentas de IR na minha carteira conservadora sem comprometer minha liquidez?",
        },
        {
            "id": "cons_ipca",
            "title": "Tesouro IPCA+ (Médio Prazo)",
            "asset_class": "fixed_income",
            "risk_level": "Baixo a médio",
            "liquidity": "D+1 (sujeito a marcação)",
            "tax_info": "IR regressivo",
            "why_it_fits": "Protege seu poder de compra contra inflação para metas de 2 a 5 anos.",
            "ai_prompt": "Vale a pena adicionar Tesouro IPCA+ na minha carteira atual para proteger contra inflação?",
        },
    ],
    "moderado": [
        {
            "id": "mod_fii",
            "title": "FIIs de Tijolo e Papel (Renda Mensal)",
            "asset_class": "real_estate",
            "risk_level": "Médio",
            "liquidity": "D+2 (Bolsa)",
            "tax_info": "Rendimentos isentos de IR",
            "why_it_fits": "Gera fluxo mensal recorrente em proventos para reinvestir ou reforçar metas.",
            "ai_prompt": "Tenho perfil moderado. Analise minha alocação atual e diga quanto faz sentido ter em FIIs para renda mensal.",
        },
        {
            "id": "mod_etf",
            "title": "ETFs de Índice Amplo (Brasil & Global)",
            "asset_class": "etf",
            "risk_level": "Médio",
            "liquidity": "D+2 (Bolsa)",
            "tax_info": "IR 15% sobre ganho na venda",
            "why_it_fits": "Diversificação automática em dezenas ou centenas de empresas com baixo custo.",
            "ai_prompt": "Como diversificar minha carteira moderada usando ETFs de índice amplo e dolarizados?",
        },
        {
            "id": "mod_rf_ipca",
            "title": "CDBs / Tesouro IPCA+ e Pós-Fixados",
            "asset_class": "fixed_income",
            "risk_level": "Baixo",
            "liquidity": "Mista (D+0 a vencimento)",
            "tax_info": "IR regressivo / LCI isenta",
            "why_it_fits": "Mantém mais da metade da carteira protegida e pronta para oportunidades.",
            "ai_prompt": "Qual o equilíbrio ideal entre renda fixa líquida e travada na minha carteira moderada?",
        },
    ],
    "arrojado": [
        {
            "id": "arr_equity",
            "title": "Ações de Crescimento e Dividendos",
            "asset_class": "equity",
            "risk_level": "Alto",
            "liquidity": "D+2 (Bolsa)",
            "tax_info": "Isento até R$ 20k/mês em vendas",
            "why_it_fits": "Maior potencial de multiplicação de patrimônio no horizonte acima de 5 anos.",
            "ai_prompt": "Tenho perfil arrojado. Como equilibrar minha exposição em ações com minha reserva de emergência?",
        },
        {
            "id": "arr_etf_global",
            "title": "ETFs Globais (ex.: S&P 500 / Mundo)",
            "asset_class": "etf",
            "risk_level": "Médio a alto",
            "liquidity": "D+2",
            "tax_info": "15% sobre ganho",
            "why_it_fits": "Exposição a dólar e inovação global com gestão passiva e taxa mínima.",
            "ai_prompt": "Quanto da minha carteira arrojada devo alocar em ETFs globais considerando minha posição atual?",
        },
        {
            "id": "arr_crypto",
            "title": "Criptoativos (fatia controlada 5%–10%)",
            "asset_class": "crypto",
            "risk_level": "Muito alto",
            "liquidity": "24/7",
            "tax_info": "Regras próprias de ganho de capital",
            "why_it_fits": "Pequena parcela assimétrica para potencializar ganhos sem comprometer o patrimônio principal.",
            "ai_prompt": "Quais cuidados devo ter ao manter uma fatia pequena de criptoativos em uma carteira arrojada?",
        },
    ],
}


def score_quiz(answers: dict[str, int]) -> tuple[str, int, int]:
    total = 0
    for q in QUIZ_QUESTIONS:
        val = int(answers.get(q["id"], 2))
        total += max(1, min(3, val))
    if total <= 8:
        return "conservador", total, 12
    if total <= 12:
        return "moderado", total, 36
    return "arrojado", total, 60


def upsert_investor_profile(db: Session, user_id: int, answers: dict[str, int]) -> InvestorProfile:
    profile_type, score, horizon_months = score_quiz(answers)
    existing = db.scalars(
        select(InvestorProfile).where(InvestorProfile.user_id == user_id)
    ).first()
    now = datetime.now(timezone.utc)
    if existing:
        existing.profile_type = profile_type
        existing.score = score
        existing.horizon_months = horizon_months
        existing.answers_json = json.dumps(answers)
        existing.updated_at = now
        prof = existing
    else:
        prof = InvestorProfile(
            user_id=user_id,
            profile_type=profile_type,
            score=score,
            horizon_months=horizon_months,
            answers_json=json.dumps(answers),
            updated_at=now,
        )
        db.add(prof)

    # Sync PII-free preference to AI Memory so the assistant adapts to the user's profile
    meta = PROFILE_META[profile_type]
    mem = db.scalars(select(AiMemory).where(AiMemory.fact_key == "perfil_investidor")).first()
    mem_text = f"Perfil de investidor: {meta['label']} (score {score}/15, horizonte ~{horizon_months} meses)."
    if mem:
        mem.content = mem_text
        mem.category = "preference"
        mem.is_active = True
    else:
        db.add(
            AiMemory(
                fact_key="perfil_investidor",
                content=mem_text,
                category="preference",
                confidence=1.0,
                is_active=True,
            )
        )

    db.commit()
    db.refresh(prof)
    return prof


def build_investor_profile_view(db: Session, user_id: int) -> dict:
    prof = db.scalars(
        select(InvestorProfile).where(InvestorProfile.user_id == user_id)
    ).first()
    invs = list(
        db.scalars(
            select(Investment).where(Investment.user_id == user_id, Investment.is_active.is_(True))
        ).all()
    )
    total_bal = sum(_to_float(i.current_balance) for i in invs)
    actual_by_cls: dict[str, float] = {}
    for i in invs:
        actual_by_cls[i.asset_class] = actual_by_cls.get(i.asset_class, 0.0) + _to_float(i.current_balance)

    active_type = prof.profile_type if prof else None
    allocation_comparison = []
    opportunities = []
    if active_type and active_type in PROFILE_META:
        meta = PROFILE_META[active_type]
        for cls_key, (label, color) in CLASS_LABELS.items():
            target_pct = float(meta["targets"].get(cls_key, 0.0))
            actual_val = round(actual_by_cls.get(cls_key, 0.0), 2)
            actual_pct = round((actual_val / total_bal * 100.0), 1) if total_bal > 0 else 0.0
            if target_pct == 0 and actual_pct == 0:
                continue
            delta = round(actual_pct - target_pct, 1)
            status = "under" if delta < -5 else ("over" if delta > 5 else "ok")
            allocation_comparison.append(
                {
                    "asset_class": cls_key,
                    "label": label,
                    "color": color,
                    "actual_value": actual_val,
                    "actual_percent": actual_pct,
                    "target_percent": target_pct,
                    "delta_percent": delta,
                    "status": status,
                }
            )
        # Prioritize opportunities for underweight classes first
        underweight = {a["asset_class"] for a in allocation_comparison if a["status"] == "under"}
        raw_opps = OPPORTUNITIES_BY_PROFILE[active_type]
        opportunities = sorted(
            [
                {
                    **o,
                    "asset_class_label": CLASS_LABELS.get(o["asset_class"], ("Outros", "#64748B"))[0],
                    "asset_class_color": CLASS_LABELS.get(o["asset_class"], ("Outros", "#64748B"))[1],
                    "priority": o["asset_class"] in underweight,
                }
                for o in raw_opps
            ],
            key=lambda x: (not x["priority"]),
        )

    return {
        "has_profile": prof is not None,
        "profile": {
            "profile_type": prof.profile_type,
            "label": PROFILE_META[prof.profile_type]["label"],
            "color": PROFILE_META[prof.profile_type]["color"],
            "summary": PROFILE_META[prof.profile_type]["summary"],
            "score": prof.score,
            "horizon_months": prof.horizon_months,
            "updated_at": prof.updated_at.isoformat(),
        }
        if prof
        else None,
        "questions": QUIZ_QUESTIONS,
        "allocation_comparison": allocation_comparison,
        "opportunities": opportunities,
        "disclaimer": "Conteúdo educativo e informativo baseado no seu perfil. Não constitui recomendação individual de compra ou venda de valores mobiliários.",
    }
