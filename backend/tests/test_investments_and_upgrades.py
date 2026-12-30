import json
from datetime import date, timedelta
from decimal import Decimal

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.config import settings
from app.models.finance import Account, Transaction
from app.models.investments import Investment, PluggyItem
from app.privacy.sanitizer import CleanCopyService, normalize_text
from app.services.pluggy import PluggyService
from app.services.reconciler import reconcile_internal_transfers


def test_investments_and_yields_crud_and_summary(auth_client: TestClient):
    today_str = date.today().isoformat()
    month_str = today_str[:7]

    create_resp = auth_client.post(
        "/api/v1/investments",
        json={
            "name": "CDB Liquidez Diária 110%",
            "code": "CDB-110",
            "institution_raw": "Corretora XP Alpha",
            "asset_class": "fixed_income",
            "subtype": "CDB",
            "amount_invested": 10000.00,
            "current_balance": 10850.00,
            "annual_rate": 110.0,
            "rate_type": "CDI",
            "is_liquid": True,
        },
    )
    assert create_resp.status_code == 201, create_resp.text
    inv = create_resp.json()
    assert inv["profit_amount"] == 850.0
    assert inv["clean_institution_alias"].startswith("Corretora_")

    # Record a yield
    y_resp = auth_client.post(
        f"/api/v1/investments/{inv['id']}/yields",
        json={"date": today_str, "amount": 92.50, "yield_type": "interest"},
    )
    assert y_resp.status_code == 201

    list_resp = auth_client.get(f"/api/v1/investments?month={month_str}")
    assert list_resp.status_code == 200
    body = list_resp.json()
    assert body["summary"]["total_balance"] == 10850.0
    assert body["summary"]["monthly_yields"] == 92.5
    assert body["summary"]["liquid_balance"] == 10850.0


def test_investments_anonymized_in_clean_copy_and_readonly(
    client: TestClient, auth_client: TestClient, db_session: Session
):
    auth_client.post(
        "/api/v1/investments",
        json={
            "name": "Tesouro Selic 2029",
            "institution_raw": "XP Investimentos Secreto",
            "asset_class": "fixed_income",
            "subtype": "TREASURY",
            "amount_invested": 5000.00,
            "current_balance": 5300.00,
            "is_liquid": True,
        },
    )

    service = CleanCopyService(db_session)
    snap = service.build_snapshot(month=date.today().strftime("%Y-%m"))
    blob = normalize_text(json.dumps(snap.model_dump(mode="json"), ensure_ascii=False))
    assert "xp investimentos" not in blob
    assert "secreto" not in blob
    assert snap.investments_summary.total_balance == 5300.0

    ro = client.get(
        "/api/v1/readonly/investments",
        headers={"X-Readonly-Api-Key": "test-readonly-key-123"},
    )
    assert ro.status_code == 200
    ro_blob = normalize_text(json.dumps(ro.json(), ensure_ascii=False))
    assert "xp investimentos" not in ro_blob
    assert "secreto" not in ro_blob
    assert ro.json()["summary"]["total_balance"] == 5300.0


def test_reconcile_internal_transfers_and_bill_payments(db_session: Session):
    accounts = list(db_session.scalars(select(Account)).all())
    bank_acc, card_acc = accounts[0], accounts[2]
    today = date.today()

    # Bill payment keyword
    tx_bill = Transaction(
        account_id=bank_acc.id,
        date=today,
        amount=Decimal("-1500.00"),
        type="expense",
        description_raw="PAGAMENTO DE FATURA CARTAO",
        categorization_source="uncategorized",
        categorization_confidence=0.0,
        needs_review=True,
    )
    # Mirror pair across accounts
    tx_out = Transaction(
        account_id=bank_acc.id,
        date=today - timedelta(days=2),
        amount=Decimal("-777.00"),
        type="expense",
        description_raw="ENVIO TESTE PAR",
        categorization_source="uncategorized",
        categorization_confidence=0.0,
        needs_review=True,
    )
    tx_in = Transaction(
        account_id=card_acc.id,
        date=today - timedelta(days=2),
        amount=Decimal("777.00"),
        type="income",
        description_raw="RECEBIMENTO TESTE PAR",
        categorization_source="uncategorized",
        categorization_confidence=0.0,
        needs_review=True,
    )
    db_session.add_all([tx_bill, tx_out, tx_in])
    db_session.commit()

    count = reconcile_internal_transfers(db_session, bank_acc.user_id)
    assert count >= 3
    db_session.refresh(tx_bill)
    db_session.refresh(tx_out)
    db_session.refresh(tx_in)
    assert tx_bill.type == "transfer"
    assert tx_out.type == "transfer"
    assert tx_in.type == "transfer"


