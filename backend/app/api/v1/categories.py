from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.database import get_db
from app.models.finance import CategorizationRule, Category, MccMapping
from app.models.user import User
from app.schemas.finance import CategoryCreate, CategoryResponse, RuleCreate, RuleResponse
from app.security.auth import get_current_user
from app.services.categorizer import reapply_rules_to_pending

router = APIRouter(tags=["categories"])


@router.get("/categories", response_model=list[CategoryResponse])
def list_categories(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list(
        db.scalars(select(Category).order_by(Category.type.asc(), Category.parent_id.asc().nullsfirst(), Category.name.asc())).all()
    )


@router.post("/categories", response_model=CategoryResponse, status_code=status.HTTP_201_CREATED)
def create_category(
    payload: CategoryCreate,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = Category(
        name=payload.name.strip(),
        parent_id=payload.parent_id,
        type=payload.type,
        icon=payload.icon,
        color=payload.color,
        is_system=False,
    )
    db.add(cat)
    db.commit()
    db.refresh(cat)
    return cat


@router.get("/mcc-mappings")
def list_mcc_mappings(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cats = {c.id: c.name for c in db.scalars(select(Category)).all()}
    rows = db.scalars(select(MccMapping).order_by(MccMapping.mcc_code.asc())).all()
    return [
        {
            "id": m.id,
            "mcc_code": m.mcc_code,
            "description": m.description,
            "category_id": m.category_id,
            "category_name": cats.get(m.category_id),
        }
        for m in rows
    ]


@router.get("/rules", response_model=list[RuleResponse])
def list_rules(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cats = {c.id: c.name for c in db.scalars(select(Category)).all()}
    rows = db.scalars(
        select(CategorizationRule).order_by(CategorizationRule.priority.asc(), CategorizationRule.id.desc())
    ).all()
    return [
        RuleResponse(
            id=r.id,
            name=r.name,
            match_field=r.match_field,
            match_type=r.match_type,
            pattern=r.pattern,
            category_id=r.category_id,
            category_name=cats.get(r.category_id),
            priority=r.priority,
            is_active=r.is_active,
            created_at=r.created_at,
        )
        for r in rows
    ]


@router.post("/rules", response_model=RuleResponse, status_code=status.HTTP_201_CREATED)
def create_rule(
    payload: RuleCreate,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    cat = db.get(Category, payload.category_id)
    if not cat:
        raise HTTPException(status_code=404, detail="Categoria não encontrada.")

    rule = CategorizationRule(
        name=payload.name.strip(),
        match_field=payload.match_field,
        match_type=payload.match_type,
        pattern=payload.pattern.strip(),
        category_id=payload.category_id,
        priority=payload.priority,
        is_active=True,
    )
    db.add(rule)
    db.commit()
    db.refresh(rule)

    if payload.apply_to_pending:
        reapply_rules_to_pending(db)

    return RuleResponse(
        id=rule.id,
        name=rule.name,
        match_field=rule.match_field,
        match_type=rule.match_type,
        pattern=rule.pattern,
        category_id=rule.category_id,
        category_name=cat.name,
        priority=rule.priority,
        is_active=rule.is_active,
        created_at=rule.created_at,
    )


@router.delete("/rules/{rule_id}")
def delete_rule(
    rule_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rule = db.get(CategorizationRule, rule_id)
    if not rule:
        raise HTTPException(status_code=404, detail="Regra não encontrada.")
    db.delete(rule)
    db.commit()
    return {"ok": True}
