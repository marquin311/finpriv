import {
  AlertTriangle,
  ArrowDownRight,
  ArrowUpRight,
  CalendarClock,
  CreditCard,
  Landmark,
  Plus,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  TrendingUp,
  Wallet,
} from 'lucide-react';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api } from '../api/client';
import { Modal } from '../components/common/Modal';
import { MoneyValue } from '../components/common/MoneyValue';
import { OpenFinanceConnect } from '../components/integrations/OpenFinanceConnect';
import type { HomeDashboardData, NavPage } from '../types/api';

interface HomePageProps {
  month: string;
  onNavigate: (page: NavPage, opts?: { needsReview?: boolean }) => void;
  onOpenAi: () => void;
  onAskAi?: (prompt: string) => void;
}

export function HomePage({ month, onNavigate, onOpenAi, onAskAi }: HomePageProps) {
  const [data, setData] = useState<HomeDashboardData | null>(null);
  const [loading, setLoading] = useState(true);
  const [syncing, setSyncing] = useState(false);
  const [syncFeedback, setSyncFeedback] = useState<string | null>(null);
  const [debtModalOpen, setDebtModalOpen] = useState(false);
  const [debtForm, setDebtForm] = useState({
    name: '',
    creditor_raw: '',
    debt_type: 'loan',
    total_amount: '',
    remaining_balance: '',
    monthly_payment: '',
    interest_rate_monthly: '0.012',
    remaining_installments: '12',
    due_day: '10',
  });

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const resp = await api.get<HomeDashboardData>(`/dashboard/home?month=${month}`);
      setData(resp);
    } finally {
      setLoading(false);
    }
  }, [month]);

  useEffect(() => {
    load();
  }, [load]);

  const handleSyncNow = async () => {
    setSyncing(true);
    setSyncFeedback(null);
    try {
      const res = await api.post<{
        status: string;
        imported?: number;
        investments_synced?: number;
        transfers_reconciled?: number;
        message?: string;
      }>('/sync/pluggy');
      setSyncFeedback(
        res.status === 'skipped'
          ? res.message || 'Pluggy não configurado.'
          : `Sync concluído: +${res.imported ?? 0} lançamentos, ${res.investments_synced ?? 0} investimentos e ${res.transfers_reconciled ?? 0} reconciliações.`
      );
      load();
    } catch (err) {
      setSyncFeedback(err instanceof Error ? err.message : 'Erro ao sincronizar.');
    } finally {
      setSyncing(false);
    }
  };

  const handleCreateDebt = async (e: FormEvent) => {
    e.preventDefault();
    await api.post('/debts', {
      ...debtForm,
      total_amount: Number(debtForm.total_amount),
      remaining_balance: Number(debtForm.remaining_balance),
      monthly_payment: Number(debtForm.monthly_payment),
      interest_rate_monthly: Number(debtForm.interest_rate_monthly),
      remaining_installments: Number(debtForm.remaining_installments),
      due_day: Number(debtForm.due_day),
    });
    setDebtModalOpen(false);
    setDebtForm({
      name: '',
      creditor_raw: '',
      debt_type: 'loan',
      total_amount: '',
      remaining_balance: '',
      monthly_payment: '',
      interest_rate_monthly: '0.012',
      remaining_installments: '12',
      due_day: '10',
    });
    load();
  };

  if (loading || !data) {
    return (
      <div className="space-y-4">
        <div className="h-44 animate-pulse rounded-2xl bg-surface" />
        <div className="grid gap-4 md:grid-cols-2">
          <div className="h-48 animate-pulse rounded-2xl bg-surface" />
          <div className="h-48 animate-pulse rounded-2xl bg-surface" />
        </div>
      </div>
    );
  }

  const { health, accounts, debts_summary, alerts } = data;
  const scoreColor =
    health.score >= 80
      ? 'text-emerald-400 bg-emerald-500/15 ring-emerald-500/30'
      : health.score >= 60
      ? 'text-teal-300 bg-teal-500/15 ring-teal-500/30'
      : health.score >= 40
      ? 'text-amber-300 bg-amber-500/15 ring-amber-500/30'
      : 'text-red-400 bg-red-500/15 ring-red-500/30';

  const bankAccounts = accounts.filter((a) => a.account_type !== 'credit_card');
  const cards = accounts.filter((a) => a.account_type === 'credit_card');

  return (
    <div className="space-y-5">
      {/* Hero Financial Health Card */}
      <section className="card relative overflow-hidden">
        <div className="pointer-events-none absolute -right-12 -top-12 h-40 w-40 rounded-full bg-emerald-500/10 blur-3xl" />
        <div className="flex flex-wrap items-start justify-between gap-4">
          <div>
            <div className="flex items-center gap-2 text-xs text-slate-400">
              <ShieldCheck className="h-3.5 w-3.5 text-emerald-400" />
              <span>Saúde financeira do mês</span>
            </div>
            <div className="mt-2 flex items-baseline gap-3">
              <span className={`inline-flex items-center gap-1.5 rounded-full px-3 py-1 text-xs font-semibold ring-1 ${scoreColor}`}>
                {health.score}/100 · {health.label}
              </span>
              <span className="text-xs text-slate-400">
                Poupança: <strong className="text-emerald-400">{health.savings_rate.toFixed(1)}%</strong>
              </span>
            </div>
          </div>

          <button type="button" onClick={onOpenAi} className="btn-ai text-xs py-1.5 px-3">
            <Sparkles className="h-3.5 w-3.5" />
            Diagnosticar com IA
          </button>
        </div>

        <div className="mt-5 grid grid-cols-2 gap-3 sm:grid-cols-4">
          <div className="rounded-xl border border-border bg-canvas/60 p-3">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <ArrowUpRight className="h-3.5 w-3.5 text-emerald-400" />
              Receitas
            </div>
            <div className="mt-1 text-base font-semibold text-emerald-400 sm:text-lg">
              <MoneyValue value={health.income} />
            </div>
          </div>

          <div className="rounded-xl border border-border bg-canvas/60 p-3">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <ArrowDownRight className="h-3.5 w-3.5 text-red-400" />
              Despesas
            </div>
            <div className="mt-1 text-base font-semibold text-slate-100 sm:text-lg">
              <MoneyValue value={health.expense} />
            </div>
          </div>

          <div className="rounded-xl border border-border bg-canvas/60 p-3">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <TrendingUp className="h-3.5 w-3.5 text-emerald-400" />
              Saldo livre projetado
            </div>
            <div
              className={`mt-1 text-base font-semibold sm:text-lg ${
                health.free_balance >= 0 ? 'text-emerald-300' : 'text-red-400'
              }`}
            >
              <MoneyValue value={health.free_balance} showSign />
            </div>
          </div>

          <div className="rounded-xl border border-border bg-canvas/60 p-3">
            <div className="flex items-center gap-1.5 text-[11px] text-slate-400">
              <Wallet className="h-3.5 w-3.5 text-cyan-400" />
              Patrimônio líquido
            </div>
            <div
              className={`mt-1 text-base font-semibold sm:text-lg ${
                health.net_worth >= 0 ? 'text-cyan-300' : 'text-red-400'
              }`}
            >
              <MoneyValue value={health.net_worth} showSign />
            </div>
            <p className="mt-0.5 text-[10px] text-slate-500">
              Invest.: <MoneyValue value={health.investments_total} />
            </p>
          </div>
        </div>
      </section>

      {/* 360° Decision Cockpit */}
      {data.decision_cockpit && (
        <section className="card space-y-4 border-violet-500/25 bg-gradient-to-br from-violet-500/5 via-surface to-surface">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <Sparkles className="h-4 w-4 text-violet-300" />
                Central de Decisões do Mês
              </h2>
              <p className="text-[11px] text-slate-400">
                Visão conectada entre caixa, cartão, metas e rendimento da carteira
              </p>
            </div>
            <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-[10px] font-medium text-emerald-300">
              Carteira rende ~<MoneyValue value={data.decision_cockpit.estimated_monthly_yield} />/mês líq.
            </span>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Margem livre pós-metas</p>
              <p
                className={`mt-1 text-sm font-semibold ${
                  data.decision_cockpit.safe_free_balance >= 0 ? 'text-emerald-300' : 'text-red-400'
                }`}
              >
                <MoneyValue value={data.decision_cockpit.safe_free_balance} showSign />
              </p>
            </div>
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Aporte mensal metas</p>
              <p className="mt-1 text-sm font-semibold text-violet-300">
                <MoneyValue value={data.decision_cockpit.required_goals_monthly} />
              </p>
            </div>
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Uso do cartão</p>
              <p className="mt-1 text-sm font-semibold text-slate-100">
                {data.decision_cockpit.card_utilization_pct.toFixed(0)}%
              </p>
            </div>
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Carteira livre p/ metas</p>
              <p className="mt-1 text-sm font-semibold text-cyan-300">
                <MoneyValue value={data.decision_cockpit.free_investments} />
              </p>
            </div>
          </div>

          {data.decision_cockpit.recommendations.length > 0 && (
            <div className="grid gap-2.5 md:grid-cols-3">
              {data.decision_cockpit.recommendations.map((rec) => {
                const style =
                  rec.severity === 'amber'
                    ? 'border-amber-500/35 bg-amber-500/5'
                    : rec.severity === 'emerald'
                    ? 'border-emerald-500/35 bg-emerald-500/5'
                    : rec.severity === 'violet'
                    ? 'border-violet-500/35 bg-violet-500/5'
                    : 'border-indigo-500/35 bg-indigo-500/5';
                return (
                  <div key={rec.id} className={`flex flex-col justify-between rounded-xl border p-3 space-y-2 ${style}`}>
                    <div>
                      <p className="text-xs font-semibold text-white">{rec.title}</p>
                      <p className="mt-1 text-[11px] leading-relaxed text-slate-400">{rec.detail}</p>
                    </div>
                    <div className="flex flex-wrap gap-1.5 pt-1">
                      <button
                        type="button"
                        onClick={() =>
                          rec.target_page === 'transactions_review'
                            ? onNavigate('transactions', { needsReview: true })
                            : onNavigate(rec.target_page as NavPage)
                        }
                        className="rounded-lg border border-border bg-canvas/70 px-2.5 py-1 text-[10px] font-medium text-slate-200 hover:bg-elevated"
                      >
                        {rec.action_label}
                      </button>
                      {rec.ai_prompt && onAskAi && (
                        <button
                          type="button"
                          onClick={() => onAskAi(rec.ai_prompt!)}
                          className="rounded-lg border border-violet-500/35 bg-violet-500/15 px-2.5 py-1 text-[10px] font-medium text-violet-200 hover:bg-violet-500/25"
                        >
                          Perguntar à IA
                        </button>
                      )}
                    </div>
                  </div>
                );
              })}
            </div>
          )}
        </section>
      )}

      {/* Quick Alerts */}
      {alerts.length > 0 && (
        <section className="space-y-2">
          <h2 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Alertas rápidos
          </h2>
          <div className="grid gap-2 sm:grid-cols-2">
            {alerts.slice(0, 4).map((alert, idx) => {
              const style =
                alert.severity === 'red'
                  ? 'border-red-500/35 bg-red-500/10 text-red-200'
                  : alert.severity === 'yellow'
                  ? 'border-amber-500/35 bg-amber-500/10 text-amber-200'
                  : 'border-indigo-500/35 bg-indigo-500/10 text-indigo-200';
              return (
                <button
                  key={idx}
                  type="button"
                  onClick={() =>
                    alert.target === 'transactions_review'
                      ? onNavigate('transactions', { needsReview: true })
                      : onNavigate('plan')
                  }
                  className={`flex items-start gap-2.5 rounded-xl border p-3 text-left transition hover:brightness-110 ${style}`}
                >
                  <AlertTriangle className="mt-0.5 h-4 w-4 shrink-0" />
                  <div>
                    <p className="text-xs font-semibold">{alert.title}</p>
                    <p className="mt-0.5 text-[11px] opacity-85">{alert.description}</p>
                  </div>
                </button>
              );
            })}
          </div>
        </section>
      )}

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Accounts & Credit Cards */}
        <section className="card space-y-4">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <Landmark className="h-4 w-4 text-emerald-400" />
              Contas e faturas abertas
            </h2>
            <div className="flex items-center gap-2">
              <button
                type="button"
                onClick={handleSyncNow}
                disabled={syncing}
                className="btn-ghost text-xs py-1.5 px-2.5"
                title="Sincronizar bancos conectados na Pluggy"
              >
                <RefreshCw className={`h-3.5 w-3.5 text-emerald-400 ${syncing ? 'animate-spin' : ''}`} />
                <span className="hidden sm:inline">{syncing ? 'Sincronizando...' : 'Sincronizar'}</span>
              </button>
              <OpenFinanceConnect onConnected={load} />
            </div>
          </div>
          {syncFeedback && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
              {syncFeedback}
            </div>
          )}

          <div className="space-y-2.5">
            {bankAccounts.map((acc) => (
              <div
                key={acc.id}
                className="flex items-center justify-between rounded-xl border border-border bg-canvas/50 px-3.5 py-2.5"
              >
                <div>
                  <p className="text-sm font-medium text-slate-100">{acc.name}</p>
                  <p className="text-[11px] text-slate-500">
                    {acc.institution_name} · alias IA: <span className="text-emerald-400/80">{acc.clean_alias}</span>
                  </p>
                </div>
                <div className="text-sm font-semibold text-emerald-300">
                  <MoneyValue value={acc.current_balance} />
                </div>
              </div>
            ))}

            {cards.map((card) => {
              const bill = Math.abs(card.current_balance);
              const pct = card.credit_limit > 0 ? Math.min(100, (bill / card.credit_limit) * 100) : 0;
              return (
                <div
                  key={card.id}
                  className="rounded-xl border border-border bg-canvas/50 px-3.5 py-2.5"
                >
                  <div className="flex items-center justify-between">
                    <div className="flex items-center gap-2">
                      <CreditCard className="h-4 w-4 text-violet-400" />
                      <div>
                        <p className="text-sm font-medium text-slate-100">{card.name}</p>
                        <p className="text-[11px] text-slate-500">
                          Venc. dia {card.due_day || '-'} · alias IA: <span className="text-violet-300/80">{card.clean_alias}</span>
                        </p>
                      </div>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-semibold text-slate-100">
                        <MoneyValue value={bill} />
                      </p>
                      <p className="text-[10px] text-slate-500">
                        {card.credit_limit > 0 ? (
                          <>de <MoneyValue value={card.credit_limit} /></>
                        ) : (
                          'Sem limite informado'
                        )}
                      </p>
                    </div>
                  </div>
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-elevated">
                    <div
                      className={`h-full rounded-full ${
                        pct > 80 ? 'bg-amber-400' : 'bg-violet-500'
                      }`}
                      style={{ width: `${pct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </section>

        {/* Debts & Installments Panel */}
        <section className="card space-y-4">
          <div className="flex items-center justify-between">
            <div>
              <h2 className="text-sm font-semibold text-white">Dívidas e parcelamentos</h2>
              <p className="text-[11px] text-slate-400">
                Saldo total: <MoneyValue value={debts_summary.total_balance} className="text-red-300 font-medium" /> ·{' '}
                <MoneyValue value={debts_summary.total_monthly_payment} className="text-slate-200" />/mês
              </p>
            </div>
            <button
              type="button"
              onClick={() => setDebtModalOpen(true)}
              className="btn-ghost py-1.5 px-2.5 text-xs"
            >
              <Plus className="h-3.5 w-3.5" />
              Adicionar
            </button>
          </div>

          <div className="space-y-2.5">
            {debts_summary.items.map((d) => {
              const paidPct =
                d.total_amount > 0
                  ? Math.max(0, Math.min(100, ((d.total_amount - d.remaining_balance) / d.total_amount) * 100))
                  : 0;
              return (
                <div key={d.id} className="rounded-xl border border-border bg-canvas/50 p-3">
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <p className="text-sm font-medium text-slate-100">{d.name}</p>
                      <p className="text-[11px] text-slate-500">
                        {d.creditor_raw} · {d.remaining_installments}x ·{' '}
                        {(d.interest_rate_monthly * 100).toFixed(2)}% a.m.
                      </p>
                    </div>
                    <div className="text-right">
                      <p className="text-sm font-semibold text-red-300">
                        <MoneyValue value={d.remaining_balance} />
                      </p>
                      <p className="text-[11px] text-slate-400">
                        <MoneyValue value={d.monthly_payment} />/mês
                      </p>
                    </div>
                  </div>
                  <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-elevated">
                    <div
                      className="h-full rounded-full bg-emerald-500"
                      style={{ width: `${paidPct}%` }}
                    />
                  </div>
                  <div className="mt-1.5 flex items-center justify-between text-[10px] text-slate-500">
                    <span>{paidPct.toFixed(0)}% quitado</span>
                    <span>
                      Quitação prevista:{' '}
                      {d.expected_payoff_date
                        ? new Date(d.expected_payoff_date + 'T12:00:00').toLocaleDateString('pt-BR', {
                            month: 'short',
                            year: 'numeric',
                          })
                        : '-'}
                    </span>
                  </div>
                </div>
              );
            })}
            {debts_summary.items.length === 0 && (
              <p className="py-6 text-center text-xs text-emerald-400">
                Nenhuma dívida ativa registrada.
              </p>
            )}
          </div>
        </section>
      </div>

      {/* Recurring Bills & Upcoming Due Dates */}
      {data.recurring_summary && data.recurring_summary.items.length > 0 && (
        <section className="card space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
              <CalendarClock className="h-4 w-4 text-cyan-400" />
              Recorrências e próximos vencimentos
            </h2>
            <span className="text-xs text-slate-400">
              Custo fixo estimado:{' '}
              <MoneyValue value={data.recurring_summary.total_fixed_monthly} className="font-semibold text-slate-200" />
              /mês
            </span>
          </div>
          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
            {data.recurring_summary.items.map((item, idx) => (
              <div
                key={`${item.name}-${idx}`}
                className="flex items-center justify-between rounded-xl border border-border bg-canvas/50 px-3 py-2 text-xs"
              >
                <div className="min-w-0 pr-2">
                  <p className="truncate font-medium text-slate-200">{item.name}</p>
                  <p className="text-[10px] text-slate-500">
                    Dia {item.due_day} · {item.category}
                  </p>
                </div>
                <MoneyValue value={item.estimated_amount} className="shrink-0 font-semibold text-slate-100" />
              </div>
            ))}
          </div>
        </section>
      )}

      {/* Add Debt Modal */}
      <Modal open={debtModalOpen} title="Nova dívida ou parcelamento" onClose={() => setDebtModalOpen(false)}>
        <form onSubmit={handleCreateDebt} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Descrição</label>
            <input
              required
              value={debtForm.name}
              onChange={(e) => setDebtForm({ ...debtForm, name: e.target.value })}
              className="input-field"
              placeholder="Ex: Financiamento Auto"
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Credor (anonimizado p/ IA)</label>
              <input
                required
                value={debtForm.creditor_raw}
                onChange={(e) => setDebtForm({ ...debtForm, creditor_raw: e.target.value })}
                className="input-field"
                placeholder="Ex: Banco X"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Tipo</label>
              <select
                value={debtForm.debt_type}
                onChange={(e) => setDebtForm({ ...debtForm, debt_type: e.target.value })}
                className="input-field"
              >
                <option value="loan">Empréstimo</option>
                <option value="financing">Financiamento</option>
                <option value="credit_installment">Parcelamento</option>
                <option value="personal">Pessoal</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor total (R$)</label>
              <input
                required
                type="number"
                step="0.01"
                value={debtForm.total_amount}
                onChange={(e) => setDebtForm({ ...debtForm, total_amount: e.target.value })}
                className="input-field"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Saldo devedor (R$)</label>
              <input
                required
                type="number"
                step="0.01"
                value={debtForm.remaining_balance}
                onChange={(e) => setDebtForm({ ...debtForm, remaining_balance: e.target.value })}
                className="input-field"
              />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Parcela (R$)</label>
              <input
                required
                type="number"
                step="0.01"
                value={debtForm.monthly_payment}
                onChange={(e) => setDebtForm({ ...debtForm, monthly_payment: e.target.value })}
                className="input-field"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Parcelas rest.</label>
              <input
                required
                type="number"
                value={debtForm.remaining_installments}
                onChange={(e) => setDebtForm({ ...debtForm, remaining_installments: e.target.value })}
                className="input-field"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Juros a.m.</label>
              <input
                type="number"
                step="0.0001"
                value={debtForm.interest_rate_monthly}
                onChange={(e) => setDebtForm({ ...debtForm, interest_rate_monthly: e.target.value })}
                className="input-field"
              />
            </div>
          </div>
          <button type="submit" className="btn-primary w-full">
            Salvar dívida
          </button>
        </form>
      </Modal>
    </div>
  );
}
