from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile, status
from sqlalchemy import func, or_, select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.finance import Account, CategorizationRule, Category, Transaction
from app.models.user import User
from app.privacy.sanitizer import _month_date_range
from app.schemas.finance import (
    CategorizeRequest,
    TransactionCreate,
    TransactionResponse,
    TransactionUpdate,
)
from app.security.auth import get_current_user
from app.services.categorizer import CategorizationService, reapply_rules_to_pending
from app.services.importers import (
    import_transactions_from_rows,
    parse_csv_bytes,
    parse_ofx_bytes,
)

router = APIRouter(prefix="/transactions", tags=["transactions"])


def _serialize_tx(tx: Transaction, accounts: dict[int, Account], cats: dict[int, Category]) -> TransactionResponse:
    acc = accounts.get(tx.account_id)
    cat = cats.get(tx.category_id) if tx.category_id else None
    return TransactionResponse(
        id=tx.id,
        account_id=tx.account_id,
        account_name=acc.name if acc else "Conta",
        account_alias=acc.clean_alias if acc else "Banco_A",
        date=tx.date,
        amount=round(float(tx.amount), 2),
        type=tx.type,
        description_raw=tx.description_raw,
        counterparty_name=tx.counterparty_name,
        counterparty_document=tx.counterparty_document,
        mcc_code=tx.mcc_code,
        category_id=tx.category_id,
        category_name=cat.name if cat else None,
        category_color=cat.color if cat else "#64748B",
        categorization_source=tx.categorization_source,
        categorization_confidence=tx.categorization_confidence,
        needs_review=tx.needs_review,
        notes=tx.notes,
        installment_number=tx.installment_number,
        installment_total=tx.installment_total,
    )


