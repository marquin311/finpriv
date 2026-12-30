export type NavPage = 'home' | 'transactions' | 'dashboard' | 'investments' | 'goals' | 'plan';

export interface User {
  id: number;
  email: string;
  full_name: string;
  is_active: boolean;
}

export interface Account {
  id: number;
  name: string;
  institution_name: string;
  account_type: 'checking' | 'savings' | 'credit_card' | 'investment' | 'cash';
  account_number?: string | null;
  credit_limit: number;
  closing_day?: number | null;
  due_day?: number | null;
  current_balance: number;
  clean_alias: string;
  is_active?: boolean;
}

export interface Category {
  id: number;
  name: string;
  parent_id: number | null;
  type: 'income' | 'expense' | 'transfer';
  icon: string;
  color: string;
  is_system: boolean;
}

export interface Transaction {
  id: number;
  account_id: number;
  account_name: string;
  account_alias: string;
  date: string;
  amount: number;
  type: 'income' | 'expense' | 'transfer';
  description_raw: string;
  counterparty_name?: string | null;
  counterparty_document?: string | null;
  mcc_code?: string | null;
  category_id?: number | null;
  category_name?: string | null;
  category_color?: string | null;
  categorization_source: string;
  categorization_confidence: number;
  needs_review: boolean;
  notes?: string | null;
  installment_number?: number | null;
  installment_total?: number | null;
}

export interface TransactionsListResponse {
  items: Transaction[];
  total: number;
  page: number;
  page_size: number;
  pages: number;
}

export interface DebtItem {
  id: number;
  name: string;
  creditor_raw: string;
  clean_creditor_alias?: string;
  debt_type: string;
  total_amount: number;
  remaining_balance: number;
  monthly_payment: number;
  interest_rate_monthly: number;
  remaining_installments: number;
  due_day: number;
  expected_payoff_date?: string | null;
}

export interface HomeAlert {
  type: string;
  severity: 'red' | 'yellow' | 'indigo';
  title: string;
  description: string;
  target: string;
}

export interface RecurringItem {
  name: string;
  category: string;
  estimated_amount: number;
  due_day: number;
  source: 'subscription' | 'debt';
}

export interface DecisionRecommendation {
  id: string;
  severity: 'amber' | 'emerald' | 'violet' | 'indigo';
  title: string;
  detail: string;
  action_label: string;
  target_page: string;
  ai_prompt?: string;
}

export interface HomeDashboardData {
  month: string;
  health: {
    score: number;
    label: string;
    income: number;
    expense: number;
    free_balance: number;
    savings_rate: number;
    liquid_balance: number;
    open_card_bills: number;
    investments_total: number;
    liquid_investments_total: number;
    monthly_yields: number;
    net_worth: number;
  };
  decision_cockpit?: {
    safe_free_balance: number;
    committed_fixed_and_card: number;
    required_goals_monthly: number;
    estimated_monthly_yield: number;
    estimated_daily_yield: number;
    earmarked_investments: number;
    free_investments: number;
    card_utilization_pct: number;
    recommendations: DecisionRecommendation[];
  };
  recurring_summary?: {
    total_fixed_monthly: number;
    count: number;
    items: RecurringItem[];
  };
  accounts: Account[];
  debts_summary: {
    total_balance: number;
    total_monthly_payment: number;
    count: number;
    items: DebtItem[];
  };
  alerts: HomeAlert[];
  pending_review_count: number;
}

export interface PanelDashboardData {
  month: string;
  previous_month: string;
  comparison: {
    current_income: number;
    previous_income: number;
    current_expense: number;
    previous_expense: number;
    expense_delta_percent: number | null;
    income_delta_percent: number | null;
  };
  category_breakdown: {
    name: string;
    color: string;
    value: number;
    previous_value: number;
    delta_percent: number | null;
    share_percent: number;
  }[];
  daily_cash_flow: { day: string; income: number; expense: number; net: number }[];
  balance_evolution: { day: string; balance: number }[];
  monthly_history: { month: string; income: number; expense: number; net: number }[];
}

export interface GoalLinkedInvestment {
  link_id: number;
  investment_id: number;
  investment_name: string;
  asset_class: string;
  allocated_amount: number | null;
  effective_amount: number;
  investment_balance: number;
}

