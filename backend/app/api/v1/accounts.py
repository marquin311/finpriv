from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.finance import Account
from app.models.user import User
from app.schemas.finance import AccountCreate, AccountResponse, AccountUpdate
from app.security.auth import get_current_user

router = APIRouter(prefix="/accounts", tags=["accounts"])


def _next_alias(db: Session, user_id: int, account_type: str) -> str:
    existing = list(
        db.scalars(select(Account).where(Account.user_id == user_id)).all()
    )
    if account_type == "credit_card":
        count = sum(1 for a in existing if a.account_type == "credit_card")
        return f"Cartao_{count + 1}"
    count = sum(1 for a in existing if a.account_type != "credit_card")
    return f"Banco_{chr(ord('A') + (count % 26))}"


def _serialize(a: Account) -> dict:
    return {
        "id": a.id,
        "name": a.name,
        "institution_name": a.institution_name,
        "account_type": a.account_type,
        "account_number": a.account_number,
        "credit_limit": float(a.credit_limit or 0),
        "closing_day": a.closing_day,
        "due_day": a.due_day,
        "current_balance": float(a.current_balance or 0),
        "clean_alias": a.clean_alias,
        "is_active": a.is_active,
    }


@router.get("", response_model=list[AccountResponse])
def list_accounts(
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(Account)
        .where(Account.user_id == current_user.id, Account.is_active.is_(True))
        .order_by(Account.account_type.asc(), Account.id.asc())
    ).all()
    return [_serialize(a) for a in rows]


@router.post("", response_model=AccountResponse, status_code=status.HTTP_201_CREATED)
def create_account(
    payload: AccountCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = Account(
        user_id=current_user.id,
        name=payload.name.strip(),
        institution_name=payload.institution_name.strip(),
        account_type=payload.account_type,
        account_number=payload.account_number,
        credit_limit=payload.credit_limit,
        closing_day=payload.closing_day,
        due_day=payload.due_day,
        current_balance=payload.current_balance,
        clean_alias=_next_alias(db, current_user.id, payload.account_type),
    )
    db.add(account)
    db.commit()
    db.refresh(account)
    return _serialize(account)


@router.patch("/{account_id}", response_model=AccountResponse)
def update_account(
    account_id: int,
    payload: AccountUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.scalars(
        select(Account).where(Account.id == account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")

    for field, value in payload.model_dump(exclude_unset=True).items():
        setattr(account, field, value)
    db.commit()
    db.refresh(account)
    return _serialize(account)


@router.delete("/{account_id}")
def delete_account(
    account_id: int,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    account = db.scalars(
        select(Account).where(Account.id == account_id, Account.user_id == current_user.id)
    ).first()
    if not account:
        raise HTTPException(status_code=404, detail="Conta não encontrada.")
    account.is_active = False
    db.commit()
    return {"ok": True}
