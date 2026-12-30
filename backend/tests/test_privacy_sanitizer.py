import json
from datetime import date
from decimal import Decimal

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import Account, Transaction
from app.privacy.sanitizer import (
    CleanCopyService,
    PrivacyViolationError,
    assert_clean_payload,
    normalize_text,
)


def test_clean_copy_leaks_zero_pii_and_preserves_financial_integrity(db_session: Session):
    today_month = date.today().strftime("%Y-%m")
    service = CleanCopyService(db_session)
    snapshot = service.build_snapshot(month=today_month, tx_limit=500)
    payload_str = json.dumps(snapshot.model_dump(mode="json"), ensure_ascii=False)
    norm_payload = normalize_text(payload_str)

    # List of real-looking PII present in seeded database that MUST NEVER leak
    forbidden_strings = [
        # People names (full & fragments)
        "João Carlos da Silva",
        "Joao Carlos",
        "João",
        "Silva",
        "Maria Fernanda Oliveira",
        "Maria Fernanda",
        "Oliveira",
        "Pedro Henrique Costa",
        "Pedro",
        "Henrique",
        "Ana Beatriz Souza",
        "Beatriz",
        "Souza",
        "Lucas Gabriel Mendes",
        "Lucas",
        "Mendes",
        # CPFs & CNPJs
        "123.456.789-01",
        "12345678901",
        "234.567.890-12",
        "345.678.901-23",
        "987.654.321-09",
        "47.508.411/0001-56",
        "45.543.915/0001-81",
        # Bank / Institution / Card names & numbers
        "Nubank",
        "Nu Pagamentos",
        "Itaú",
        "Itau",
        "Unibanco",
        "Santander",
        "Ultravioleta",
        "Personnalité",
        "4829103-7",
        "91827-4",
        "4532 8811 2299 4401",
        "5162 3300 7744 9912",
        # Contact & address
        "lucas.mendes@email.com",
        "98765-4321",
        "Rua das Flores",
        "01310-100",
    ]

    for secret in forbidden_strings:
        assert normalize_text(secret) not in norm_payload, (
            f"PII LEAK DETECTED in Clean Copy: '{secret}'"
        )

    # Verify generic aliases ARE present
    account_aliases = {a.alias for a in snapshot.accounts}
    assert {"Banco_A", "Banco_B", "Cartao_1", "Cartao_2"}.issubset(account_aliases)
    assert any(t.counterparty_alias and t.counterparty_alias.startswith("Pessoa_") for t in snapshot.transactions)
    assert any(d.alias.startswith("Credor_") for d in snapshot.debts)

    # Verify financial data integrity is preserved (exact totals match raw DB)
    raw_txs = list(db_session.scalars(select(Transaction)).all())
    month_raw = [t for t in raw_txs if t.date.strftime("%Y-%m") == today_month]
    expected_income = round(sum(float(t.amount) for t in month_raw if t.type == "income"), 2)
    expected_expense = round(sum(abs(float(t.amount)) for t in month_raw if t.type == "expense"), 2)

    assert snapshot.summary.total_income == expected_income
    assert snapshot.summary.total_expense == expected_expense
    assert any(t.mcc_code == "5411" for t in snapshot.transactions)
    assert len(snapshot.budgets) > 0
    assert len(snapshot.goals) >= 3
    assert snapshot.clean_copy_verified is True


def test_user_prompt_sanitization_strips_injected_pii(db_session: Session):
    service = CleanCopyService(db_session)
    dirty_question = (
        "Mandei Pix para João Carlos da Silva (CPF 123.456.789-01) "
        "pelo Nubank conta 4829103-7 e meu email é lucas.mendes@email.com. "
        "Como está meu gasto em alimentação?"
    )
    cleaned = service.sanitize_user_text(dirty_question)
    norm_cleaned = normalize_text(cleaned)

    for forbidden in ("joao", "silva", "123.456.789-01", "nubank", "4829103-7", "lucas.mendes@email.com"):
        assert forbidden not in norm_cleaned
    assert "alimentacao" in norm_cleaned


def test_outbound_gate_raises_on_intentional_leak(db_session: Session):
    service = CleanCopyService(db_session)

    with pytest.raises(PrivacyViolationError):
        assert_clean_payload({"msg": "Transferência para João Carlos da Silva"}, service.registry)

    with pytest.raises(PrivacyViolationError):
        assert_clean_payload({"msg": "CPF 123.456.789-01"}, service.registry)

    with pytest.raises(PrivacyViolationError):
        assert_clean_payload({"msg": "Conta no Nubank"}, service.registry)

    with pytest.raises(PrivacyViolationError):
        assert_clean_payload({"msg": "Cartão 4532 8811 2299 4401"}, service.registry)


def test_new_account_and_transaction_with_pii_are_scrubbed(db_session: Session):
    acc = db_session.scalars(select(Account)).first()
    assert acc is not None
    db_session.add(
        Transaction(
            account_id=acc.id,
            date=date.today(),
            amount=Decimal("-75.00"),
            type="expense",
            description_raw="PIX ENVIADO - Roberto Almeida Farias CNPJ 12.345.678/0001-99",
            counterparty_name="Roberto Almeida Farias",
            counterparty_document="12.345.678/0001-99",
            categorization_source="manual",
            categorization_confidence=1.0,
            needs_review=False,
        )
    )
    db_session.commit()

    service = CleanCopyService(db_session)
    snap = service.build_snapshot(month=date.today().strftime("%Y-%m"), tx_limit=500)
    blob = normalize_text(json.dumps(snap.model_dump(mode="json"), ensure_ascii=False))
    for leaked in ("roberto", "almeida", "farias", "12.345.678/0001-99", "12345678000199"):
        assert leaked not in blob