export interface GoalItem {
  id: number;
  name: string;
  is_emergency_fund: boolean;
  emergency_months_target: number;
  months_covered: number | null;
  target_amount: number;
  current_amount: number;
  effective_current_amount?: number;
  liquid_investments_included?: number;
  linked_investments?: GoalLinkedInvestment[];
  linked_investments_total?: number;
  progress_percent: number;
  raw_progress_percent: number;
  target_date?: string | null;
  monthly_contribution_suggested?: number | null;
  notes?: string | null;
}

export interface GoalsResponse {
  avg_monthly_expense_3m: number;
  liquid_investments_total?: number;
  portfolio_earmarked_total?: number;
  portfolio_free_total?: number;
  total_monthly_contribution_required?: number;
  items: GoalItem[];
}

export interface InvestmentLinkedGoal {
  link_id: number;
  goal_id: number;
  goal_name: string;
  effective_amount: number;
  is_emergency_fund: boolean;
}

export interface InvestmentItem {
  id: number;
  name: string;
  code?: string | null;
  institution_raw: string;
  clean_institution_alias: string;
  asset_class: 'fixed_income' | 'equity' | 'real_estate' | 'etf' | 'mutual_fund' | 'pension' | 'crypto' | 'other';
  asset_class_label: string;
  asset_class_color: string;
  subtype?: string | null;
  amount_invested: number;
  current_balance: number;
  profit_amount: number;
  profit_percent: number;
  annual_rate?: number | null;
  rate_type?: string | null;
  due_date?: string | null;
  is_liquid: boolean;
  notes?: string | null;
  from_pluggy: boolean;
  last_synced_at?: string | null;
  linked_goals?: InvestmentLinkedGoal[];
}

export interface InvestmentYieldItem {
  id: number;
  investment_id: number;
  investment_name: string;
  date: string;
  amount: number;
  yield_type: string;
  notes?: string | null;
}

export interface MacroRates {
  selic_annual: number;
  cdi_annual: number;
  ipca_12m: number;
  source: string;
}

export interface InvestmentYieldTracking {
  daily_gross: number;
  weekly_gross: number;
  monthly_gross: number;
  monthly_net_est: number;
  annual_gross: number;
  weighted_annual_rate_pct: number;
  active_balance: number;
  rates: MacroRates;
  snapshots_history: {
    date: string;
    total_balance: number;
    total_profit: number;
    liquid_balance: number;
  }[];
  snapshot_delta_7d: number | null;
  snapshot_delta_30d: number | null;
}

export interface InvestmentsResponse {
  month: string;
  summary: {
    total_balance: number;
    total_invested: number;
    total_profit: number;
    profit_percent: number;
    liquid_balance: number;
    monthly_yields: number;
    count: number;
    active_count?: number;
    zero_balance_count?: number;
  };
  yield_tracking?: InvestmentYieldTracking;
  allocation_earmarked?: {
    earmarked_total: number;
    free_total: number;
    by_goal: { goal_id: number; goal_name: string; amount: number }[];
  };
  by_class: {
    asset_class: string;
    name: string;
    color: string;
    value: number;
    share_percent: number;
  }[];
  monthly_yield_history: { month: string; total: number }[];
  items: InvestmentItem[];
  yields: InvestmentYieldItem[];
}

export interface PluggyConnectedItem {
  id: number;
  item_id: string;
  connector_name: string;
  status: string;
  last_synced_at?: string | null;
}

export interface CategorizationRuleItem {
  id: number;
  name: string;
  match_field: string;
  match_type: string;
  pattern: string;
  category_id: number;
  category_name?: string | null;
  priority: number;
  is_active: boolean;
}

export interface SyncLogItem {
  id: number;
  source: string;
  status: string;
  records_imported: number;
  records_skipped: number;
  error_message?: string | null;
  started_at: string;
  finished_at?: string | null;
}

export interface BudgetItem {
  id: number;
  month: string;
  category_id: number;
  category_name: string;
  category_color: string;
  planned_amount: number;
  actual_amount: number;
  committed_amount?: number;
  remaining_amount: number;
  usage_percent: number;
  status: 'green' | 'yellow' | 'red';
}

export interface BudgetsResponse {
  month: string;
  total_planned: number;
  total_actual: number;
  total_remaining: number;
  month_equation?: {
    expected_income_3m: number;
    committed_recurring: number;
    committed_card_in_month: number;
    required_goals_monthly: number;
    available_to_budget: number;
    projected_surplus: number;
  };
  items: BudgetItem[];
}

