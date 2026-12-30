from decimal import Decimal

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import Account, Category, Transaction
from app.services.categorizer import CategorizationService
from app.services.importers import (
    import_transactions_from_rows,
    parse_csv_bytes,
    parse_ofx_bytes,
)


def test_categorizer_rule_mcc_heuristic_and_review(db_session: Session):
    service = CategorizationService(db_session)

    # 1. User rule wins over MCC
    res_rule = service.categorize_fields("SALARIO EMPRESA XYZ", mcc_code="5411", tx_type="income")
    assert res_rule.source == "rule"
    assert res_rule.needs_review is False

    # 2. MCC mapping
    res_mcc = service.categorize_fields("COMPRA QUALQUER", mcc_code="5411", tx_type="expense")
    assert res_mcc.source == "mcc"
    assert res_mcc.needs_review is False

    # 3. Heuristic (flagged for review)
    res_heu = service.categorize_fields("UBER TRIP 123", mcc_code=None, tx_type="expense")
    assert res_heu.source == "heuristic"
    assert res_heu.needs_review is True

    # 4. Unknown -> uncategorized review queue
    res_unk = service.categorize_fields("DOC UNKNOWN XYZ 9981", mcc_code=None, tx_type="expense")
    assert res_unk.source == "uncategorized"
    assert res_unk.category_id is None
    assert res_unk.needs_review is True


def test_ofx_parser_and_idempotent_import(db_session: Session):
    sample_ofx = """
    OFXHEADER:100
    <OFX>
      <BANKMSGSRSV1>
        <STMTTRNRS>
          <STMTRS>
            <BANKTRANLIST>
              <STMTTRN>
                <TRNTYPE>DEBIT
                <DTPOSTED>20261210120000[-3:BRT]
                <TRNAMT>-123.45
                <FITID>FITID-UNIQUE-001
                <MEMO>DROGASIL FARMACIA CENTRO
              </STMTTRN>
              <STMTTRN>
                <TRNTYPE>CREDIT
                <DTPOSTED>20261211120000[-3:BRT]
                <TRNAMT>500.00
                <FITID>FITID-UNIQUE-002
                <NAME>FREELANCE PROJETO
              </STMTTRN>
            </BANKTRANLIST>
          </STMTRS>
        </STMTTRNRS>
      </BANKMSGSRSV1>
    </OFX>
    """.encode("latin-1")

    rows = parse_ofx_bytes(sample_ofx)
    assert len(rows) == 2
    assert rows[0]["amount"] == Decimal("-123.45")
    assert rows[1]["type"] == "income"

    account = db_session.scalars(select(Account)).first()
    assert account is not None

    first = import_transactions_from_rows(db_session, account, rows, source="ofx")
    assert first["imported"] == 2
    assert first["skipped"] == 0

    second = import_transactions_from_rows(db_session, account, rows, source="ofx")
    assert second["imported"] == 0
    assert second["skipped"] == 2


def test_csv_parser_brazilian_format(db_session: Session):
    sample_csv = (
        "Data;Descrição;Valor;Contraparte;MCC\n"
        "15/12/2026;SUPERMERCADO TESTE;-1.234,56;Mercado Central;5411\n"
        "16/12/2026;SALARIO EXTRA;2.500,00;Empresa Alpha;\n"
    ).encode("utf-8-sig")

    rows = parse_csv_bytes(sample_csv)
    assert len(rows) == 2
    assert rows[0]["amount"] == Decimal("-1234.56")
    assert rows[0]["mcc_code"] == "5411"
    assert rows[1]["amount"] == Decimal("2500.00")
    assert rows[1]["type"] == "income"


def test_categorize_endpoint_creates_rule_and_clears_review(auth_client, db_session: Session):
    pending_tx = db_session.scalars(
        select(Transaction).where(Transaction.needs_review.is_(True))
    ).first()
    cat = db_session.scalars(select(Category).where(Category.name == "Outros")).first()
    assert pending_tx is not None and cat is not None

    resp = auth_client.post(
        f"/api/v1/transactions/{pending_tx.id}/categorize",
        json={
            "category_id": cat.id,
            "create_rule": True,
            "rule_pattern": pending_tx.description_raw[:15],
            "rule_match_field": "description",
            "rule_match_type": "contains",
        },
    )
    assert resp.status_code == 200
    data = resp.json()
    assert data["rule_created"] is True
    assert data["transaction"]["needs_review"] is False
    assert data["transaction"]["category_id"] == cat.id
