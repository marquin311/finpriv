import re

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.finance import Account, Category, Transaction
from app.privacy.sanitizer import normalize_text

INTERNAL_TRANSFER_PATTERNS: tuple[re.Pattern[str], ...] = (
    re.compile(r"pagamento\s+(?:efetuado.*)?fatura"),
    re.compile(r"pagamento\s+(?:de\s+)?fatura"),
    re.compile(r"pgto\s+(?:de\s+)?fatura"),
    re.compile(r"pag\s+fatura"),
    re.compile(r"fatura\s+(?:cart|ma|visa|elo|inter|nu)"),
    re.compile(r"pagamento\s+recebido"),
    re.compile(r"credito\s+fatura"),
    re.compile(r"transfer(?:encia|ência)\s+entre\s+contas"),
    re.compile(r"transf\s+mesma\s+titularidade"),
    re.compile(r"mesma\s+titularidade"),
    re.compile(r"\baplicac(?:ao|ão)\b"),
    re.compile(r"\bresgate\b"),
    re.compile(r"\bcdb\b"),
    re.compile(r"\bporquinho\b"),
    re.compile(r"\bcofrinho\b"),
    re.compile(r"\bpoupanc(?:a|a)\b"),
    re.compile(r"tesouro\s+direto"),
    re.compile(r"\binvestimento\b"),
)


def reconcile_internal_transfers(db: Session, user_id: int) -> int:
    """Detect internal transfers, credit card bill payments, and CDB/investment moves to avoid double counting."""
    accounts = list(
        db.scalars(
            select(Account).where(Account.user_id == user_id, Account.is_active.is_(True))
        ).all()
    )
    acc_ids = [a.id for a in accounts]
    if not acc_ids:
        return 0

    transfer_cat = db.scalars(
        select(Category).where(Category.type == "transfer").order_by(Category.id.asc())
    ).first()
    transfer_cat_id = transfer_cat.id if transfer_cat else None

    txs = list(
        db.scalars(
            select(Transaction)
            .where(Transaction.account_id.in_(acc_ids))
            .order_by(Transaction.date.asc(), Transaction.id.asc())
        ).all()
    )

    updated = 0
    matched_ids: set[int] = set()

    # Rule A: Keywords (card bill payments, same-owner transfers, CDB/investment moves)
    for tx in txs:
        if tx.categorization_source == "manual":
            continue
        if tx.type == "transfer" and tx.category_id == transfer_cat_id and not tx.needs_review:
            continue
        norm_desc = normalize_text(tx.description_raw or "")
        if any(pat.search(norm_desc) for pat in INTERNAL_TRANSFER_PATTERNS):
            tx.type = "transfer"
            if transfer_cat_id is not None:
                tx.category_id = transfer_cat_id
            tx.needs_review = False
            tx.categorization_source = "rule"
            tx.categorization_confidence = 0.9
            matched_ids.add(tx.id)
            updated += 1

    # Rule B: Mirror opposite-sign pairs across two different accounts within 1 day
    candidates = [
        t for t in txs
        if t.id not in matched_ids and t.type != "transfer" and t.categorization_source != "manual"
    ]
    used: set[int] = set()
    for i, a in enumerate(candidates):
        if a.id in used or abs(float(a.amount)) < 1.0:
            continue
        for b in candidates[i + 1 :]:
            if b.id in used:
                continue
            day_diff = abs((b.date - a.date).days)
            if day_diff > 1:
                if b.date > a.date:
                    break
                continue
            if a.account_id != b.account_id and a.amount == -b.amount:
                for pair_tx in (a, b):
                    pair_tx.type = "transfer"
                    if transfer_cat_id is not None:
                        pair_tx.category_id = transfer_cat_id
                    pair_tx.needs_review = False
                    pair_tx.categorization_source = "rule"
                    pair_tx.categorization_confidence = 0.9
                    used.add(pair_tx.id)
                    updated += 1
                break

    if updated > 0:
        db.commit()
    return updated