export type AiContext = 'goals' | 'plan' | 'investments' | 'general';

export interface ProposedAction {
  id: string;
  action_type: 'create_goal' | 'upsert_budget';
  title: string;
  description: string;
  payload: Record<string, unknown>;
}

export interface AiMessage {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  investigator_summary?: string | null;
  provider_used?: string | null;
  clean_copy_verified?: boolean;
  created_at?: string;
  proposed_actions?: ProposedAction[];
}

export interface InvestorQuizQuestion {
  id: string;
  question: string;
  options: { value: number; label: string }[];
}

export interface AllocationComparisonItem {
  asset_class: string;
  label: string;
  color: string;
  actual_value: number;
  actual_percent: number;
  target_percent: number;
  delta_percent: number;
  status: 'under' | 'over' | 'ok';
}

export interface InvestmentOpportunity {
  id: string;
  title: string;
  asset_class: string;
  asset_class_label: string;
  asset_class_color: string;
  risk_level: string;
  liquidity: string;
  tax_info: string;
  why_it_fits: string;
  ai_prompt: string;
  priority: boolean;
}

export interface LiveMarketIdea {
  ticker: string;
  name: string;
  asset_class: string;
  asset_class_label: string;
  segment?: string;
  price: number | null;
  change_percent: number | null;
  dividend_yield_12m?: number | null;
  last_dividend?: number | null;
  week_52_low?: number | null;
  week_52_high?: number | null;
  recommended_for_profile?: boolean;
  yield_label: string;
  source: string;
  live_quote: boolean;
  helps_diversify: boolean;
  rationale: string;
  ai_prompt: string;
}

export interface DiversificationSuggestedItem {
  ticker: string;
  name: string;
  asset_class: string;
  asset_class_label: string;
  segment: string;
  price: number;
  shares: number;
  estimated_cost: number;
  dividend_yield_12m: number | null;
  last_dividend: number | null;
  estimated_monthly_dividend: number;
}

export interface DiversificationPlan {
  contribution_amount: number;
  total_allocated: number;
  remaining_cash: number;
  estimated_monthly_dividends: number;
  class_gaps: {
    asset_class: string;
    label: string;
    actual_percent: number;
    target_percent: number;
    gap_brl: number;
  }[];
  suggested_items: DiversificationSuggestedItem[];
  ai_prompt: string;
}

export interface MarketSearchItem {
  ticker: string;
  name: string;
  asset_class: string;
  asset_class_label: string;
  segment: string;
  price: number | null;
  change_percent: number | null;
  dividend_yield_12m: number | null;
  last_dividend: number | null;
  week_52_low: number | null;
  week_52_high: number | null;
  ai_prompt: string;
}

export interface InvestorProfileResponse {
  has_profile: boolean;
  profile: {
    profile_type: 'conservador' | 'moderado' | 'arrojado';
    label: string;
    color: string;
    summary: string;
    score: number;
    horizon_months: number;
    updated_at: string;
  } | null;
  questions: InvestorQuizQuestion[];
  allocation_comparison: AllocationComparisonItem[];
  opportunities: InvestmentOpportunity[];
  market_rates?: MacroRates;
  live_market_ideas?: LiveMarketIdea[];
  diversification_plan?: DiversificationPlan | null;
  brapi_token_configured?: boolean;
  disclaimer: string;
}

export interface AiMemoryItem {
  id: number;
  fact_key: string;
  content: string;
  category: 'preference' | 'goal' | 'debt_strategy' | 'budget_rule' | 'general';
  confidence: number;
  is_active: boolean;
  created_at: string;
  updated_at: string;
}

export interface NotificationPreferences {
  enabled: boolean;
  show_amounts: boolean;
  bill_due_days_before: number;
  budget_warn_80: boolean;
  budget_over_100: boolean;
  pending_review_alert: boolean;
  daily_summary_enabled: boolean;
  daily_summary_hour: number;
  active_devices_count: number;
  push_configured: boolean;
}

export interface AlertLogItem {
  id: number;
  category: string;
  severity: 'info' | 'warning' | 'danger' | 'success';
  title: string;
  body: string;
  target_page: string;
  is_read: boolean;
  push_sent: boolean;
  created_at: string;
}

export interface AlertsListResponse {
  unread_count: number;
  items: AlertLogItem[];
}
