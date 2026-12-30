from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, Field


class ChatRequest(BaseModel):
    message: str = Field(min_length=1, max_length=2000)
    month: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}$")
    session_id: str = "default"
    context: str | None = None  # goals | plan | investments | general


class ProposedAction(BaseModel):
    id: str
    action_type: Literal["create_goal", "upsert_budget"]
    title: str
    description: str
    payload: dict[str, Any]


class ApplyActionRequest(BaseModel):
    action_type: Literal["create_goal", "upsert_budget"]
    payload: dict[str, Any]


class ChatResponse(BaseModel):
    reply: str
    investigator_summary: str
    clean_copy_verified: bool = True
    provider_used: str
    memories_updated: int = 0
    month: str
    proposed_actions: list[ProposedAction] = Field(default_factory=list)


class AiMemoryCreate(BaseModel):
    fact_key: str = Field(min_length=2, max_length=120)
    content: str = Field(min_length=3, max_length=1000)
    category: str = Field(default="general", pattern="^(preference|goal|debt_strategy|budget_rule|general)$")
    confidence: float = Field(default=0.9, ge=0.0, le=1.0)


class AiMemoryUpdate(BaseModel):
    content: str | None = Field(default=None, min_length=3, max_length=1000)
    category: str | None = Field(default=None, pattern="^(preference|goal|debt_strategy|budget_rule|general)$")
    is_active: bool | None = None


class AiMemoryResponse(BaseModel):
    id: int
    fact_key: str
    content: str
    category: str
    confidence: float
    is_active: bool
    created_at: datetime
    updated_at: datetime

    model_config = {"from_attributes": True}
