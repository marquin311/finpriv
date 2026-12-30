from datetime import date, datetime, timedelta, timezone
from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.ai import AiMemory, SyncLog
from app.models.finance import Account, CategorizationRule, Category, MccMapping, Transaction
from app.models.planning import Budget, Debt, Goal
from app.models.user import User
from app.security.auth import hash_password


def _shift_month(base: date, delta_months: int) -> tuple[int, int]:
    total = (base.year * 12 + (base.month - 1)) + delta_months
    return total // 12, (total % 12) + 1


def _safe_date(year: int, month: int, day: int) -> date:
    if month == 12:
        last_day = 31
    else:
        last_day = (date(year, month + 1, 1) - timedelta(days=1)).day
    return date(year, month, min(day, last_day))


def _ensure_categories_and_mccs(db: Session) -> dict[str, Category]:
    existing = {c.name: c for c in db.scalars(select(Category)).all()}
    if existing:
        return existing

    roots = [
        ("Salário", "income", "briefcase", "#10B981"),
        ("Freelance", "income", "laptop", "#34D399"),
        ("Rendimentos", "income", "trending-up", "#059669"),
        ("Moradia", "expense", "home", "#3B82F6"),
        ("Alimentação", "expense", "utensils", "#F59E0B"),
        ("Transporte", "expense", "car", "#06B6D4"),
        ("Saúde & Farmácia", "expense", "heart-pulse", "#EC4899"),
        ("Lazer & Assinaturas", "expense", "tv", "#8B5CF6"),
        ("Educação", "expense", "graduation-cap", "#6366F1"),
        ("Compras", "expense", "shopping-bag", "#F97316"),
        ("Dívidas & Parcelas", "expense", "credit-card", "#EF4444"),
        ("Transferências Pix", "transfer", "arrow-left-right", "#14B8A6"),
        ("Outros", "expense", "tag", "#64748B"),
    ]

    for name, ctype, icon, color in roots:
        cat = Category(name=name, type=ctype, icon=icon, color=color, is_system=True)
        db.add(cat)
        db.flush()
        existing[name] = cat

    subs = [
        ("Supermercado", "Alimentação", "expense", "shopping-cart", "#F59E0B"),
        ("Restaurantes & Delivery", "Alimentação", "expense", "utensils", "#FB923C"),
    ]
    for name, parent_name, ctype, icon, color in subs:
        sub = Category(
            name=name,
            parent_id=existing[parent_name].id,
            type=ctype,
            icon=icon,
            color=color,
            is_system=True,
        )
        db.add(sub)
        db.flush()
        existing[name] = sub

    # ~40 common Brazilian MCC codes
    mccs = [
        ("5411", "Supermercados e Mercearias", "Supermercado"),
        ("5422", "Açougues e Peixarias", "Supermercado"),
        ("5441", "Docerias e Padarias", "Restaurantes & Delivery"),
        ("5451", "Laticínios", "Supermercado"),
        ("5462", "Padarias", "Restaurantes & Delivery"),
        ("5499", "Lojas de Conveniência", "Supermercado"),
        ("5811", "Buffets e Catering", "Restaurantes & Delivery"),
        ("5812", "Restaurantes", "Restaurantes & Delivery"),
        ("5813", "Bares e Pubs", "Lazer & Assinaturas"),
        ("5814", "Fast Food e Delivery", "Restaurantes & Delivery"),
        ("4111", "Transporte Urbano", "Transporte"),
        ("4121", "Táxi e Aplicativos (Uber/99)", "Transporte"),
        ("4131", "Ônibus Intermunicipal", "Transporte"),
        ("4511", "Companhias Aéreas", "Lazer & Assinaturas"),
        ("4784", "Pedágios", "Transporte"),
        ("5541", "Postos de Combustível", "Transporte"),
        ("5542", "Combustível Automatizado", "Transporte"),
        ("7523", "Estacionamentos", "Transporte"),
        ("5912", "Farmácias e Drogarias", "Saúde & Farmácia"),
        ("8011", "Médicos e Clínicas", "Saúde & Farmácia"),
        ("8021", "Dentistas", "Saúde & Farmácia"),
        ("8062", "Hospitais", "Saúde & Farmácia"),
        ("8071", "Laboratórios", "Saúde & Farmácia"),
        ("8099", "Serviços de Saúde", "Saúde & Farmácia"),
        ("4814", "Telecomunicações e Celular", "Moradia"),
        ("4899", "TV a Cabo e Streaming", "Lazer & Assinaturas"),
        ("4900", "Energia, Água e Gás", "Moradia"),
        ("6513", "Aluguel e Imobiliárias", "Moradia"),
        ("5815", "Produtos Digitais / Streaming", "Lazer & Assinaturas"),
        ("5816", "Jogos Digitais", "Lazer & Assinaturas"),
        ("7832", "Cinemas", "Lazer & Assinaturas"),
        ("7997", "Academias e Clubes", "Lazer & Assinaturas"),
        ("8211", "Escolas", "Educação"),
        ("8220", "Universidades", "Educação"),
        ("8299", "Cursos e Treinamentos", "Educação"),
        ("5942", "Livrarias", "Educação"),
        ("5651", "Roupas e Vestuário", "Compras"),
        ("5691", "Moda Masculina/Feminina", "Compras"),
        ("5732", "Eletrônicos", "Compras"),
        ("5999", "Varejo Geral", "Compras"),
        ("6012", "Instituições Financeiras", "Dívidas & Parcelas"),
    ]
    for code, desc, cat_name in mccs:
        db.add(MccMapping(mcc_code=code, description=desc, category_id=existing[cat_name].id))

    db.flush()
    return existing


