from datetime import date as DateType, datetime
from decimal import Decimal

from pydantic import BaseModel, Field


class AccountCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    institution_name: str = Field(min_length=2, max_length=120)
    account_type: str = Field(pattern="^(checking|savings|credit_card|investment|cash)$")
    account_number: str | None = None
    credit_limit: Decimal = Decimal("0.00")
    closing_day: int | None = Field(default=None, ge=1, le=31)
    due_day: int | None = Field(default=None, ge=1, le=31)
    current_balance: Decimal = Decimal("0.00")


class AccountUpdate(BaseModel):
    name: str | None = None
    institution_name: str | None = None
    credit_limit: Decimal | None = None
    closing_day: int | None = Field(default=None, ge=1, le=31)
    due_day: int | None = Field(default=None, ge=1, le=31)
    current_balance: Decimal | None = None
    is_active: bool | None = None


class AccountResponse(BaseModel):
    id: int
    name: str
    institution_name: str
    account_type: str
    account_number: str | None = None
    credit_limit: float
    closing_day: int | None = None
    due_day: int | None = None
    current_balance: float
    clean_alias: str
    is_active: bool

    model_config = {"from_attributes": True}


class CategoryCreate(BaseModel):
    name: str = Field(min_length=2, max_length=80)
    parent_id: int | None = None
    type: str = Field(pattern="^(income|expense|transfer)$")
    icon: str = "tag"
    color: str = "#10B981"


class CategoryResponse(BaseModel):
    id: int
    name: str
    parent_id: int | None = None
    type: str
    icon: str
    color: str
    is_system: bool

    model_config = {"from_attributes": True}


class RuleCreate(BaseModel):
    name: str = Field(min_length=2, max_length=120)
    match_field: str = Field(default="description", pattern="^(description|counterparty|mcc)$")
    match_type: str = Field(default="contains", pattern="^(contains|regex|exact)$")
    pattern: str = Field(min_length=1, max_length=255)
    category_id: int
    priority: int = Field(default=100, ge=1, le=1000)
    apply_to_pending: bool = True


class RuleResponse(BaseModel):
    id: int
    name: str
    match_field: str
    match_type: str
    pattern: str
    category_id: int
    category_name: str | None = None
    priority: int
    is_active: bool
    created_at: datetime


class TransactionCreate(BaseModel):
    account_id: int
    date: DateType
    amount: Decimal
    type: str = Field(pattern="^(income|expense|transfer)$")
    description_raw: str = Field(min_length=1, max_length=500)
    counterparty_name: str | None = None
    counterparty_document: str | None = None
    mcc_code: str | None = None
    category_id: int | None = None
    notes: str | None = None
    installment_number: int | None = None
    installment_total: int | None = None


class TransactionUpdate(BaseModel):
    date: DateType | None = None
    amount: Decimal | None = None
    type: str | None = Field(default=None, pattern="^(income|expense|transfer)$")
    description_raw: str | None = None
    counterparty_name: str | None = None
    mcc_code: str | None = None
    category_id: int | None = None
    needs_review: bool | None = None
    notes: str | None = None


class CategorizeRequest(BaseModel):
    category_id: int
    create_rule: bool = False
    rule_name: str | None = None
    rule_pattern: str | None = None
    rule_match_field: str = Field(default="description", pattern="^(description|counterparty|mcc)$")
    rule_match_type: str = Field(default="contains", pattern="^(contains|regex|exact)$")
    apply_to_pending: bool = True


class TransactionResponse(BaseModel):
    id: int
    account_id: int
    account_name: str
    account_alias: str
    date: DateType
    amount: float
    type: str
    description_raw: str
    counterparty_name: str | None = None
    counterparty_document: str | None = None
    mcc_code: str | None = None
    category_id: int | None = None
    category_name: str | None = None
    category_color: str | None = None
    categorization_source: str
    categorization_confidence: float
    needs_review: bool
    notes: str | None = None
    installment_number: int | None = None
    installment_total: int | None = None
