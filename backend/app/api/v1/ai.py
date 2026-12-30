from datetime import date
from decimal import Decimal

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.ai.pipeline import FinancialAIPipeline
from app.ai.providers import AIClient
from app.database import get_db
from app.models.ai import AiChatMessage, AiMemory
from app.models.finance import Category
from app.models.planning import Budget, Goal
from app.models.user import User
from app.privacy.sanitizer import CleanCopyService, PrivacyViolationError, normalize_text
from app.schemas.ai import (
    AiMemoryCreate,
    AiMemoryResponse,
    AiMemoryUpdate,
    ApplyActionRequest,
    ChatRequest,
    ChatResponse,
)
from app.security.auth import get_current_user

router = APIRouter(prefix="/ai", tags=["ai"])


@router.get("/status")
def ai_status(_: User = Depends(get_current_user)):
    client = AIClient()
    return {
        "clean_copy_mode": True,
        "roles": {
            "investigator": client.role_status("investigator"),
            "writer": client.role_status("writer"),
            "memory": client.role_status("memory"),
        },
    }


@router.post("/chat", response_model=ChatResponse)
async def ai_chat(
    payload: ChatRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    pipeline = FinancialAIPipeline()
    try:
        result = await pipeline.run_chat(
            db=db,
            user_id=current_user.id,
            message=payload.message,
            month=payload.month,
            session_id=payload.session_id,
            context=payload.context,
        )
    except PrivacyViolationError as exc:
        raise HTTPException(status_code=status.HTTP_500_INTERNAL_SERVER_ERROR, detail=str(exc))
    except Exception as exc:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Assistente IA temporariamente indisponível: {type(exc).__name__}.",
        )
    return ChatResponse(**result)


@router.post("/actions/apply")
def apply_ai_action(
    payload: ApplyActionRequest,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    data = payload.payload or {}
    if payload.action_type == "create_goal":
        name = str(data.get("name") or "Nova Meta").strip()[:160]
        target = Decimal(str(data.get("target_amount") or 0)).quantize(Decimal("0.01"))
        current = Decimal(str(data.get("current_amount") or 0)).quantize(Decimal("0.01"))
        monthly_raw = data.get("monthly_contribution_suggested")
        monthly = Decimal(str(monthly_raw)).quantize(Decimal("0.01")) if monthly_raw is not None else None
        target_dt_raw = data.get("target_date")
        target_dt = date.fromisoformat(str(target_dt_raw)[:10]) if target_dt_raw else None

        goal = Goal(
            user_id=current_user.id,
            name=name,
            is_emergency_fund=bool(data.get("is_emergency_fund", False)),
            emergency_months_target=int(data.get("emergency_months_target", 6) or 0),
            target_amount=target,
            current_amount=current,
            target_date=target_dt,
            monthly_contribution_suggested=monthly,
            notes=str(data.get("notes") or "")[:500] or None,
            is_active=True,
        )
        db.add(goal)
        db.commit()
        db.refresh(goal)
        return {"ok": True, "created_id": goal.id, "message": f'Meta "{goal.name}" adicionada!'}

    if payload.action_type == "upsert_budget":
        month = str(data.get("month") or date.today().strftime("%Y-%m"))
        items = data.get("items") or []
        if not items and data.get("category_name"):
            items = [{"category_name": data["category_name"], "planned_amount": data.get("planned_amount", 0)}]

        cats = list(db.scalars(select(Category).where(Category.type == "expense")).all())
        cat_by_norm = {normalize_text(c.name): c for c in cats}

        updated = 0
        for item in items:
            raw_cat_name = str(item.get("category_name") or "").strip()
            cat = cat_by_norm.get(normalize_text(raw_cat_name))
            if not cat:
                continue
            root_id = cat.parent_id if cat.parent_id else cat.id
            amt = Decimal(str(item.get("planned_amount") or 0)).quantize(Decimal("0.01"))
            existing = db.scalars(
                select(Budget).where(
                    Budget.user_id == current_user.id,
                    Budget.month == month,
                    Budget.category_id == root_id,
                )
            ).first()
            if existing:
                existing.planned_amount = amt
            else:
                db.add(
                    Budget(
                        user_id=current_user.id,
                        month=month,
                        category_id=root_id,
                        planned_amount=amt,
                    )
                )
            updated += 1
        db.commit()
        return {"ok": True, "count": updated, "message": f"{updated} teto(s) aplicado(s) ao Plano de {month}!"}

    raise HTTPException(status_code=400, detail="Tipo de ação inválido.")


@router.get("/history")
def ai_history(
    session_id: str = Query(default="default"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    rows = db.scalars(
        select(AiChatMessage)
        .where(AiChatMessage.session_id == session_id)
        .order_by(AiChatMessage.id.asc())
        .limit(100)
    ).all()
    return [
        {
            "id": r.id,
            "role": r.role,
            "content": r.content,
            "investigator_summary": r.investigator_summary,
            "provider_used": r.provider_used,
            "clean_copy_verified": r.clean_copy_verified,
            "created_at": r.created_at,
        }
        for r in rows
    ]


@router.delete("/history")
def clear_ai_history(
    session_id: str = Query(default="default"),
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    db.execute(delete(AiChatMessage).where(AiChatMessage.session_id == session_id))
    db.commit()
    return {"ok": True}


@router.get("/memory", response_model=list[AiMemoryResponse])
def list_memories(
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    return list(
        db.scalars(
            select(AiMemory)
            .where(AiMemory.is_active.is_(True))
            .order_by(AiMemory.updated_at.desc())
        ).all()
    )


@router.post("/memory", response_model=AiMemoryResponse, status_code=status.HTTP_201_CREATED)
def create_memory(
    payload: AiMemoryCreate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    clean = CleanCopyService(db, user_id=current_user.id)
    sanitized_content = clean.sanitize_user_text(payload.content)
    existing = db.scalars(select(AiMemory).where(AiMemory.fact_key == payload.fact_key)).first()
    if existing:
        existing.content = sanitized_content
        existing.category = payload.category
        existing.confidence = payload.confidence
        existing.is_active = True
        db.commit()
        db.refresh(existing)
        return existing

    mem = AiMemory(
        fact_key=payload.fact_key.strip(),
        content=sanitized_content,
        category=payload.category,
        confidence=payload.confidence,
        is_active=True,
    )
    db.add(mem)
    db.commit()
    db.refresh(mem)
    return mem


@router.patch("/memory/{memory_id}", response_model=AiMemoryResponse)
def update_memory(
    memory_id: int,
    payload: AiMemoryUpdate,
    current_user: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mem = db.get(AiMemory, memory_id)
    if not mem:
        raise HTTPException(status_code=404, detail="Memória não encontrada.")
    clean = CleanCopyService(db, user_id=current_user.id)
    data = payload.model_dump(exclude_unset=True)
    if "content" in data and data["content"] is not None:
        data["content"] = clean.sanitize_user_text(data["content"])
    for field, value in data.items():
        setattr(mem, field, value)
    db.commit()
    db.refresh(mem)
    return mem


@router.delete("/memory/{memory_id}")
def delete_memory(
    memory_id: int,
    _: User = Depends(get_current_user),
    db: Session = Depends(get_db),
):
    mem = db.get(AiMemory, memory_id)
    if not mem:
        raise HTTPException(status_code=404, detail="Memória não encontrada.")
    db.delete(mem)
    db.commit()
    return {"ok": True}
