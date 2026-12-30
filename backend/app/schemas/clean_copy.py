from datetime import date

from pydantic import BaseModel, Field


class CleanAccount(BaseModel):
    """Anonymized account view — never contains bank name, account name, or number."""

    alias: str
    account_type: str
    current_balance: float
    credit_limit: float = 0.0
    closing_day: int | None = None
    due_day: int | None = None


class CleanTransaction(BaseModel):
    """Strictly allowlisted transaction view — zero raw descriptions, names, CPFs, or notes."""

    id: int
    date: date
    amount: float
    type: str
    account_alias: str
    counterparty_alias: str | None = None
    category_name: str
    subcategory_name: str | None = None
    mcc_code: str | None = None
    installment_label: str | None = None
    needs_review: bool = False


class CleanDebt(BaseModel):
    alias: str
    debt_type: str
    total_amount: float
    remaining_balance: float
    monthly_payment: float
    interest_rate_monthly: float
    remaining_installments: int
    due_day: int
    expected_payoff_date: date | None = None


class CleanGoal(BaseModel):
    name: str
    is_emergency_fund: bool
    emergency_months_target: int
    target_amount: float
    current_amount: float
    linked_investments_total: float = 0.0
    effective_current_amount: float = 0.0
    progress_percent: float
    target_date: date | None = None
    monthly_contribution_suggested: float | None = None


class CleanBudgetItem(BaseModel):
    category_name: str
    planned_amount: float
    actual_amount: float
    remaining_amount: float
    usage_percent: float
    status: str  # green, yellow, red


class CleanCategoryBreakdown(BaseModel):
    category_name: str
    total: float
    share_percent: float


class CleanInvestment(BaseModel):
    """Anonymized investment position — never exposes broker/institution real names."""

    id: int
    asset_class: str
    subtype: str | None = None
    institution_alias: str
    amount_invested: float
    current_balance: float
    profit_amount: float
    profit_percent: float
    annual_rate: float | None = None
    rate_type: str | None = None
    due_date: date | None = None
    is_liquid: bool = False


class CleanInvestmentSummary(BaseModel):
    total_balance: float = 0.0
    total_invested: float = 0.0
    total_profit: float = 0.0
    profit_percent: float = 0.0
    liquid_balance: float = 0.0
    monthly_yields: float = 0.0
    by_class: list["CleanCategoryBreakdown"] = Field(default_factory=list)


class CleanMonthlySummary(BaseModel):
    month: str
    total_income: float
    total_expense: float
    net_balance: float
    savings_rate_percent: float
    pending_review_count: int
    total_debt_balance: float
    total_monthly_debt_payment: float
    total_liquid_balance: float
    total_credit_card_bill: float
    total_investments: float = 0.0
    net_worth: float = 0.0
    monthly_yields: float = 0.0
    avg_monthly_expense_3m: float
    emergency_fund_months_covered: float
    top_categories: list[CleanCategoryBreakdown] = Field(default_factory=list)


class CleanAiMemory(BaseModel):
    id: int
    fact_key: str
    content: str
    category: str


class CleanFinancialSnapshot(BaseModel):
    """Complete anonymized snapshot consumed exclusively by AI pipeline & Read-Only API."""

    clean_copy_verified: bool = True
    month: str
    summary: CleanMonthlySummary
    accounts: list[CleanAccount]
    budgets: list[CleanBudgetItem]
    debts: list[CleanDebt]
    goals: list[CleanGoal]
    investments_summary: CleanInvestmentSummary = Field(default_factory=CleanInvestmentSummary)
    investments: list[CleanInvestment] = Field(default_factory=list)
    transactions: list[CleanTransaction]
    memories: list[CleanAiMemory] = Field(default_factory=list)
    next_month_preview: dict = Field(default_factory=dict)
    avg_3m_by_category: list[CleanCategoryBreakdown] = Field(default_factory=list)
    recurring_summary: dict = Field(default_factory=dict)
    portfolio_yields: dict = Field(default_factory=dict)
    goals_monthly_commitment: float = 0.0
