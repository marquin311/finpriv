from datetime import date
from decimal import Decimal

from pydantic import BaseModel, Field


class DebtCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    creditor_raw: str = Field(min_length=2, max_length=160)
    debt_type: str = Field(default="loan", pattern="^(loan|financing|credit_installment|personal)$")
    total_amount: Decimal = Field(gt=0)
    remaining_balance: Decimal = Field(ge=0)
    monthly_payment: Decimal = Field(ge=0)
    interest_rate_monthly: Decimal = Field(default=Decimal("0.0000"), ge=0)
    remaining_installments: int = Field(default=1, ge=0)
    due_day: int = Field(default=10, ge=1, le=31)


class DebtUpdate(BaseModel):
    name: str | None = None
    remaining_balance: Decimal | None = Field(default=None, ge=0)
    monthly_payment: Decimal | None = Field(default=None, ge=0)
    interest_rate_monthly: Decimal | None = Field(default=None, ge=0)
    remaining_installments: int | None = Field(default=None, ge=0)
    due_day: int | None = Field(default=None, ge=1, le=31)
    is_active: bool | None = None


class GoalCreate(BaseModel):
    name: str = Field(min_length=2, max_length=160)
    is_emergency_fund: bool = False
    emergency_months_target: int = Field(default=6, ge=0, le=36)
    target_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    current_amount: Decimal = Field(default=Decimal("0.00"), ge=0)
    target_date: date | None = None
    monthly_contribution_suggested: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None


class GoalUpdate(BaseModel):
    name: str | None = None
    emergency_months_target: int | None = Field(default=None, ge=0, le=36)
    target_amount: Decimal | None = Field(default=None, ge=0)
    current_amount: Decimal | None = Field(default=None, ge=0)
    target_date: date | None = None
    monthly_contribution_suggested: Decimal | None = Field(default=None, ge=0)
    notes: str | None = None
    is_active: bool | None = None


class GoalContributionRequest(BaseModel):
    amount: Decimal = Field(gt=0)


class BudgetUpsert(BaseModel):
    month: str = Field(pattern=r"^\d{4}-\d{2}$")
    category_id: int
    planned_amount: Decimal = Field(ge=0)