def seed_database(db: Session, force_mock: bool | None = None) -> bool:
    """Seed admin user, categories/MCCs, and (if SEED_MOCK_DATA=true) 3 months of realistic data."""
    cats = _ensure_categories_and_mccs(db)

    user = db.scalars(select(User).where(User.email == settings.admin_email)).first()
    if not user:
        user = User(
            email=settings.admin_email,
            full_name=settings.admin_name,
            password_hash=hash_password(settings.admin_password),
            is_active=True,
        )
        db.add(user)
        db.flush()

    should_seed_mock = settings.seed_mock_data if force_mock is None else force_mock
    if not should_seed_mock:
        db.commit()
        return False

    existing_tx = db.scalars(select(Transaction.id).limit(1)).first()
    if existing_tx is not None:
        db.commit()
        return False

    # Accounts with realistic PII (sanitized to Banco_A, Banco_B, Cartao_1, Cartao_2 in Clean Copy)
    acc_nu = Account(
        user_id=user.id,
        name="Conta Corrente Nubank",
        institution_name="Nu Pagamentos S.A.",
        account_type="checking",
        account_number="0001 / 4829103-7",
        current_balance=Decimal("8420.50"),
        clean_alias="Banco_A",
    )
    acc_itau = Account(
        user_id=user.id,
        name="Conta Itaú Personnalité",
        institution_name="Itaú Unibanco S.A.",
        account_type="savings",
        account_number="3410 / 91827-4",
        current_balance=Decimal("14650.00"),
        clean_alias="Banco_B",
    )
    card_nu = Account(
        user_id=user.id,
        name="Cartão Ultravioleta",
        institution_name="Nu Pagamentos S.A.",
        account_type="credit_card",
        account_number="4532 8811 2299 4401",
        credit_limit=Decimal("12000.00"),
        closing_day=24,
        due_day=3,
        current_balance=Decimal("-2840.90"),
        clean_alias="Cartao_1",
    )
    card_itau = Account(
        user_id=user.id,
        name="Cartão Itaú Black",
        institution_name="Itaú Unibanco S.A.",
        account_type="credit_card",
        account_number="5162 3300 7744 9912",
        credit_limit=Decimal("18000.00"),
        closing_day=18,
        due_day=25,
        current_balance=Decimal("-1195.40"),
        clean_alias="Cartao_2",
    )
    db.add_all([acc_nu, acc_itau, card_nu, card_itau])
    db.flush()

    # Sample user rules
    db.add_all([
        CategorizationRule(
            name="Salário Mensal",
            match_field="description",
            match_type="contains",
            pattern="SALARIO",
            category_id=cats["Salário"].id,
            priority=10,
        ),
        CategorizationRule(
            name="Streaming Assinaturas",
            match_field="description",
            match_type="regex",
            pattern="netflix|spotify|disney",
            category_id=cats["Lazer & Assinaturas"].id,
            priority=20,
        ),
    ])

    today = date.today()
    tx_rows: list[Transaction] = []

    for offset in (-2, -1, 0):
        yr, mo = _shift_month(today, offset)
        is_current = offset == 0
        food_spike = Decimal("1.45") if is_current else Decimal("1.00")
        leisure_spike = Decimal("1.30") if is_current else Decimal("1.00")

        month_templates = [
            # Income
            (acc_nu, 5, Decimal("9850.00"), "income", "SALARIO EMPRESA TECH LTDA", None, None, None, "Salário", "rule", 0.95, False),
            (acc_itau, 12, Decimal("1450.00") if is_current else Decimal("980.00"), "income", "PIX RECEBIDO - Maria Fernanda Oliveira CPF 234.567.890-12", "Maria Fernanda Oliveira", "234.567.890-12", None, "Freelance", "manual", 1.0, False),
            (acc_itau, 20, Decimal("142.30"), "income", "RENDIMENTO CDB LIQUIDEZ DIARIA", None, None, None, "Rendimentos", "manual", 1.0, False),
            # Housing
            (acc_nu, 6, Decimal("-2350.00"), "expense", "TED - Ana Beatriz Souza - Aluguel Rua das Flores 120 CEP 01310-100", "Ana Beatriz Souza", "345.678.901-23", "6513", "Moradia", "mcc", 0.85, False),
            (acc_nu, 10, Decimal("-490.00"), "expense", "CONDOMINIO RESIDENCIAL", None, None, "6513", "Moradia", "mcc", 0.85, False),
            (acc_nu, 14, Decimal("-189.40"), "expense", "ENEL DISTRIBUICAO ENERGIA", None, None, "4900", "Moradia", "mcc", 0.85, False),
            (acc_nu, 15, Decimal("-119.90"), "expense", "VIVO FIBRA INTERNET", None, None, "4814", "Moradia", "mcc", 0.85, False),
            # Groceries & Dining
            (card_nu, 4, Decimal("-642.80"), "expense", "SUPERMERCADO PAO DE ACUCAR", "Pao de Acucar", "47.508.411/0001-56", "5411", "Supermercado", "mcc", 0.85, False),
            (card_nu, 16, Decimal("-528.40") * food_spike, "expense", "CARREFOUR HIPERMERCADO", "Carrefour", "45.543.915/0001-81", "5411", "Supermercado", "mcc", 0.85, False),
            (card_nu, 7, Decimal("-148.90") * food_spike, "expense", "IFOOD *RESTAURANTE", "iFood", None, "5814", "Restaurantes & Delivery", "mcc", 0.85, False),
            (card_nu, 13, Decimal("-215.00") * food_spike, "expense", "OUTBACK STEAKHOUSE", "Outback", None, "5812", "Restaurantes & Delivery", "mcc", 0.85, False),
            (card_itau, 21, Decimal("-184.50") * food_spike, "expense", "PADARIA BELLA PAULISTA", None, None, "5462", "Restaurantes & Delivery", "mcc", 0.85, False),
            # Transport
            (card_nu, 3, Decimal("-68.40"), "expense", "UBER *TRIP", "Uber", None, "4121", "Transporte", "mcc", 0.85, False),
            (card_nu, 11, Decimal("-245.00"), "expense", "POSTO SHELL AV PAULISTA", None, None, "5541", "Transporte", "mcc", 0.85, False),
            (card_itau, 19, Decimal("-92.30"), "expense", "99APP CORRIDA", None, None, "4121", "Transporte", "mcc", 0.85, False),
            # Health
            (card_nu, 9, Decimal("-164.20"), "expense", "DROGASIL FARMACIA", "Drogasil", None, "5912", "Saúde & Farmácia", "mcc", 0.85, False),
            (acc_nu, 17, Decimal("-390.00"), "expense", "PLANO DE SAUDE MENSAL", None, None, "8099", "Saúde & Farmácia", "mcc", 0.85, False),
            # Leisure & Subscriptions
            (card_nu, 2, Decimal("-59.90"), "expense", "NETFLIX.COM", None, None, "4899", "Lazer & Assinaturas", "rule", 0.95, False),
            (card_nu, 2, Decimal("-34.90"), "expense", "SPOTIFY BRASIL", None, None, "4899", "Lazer & Assinaturas", "rule", 0.95, False),
            (card_itau, 8, Decimal("-129.90"), "expense", "SMART FIT ACADEMIA", None, None, "7997", "Lazer & Assinaturas", "mcc", 0.85, False),
            (card_itau, 22, Decimal("-195.00") * leisure_spike, "expense", "CINEMARK & LAZER", None, None, "7832", "Lazer & Assinaturas", "mcc", 0.85, False),
            # Education & Shopping
            (card_itau, 12, Decimal("-149.00"), "expense", "ALURA CURSOS ONLINE", None, None, "8299", "Educação", "mcc", 0.85, False),
            (card_nu, 18, Decimal("-329.90"), "expense", "AMAZON BR MARKETPLACE", None, None, "5999", "Compras", "mcc", 0.85, False),
            # Debt installment
            (acc_nu, 10, Decimal("-1180.00"), "expense", "PARCELA FINANCIAMENTO VEICULO", "Banco Financiador", None, "6012", "Dívidas & Parcelas", "manual", 1.0, False),
            # Pix to real-sounding people (for Privacy Sanitizer verification!)
            (acc_nu, 11, Decimal("-320.00"), "expense", "PIX ENVIADO - João Carlos da Silva CPF 123.456.789-01", "João Carlos da Silva", "123.456.789-01", None, "Outros", "manual", 1.0, False),
            (acc_nu, 18, Decimal("-180.00"), "transfer", "PIX ENVIADO - Pedro Henrique Costa (11) 98765-4321", "Pedro Henrique Costa", "987.654.321-09", None, "Transferências Pix", "heuristic", 0.55, is_current),
        ]

        for (acc, day, amt, ttype, desc, cp, doc, mcc, cat_name, src, conf, review) in month_templates:
            tx_date = _safe_date(yr, mo, min(day, today.day) if is_current else day)
            tx_rows.append(
                Transaction(
                    account_id=acc.id,
                    date=tx_date,
                    amount=Decimal(amt).quantize(Decimal("0.01")),
                    type=ttype,
                    description_raw=desc,
                    counterparty_name=cp,
                    counterparty_document=doc,
                    mcc_code=mcc,
                    category_id=cats[cat_name].id,
                    categorization_source=src,
                    categorization_confidence=conf,
                    needs_review=review,
                    external_id=f"seed:{yr}-{mo:02d}:{len(tx_rows)}",
                )
            )

    # Extra pending review queue items in current month
    yr, mo = today.year, today.month
    pending_items = [
        (card_nu, max(1, today.day - 1), Decimal("-87.50"), "expense", "PAG*ESTABELECIMENTO 4412", None, None, None),
        (acc_nu, max(1, today.day - 2), Decimal("-145.00"), "expense", "PIX ENVIADO - Lucas Gabriel Mendes lucas.mendes@email.com", "Lucas Gabriel Mendes", None, None),
        (card_itau, max(1, today.day - 3), Decimal("-219.90"), "expense", "COMPRA PARCELA 1/3 LOJA ONLINE", None, None, None),
        (acc_nu, max(1, today.day - 4), Decimal("-62.00"), "expense", "DEBITO AUTOMATICO SERVICO", None, None, None),
    ]
    for acc, day, amt, ttype, desc, cp, doc, mcc in pending_items:
        tx_rows.append(
            Transaction(
                account_id=acc.id,
                date=_safe_date(yr, mo, day),
                amount=amt,
                type=ttype,
                description_raw=desc,
                counterparty_name=cp,
                counterparty_document=doc,
                mcc_code=mcc,
                category_id=None,
                categorization_source="uncategorized",
                categorization_confidence=0.0,
                needs_review=True,
                external_id=f"seed:pending:{len(tx_rows)}",
            )
        )

    db.add_all(tx_rows)

    # Debts
    db.add_all([
        Debt(
            user_id=user.id,
            name="Financiamento Veículo",
            creditor_raw="Itaú Veículos S.A.",
            clean_creditor_alias="Credor_1",
            debt_type="financing",
            total_amount=Decimal("48000.00"),
            remaining_balance=Decimal("24600.00"),
            monthly_payment=Decimal("1180.00"),
            interest_rate_monthly=Decimal("0.0129"),
            remaining_installments=24,
            due_day=10,
            expected_payoff_date=today + timedelta(days=730),
        ),
        Debt(
            user_id=user.id,
            name="Parcelamento Notebook 7/12",
            creditor_raw="Nu Pagamentos S.A.",
            clean_creditor_alias="Credor_2",
            debt_type="credit_installment",
            total_amount=Decimal("6000.00"),
            remaining_balance=Decimal("2500.00"),
            monthly_payment=Decimal("500.00"),
            interest_rate_monthly=Decimal("0.0000"),
            remaining_installments=5,
            due_day=3,
            expected_payoff_date=today + timedelta(days=150),
        ),
        Debt(
            user_id=user.id,
            name="Empréstimo Consignado",
            creditor_raw="Banco Santander Brasil",
            clean_creditor_alias="Credor_3",
            debt_type="loan",
            total_amount=Decimal("15000.00"),
            remaining_balance=Decimal("6200.00"),
            monthly_payment=Decimal("620.00"),
            interest_rate_monthly=Decimal("0.0145"),
            remaining_installments=11,
            due_day=15,
            expected_payoff_date=today + timedelta(days=330),
        ),
    ])

    # Goals (Emergency fund + 2 custom)
    db.add_all([
        Goal(
            user_id=user.id,
            name="Reserva de Emergência",
            is_emergency_fund=True,
            emergency_months_target=6,
            target_amount=Decimal("42000.00"),
            current_amount=Decimal("23070.50"),
            target_date=today + timedelta(days=365),
            monthly_contribution_suggested=Decimal("1600.00"),
            notes="Calculada automaticamente em 6 meses de custo de vida médio.",
        ),
        Goal(
            user_id=user.id,
            name="Viagem Europa 2027",
            is_emergency_fund=False,
            emergency_months_target=0,
            target_amount=Decimal("18000.00"),
            current_amount=Decimal("5400.00"),
            target_date=date(today.year + 1, 9, 1),
            monthly_contribution_suggested=Decimal("900.00"),
        ),
        Goal(
            user_id=user.id,
            name="Setup Home Office",
            is_emergency_fund=False,
            emergency_months_target=0,
            target_amount=Decimal("5500.00"),
            current_amount=Decimal("3850.00"),
            target_date=today + timedelta(days=120),
            monthly_contribution_suggested=Decimal("450.00"),
        ),
    ])

    # Budgets (designed to show green <80%, yellow 80-100%, red >100% in current month)
    for offset in (-2, -1, 0):
        yr, mo = _shift_month(today, offset)
        month_str = f"{yr:04d}-{mo:02d}"
        budget_plan = [
            ("Moradia", Decimal("3400.00")),           # ~92% -> yellow
            ("Alimentação", Decimal("1800.00")),       # >100% in current month -> red
            ("Transporte", Decimal("700.00")),         # <80% -> green
            ("Saúde & Farmácia", Decimal("750.00")),   # <80% -> green
            ("Lazer & Assinaturas", Decimal("500.00")),# ~95% in current month -> yellow
            ("Educação", Decimal("300.00")),           # <80% -> green
            ("Compras", Decimal("450.00")),            # <80% -> green
            ("Dívidas & Parcelas", Decimal("1200.00")),# ~98% -> yellow
        ]
        for cat_name, amt in budget_plan:
            db.add(
                Budget(
                    user_id=user.id,
                    month=month_str,
                    category_id=cats[cat_name].id,
                    planned_amount=amt,
                )
            )

    # Initial PII-free AI memories
    db.add_all([
        AiMemory(
            fact_key="prioridade_dividas",
            content="Prioriza quitar dívidas com juros acima de 1,2% ao mês antes de acelerar aportes em viagens.",
            category="debt_strategy",
            confidence=0.95,
        ),
        AiMemory(
            fact_key="teto_alimentacao",
            content="Meta pessoal de manter gastos com Alimentação (mercado + delivery) até R$ 1.800 por mês.",
            category="budget_rule",
            confidence=0.92,
        ),
        AiMemory(
            fact_key="meta_reserva",
            content="Objetivo de construir uma Reserva de Emergência equivalente a 6 meses de custo de vida médio.",
            category="goal",
            confidence=0.98,
        ),
    ])

    db.add(
        SyncLog(
            source="seed",
            status="success",
            records_imported=len(tx_rows),
            records_skipped=0,
            started_at=datetime.now(timezone.utc),
            finished_at=datetime.now(timezone.utc),
        )
    )

    db.commit()
    return True