@pytest.mark.asyncio
async def test_pluggy_sync_persists_item_and_investments(db_session: Session, monkeypatch):
    monkeypatch.setattr(settings, "pluggy_client_id", "id")
    monkeypatch.setattr(settings, "pluggy_client_secret", "sec")

    async def fake_auth(self):
        return "key"

    async def fake_item(self, api_key, item_id):
        return {"id": item_id, "connector": {"name": "Corretora Teste OF"}}

    async def fake_accounts(self, api_key, item_id):
        return [{"id": "acc-of-1", "name": "CC OF", "owner": None, "type": "BANK", "balance": 500.0}]

    async def fake_txs(self, api_key, account_id, from_date):
        return []

    async def fake_invs(self, api_key, item_id):
        return [
            {
                "id": "inv-of-1",
                "name": "Tesouro IPCA+ 2035",
                "type": "FIXED_INCOME",
                "subtype": "TREASURY",
                "balance": 3200.0,
                "amountOriginal": 3000.0,
                "amountProfit": 200.0,
                "rate": 6.2,
                "rateType": "IPCA",
                "institution": {"name": "BTG Corretora Real"},
            }
        ]

    monkeypatch.setattr(PluggyService, "authenticate", fake_auth)
    monkeypatch.setattr(PluggyService, "fetch_item", fake_item)
    monkeypatch.setattr(PluggyService, "fetch_accounts", fake_accounts)
    monkeypatch.setattr(PluggyService, "fetch_transactions", fake_txs)
    monkeypatch.setattr(PluggyService, "fetch_investments", fake_invs)

    res = await PluggyService().sync_item(db_session, "item-persist-1")
    assert res["status"] == "success"
    assert res["investments_synced"] == 1

    saved_item = db_session.scalars(
        select(PluggyItem).where(PluggyItem.item_id == "item-persist-1")
    ).first()
    assert saved_item is not None
    assert saved_item.connector_name == "Corretora Teste OF"

    saved_inv = db_session.scalars(
        select(Investment).where(Investment.external_id == "pluggy:inv:inv-of-1")
    ).first()
    assert saved_inv is not None
    assert saved_inv.asset_class == "fixed_income"
    assert saved_inv.is_liquid is True


def test_cleanup_seed_preserves_pluggy_data_and_exports_work(auth_client: TestClient, db_session: Session):
    pluggy_acc = Account(
        user_id=1,
        name="Meu Banco Real",
        institution_name="Banco Real SA",
        account_type="checking",
        current_balance=Decimal("1234.56"),
        external_id="pluggy:real-acc-1",
        clean_alias="Banco_Z",
    )
    db_session.add(pluggy_acc)
    db_session.flush()
    db_session.add(
        Transaction(
            account_id=pluggy_acc.id,
            date=date.today(),
            amount=Decimal("-42.00"),
            type="expense",
            description_raw="COMPRA REAL PLUGGY",
            external_id="pluggy:real-tx-1",
        )
    )
    db_session.commit()

    clean_resp = auth_client.post("/api/v1/settings/cleanup-seed")
    assert clean_resp.status_code == 200
    assert clean_resp.json()["removed_seed_transactions"] > 0

    still_there = db_session.scalars(
        select(Transaction).where(Transaction.external_id == "pluggy:real-tx-1")
    ).first()
    assert still_there is not None

    exp_json = auth_client.get("/api/v1/settings/export/json")
    assert exp_json.status_code == 200
    assert len(exp_json.json()["transactions"]) >= 1

    exp_csv = auth_client.get("/api/v1/settings/export/csv")
    assert exp_csv.status_code == 200
    assert "COMPRA REAL PLUGGY" in exp_csv.text


def test_reconciler_catches_bill_payment_and_cdb_even_if_mcc_categorized(db_session: Session):
    from app.models.finance import Category
    from app.services.categorizer import CategorizationService

    bank_acc = db_session.scalars(select(Account)).first()
    debt_cat = db_session.scalars(select(Category).where(Category.name == "Dívidas & Parcelas")).first()
    assert bank_acc is not None and debt_cat is not None

    # Bill payment mistakenly categorized by MCC 6012
    tx_bill = Transaction(
        account_id=bank_acc.id,
        date=date.today(),
        amount=Decimal("-1480.78"),
        type="expense",
        description_raw="Pagamento efetuado - Pagamento Fatura - MA",
        category_id=debt_cat.id,
        categorization_source="mcc",
        categorization_confidence=0.85,
        needs_review=False,
    )
    tx_cdb = Transaction(
        account_id=bank_acc.id,
        date=date.today(),
        amount=Decimal("-500.00"),
        type="expense",
        description_raw="Aplicacao CDB Porquinho",
        categorization_source="heuristic",
        categorization_confidence=0.65,
        needs_review=True,
    )
    db_session.add_all([tx_bill, tx_cdb])
    db_session.commit()

    count = reconcile_internal_transfers(db_session, bank_acc.user_id)
    assert count >= 2
    db_session.refresh(tx_bill)
    db_session.refresh(tx_cdb)
    assert tx_bill.type == "transfer"
    assert tx_cdb.type == "transfer"

    # Categorizer must NEVER assign an income category ("Rendimentos") to an expense
    cat_svc = CategorizationService(db_session)
    res = cat_svc.categorize_fields("Rendimento ajuste taxa", tx_type="expense")
    if res.category_id is not None:
        cat_obj = db_session.get(Category, res.category_id)
        assert cat_obj is not None and cat_obj.type != "income"


def test_home_analytics_reads_positive_card_bill_and_filters_random_pix_recurring(db_session: Session):
    from app.services.analytics import build_home_analytics

    card = db_session.scalars(
        select(Account).where(Account.account_type == "credit_card")
    ).first()
    assert card is not None
    card.current_balance = Decimal("3488.62")  # Pluggy positive-sign bill
    db_session.commit()

    home = build_home_analytics(db_session, user_id=card.user_id, month=date.today().strftime("%Y-%m"))
    assert home["health"]["open_card_bills"] >= 3488.62

    for item in home["recurring_summary"]["items"]:
        assert not item["name"].lower().startswith("pix enviado -")