@router.get("")
def list_transactions(
    month: str | None = Query(default=None, pattern=r"^\d{4}-\d{2}$"),
    start_date: date | None = None,
    end_date: date | None = None,
    account_id: int | None = None,
    category_id: int | None = None,
    tx_type: str | None = Query(default=None, alias="type"),
    needs_review: bool | None = None,
    search: str | None = None,
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=40, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    accounts = {
        a.id: a
        for a in db.scalars(select(Account).where(Account.user_id == current_user.id)).all()
    }
    if not accounts:
        return {"items": [], "total": 0, "page": page, "page_size": page_size}

    acc_ids = list(accounts.keys())
    cats = {c.id: c for c in db.scalars(select(Category)).all()}

    filters = [Transaction.account_id.in_(acc_ids)]
    if month:
        ms, me = _month_date_range(month)
        filters.extend([Transaction.date >= ms, Transaction.date <= me])
    if start_date:
        filters.append(Transaction.date >= start_date)
    if end_date:
        filters.append(Transaction.date <= end_date)
    if account_id:
        filters.append(Transaction.account_id == account_id)
    if category_id:
        # Include subcategories when filtering by a parent category
        child_ids = [c.id for c in cats.values() if c.parent_id == category_id]
        filters.append(Transaction.category_id.in_([category_id, *child_ids]))
    if tx_type:
        filters.append(Transaction.type == tx_type)
    if needs_review is not None:
        filters.append(Transaction.needs_review.is_(needs_review))
    if search and search.strip():
        like = f"%{search.strip()}%"
        filters.append(
            or_(
                Transaction.description_raw.ilike(like),
                Transaction.counterparty_name.ilike(like),
                Transaction.mcc_code.ilike(like),
            )
        )

    total = db.scalar(select(func.count(Transaction.id)).where(*filters)) or 0
    rows = db.scalars(
        select(Transaction)
        .where(*filters)
        .order_by(Transaction.date.desc(), Transaction.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    ).all()

    return {
        "items": [_serialize_tx(tx, accounts, cats) for tx in rows],
        "total": total,
        "page": page,
        "page_size": page_size,
        "pages": max(1, (total + page_size - 1) // page_size),
    }


@router.post("", response_model=TransactionResponse, status_code=status.HTTP_201_CREATED)
def create_transaction(
    payload: TransactionCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.scalars(
        select(Account).where(Account.id == payload.account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")

    signed_amount = payload.amount
    if payload.type == "expense":
        signed_amount = -abs(payload.amount)
    elif payload.type == "income":
        signed_amount = abs(payload.amount)

    tx = Transaction(
        account_id=account.id,
        date=payload.date,
        amount=Decimal(signed_amount).quantize(Decimal("0.01")),
        type=payload.type,
        description_raw=payload.description_raw.strip(),
        counterparty_name=payload.counterparty_name,
        counterparty_document=payload.counterparty_document,
        mcc_code=payload.mcc_code,
        category_id=payload.category_id,
        notes=payload.notes,
        installment_number=payload.installment_number,
        installment_total=payload.installment_total,
    )

    if payload.category_id is not None:
        tx.categorization_source = "manual"
        tx.categorization_confidence = 1.0
        tx.needs_review = False
    else:
        CategorizationService(db).apply_to_transaction(tx)

    account.current_balance = (account.current_balance or Decimal("0.00")) + tx.amount
    db.add(tx)
    db.commit()
    db.refresh(tx)

    cats = {c.id: c for c in db.scalars(select(Category)).all()}
    return _serialize_tx(tx, {account.id: account}, cats)


@router.patch("/{tx_id}", response_model=TransactionResponse)
def update_transaction(
    tx_id: int,
    payload: TransactionUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.get(Transaction, tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado.")
    account = db.scalars(
        select(Account).where(Account.id == tx.account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=403, detail="Acesso negado.")

    old_amount = tx.amount
    data = payload.model_dump(exclude_unset=True)
    for field, value in data.items():
        setattr(tx, field, value)

    if "amount" in data or "type" in data:
        if tx.type == "expense":
            tx.amount = -abs(tx.amount)
        elif tx.type == "income":
            tx.amount = abs(tx.amount)
        account.current_balance = (account.current_balance or Decimal("0.00")) + (tx.amount - old_amount)

    if "category_id" in data and data["category_id"] is not None:
        tx.categorization_source = "manual"
        tx.categorization_confidence = 1.0
        if "needs_review" not in data:
            tx.needs_review = False

    db.commit()
    db.refresh(tx)
    cats = {c.id: c for c in db.scalars(select(Category)).all()}
    return _serialize_tx(tx, {account.id: account}, cats)


@router.post("/{tx_id}/categorize")
def categorize_transaction(
    tx_id: int,
    payload: CategorizeRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.get(Transaction, tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado.")
    account = db.scalars(
        select(Account).where(Account.id == tx.account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=403, detail="Acesso negado.")
    cat = db.get(Category, payload.category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Categoria não encontrada.")

    tx.category_id = cat.id
    tx.categorization_source = "manual"
    tx.categorization_confidence = 1.0
    tx.needs_review = False

    rule_created = False
    pending_updated = 0
    if payload.create_rule:
        pattern = (payload.rule_pattern or "").strip()
        if not pattern:
            if payload.rule_match_field == "mcc" and tx.mcc_code:
                pattern = tx.mcc_code
            elif payload.rule_match_field == "counterparty" and tx.counterparty_name:
                pattern = tx.counterparty_name
            else:
                pattern = tx.description_raw[:40].strip()

        if pattern:
            rule = CategorizationRule(
                name=(payload.rule_name or f"Regra: {pattern[:30]}").strip(),
                match_field=payload.rule_match_field,
                match_type=payload.rule_match_type,
                pattern=pattern,
                category_id=cat.id,
                priority=50,
                is_active=True,
            )
            db.add(rule)
            rule_created = True

    db.commit()
    if rule_created and payload.apply_to_pending:
        pending_updated = reapply_rules_to_pending(db)

    db.refresh(tx)
    cats = {c.id: c for c in db.scalars(select(Category)).all()}
    return {
        "transaction": _serialize_tx(tx, {account.id: account}, cats),
        "rule_created": rule_created,
        "pending_updated": pending_updated,
    }


@router.delete("/{tx_id}")
def delete_transaction(
    tx_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    tx = db.get(Transaction, tx_id)
    if not tx:
        raise HTTPException(status_code=404, detail="Lançamento não encontrado.")
    account = db.scalars(
        select(Account).where(Account.id == tx.account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=403, detail="Acesso negado.")

    account.current_balance = (account.current_balance or Decimal("0.00")) - tx.amount
    db.delete(tx)
    db.commit()
    return {"ok": True}


@router.post("/import/ofx")
async def import_ofx(
    account_id: int = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.scalars(
        select(Account).where(Account.id == account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    content = await file.read()
    rows = parse_ofx_bytes(content)
    if not rows:
        raise HTTPException(status_code=400, detail="Nenhuma transação encontrada no arquivo OFX.")
    return import_transactions_from_rows(db, account, rows, source="ofx")


@router.post("/import/csv")
async def import_csv(
    account_id: int = Form(...),
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.scalars(
        select(Account).where(Account.id == account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    content = await file.read()
    try:
        rows = parse_csv_bytes(content)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc))
    if not rows:
        raise HTTPException(status_code=400, detail="Nenhuma transação válida encontrada no CSV.")
    return import_transactions_from_rows(db, account, rows, source="csv")
