import { useEffect, useState } from 'react';
import {
  Area,
  AreaChart,
  Bar,
  BarChart,
  CartesianGrid,
  Cell,
  Pie,
  PieChart,
  ResponsiveContainer,
  Tooltip,
  XAxis,
  YAxis,
} from 'recharts';
import { api, formatBRL } from '../api/client';
import { MoneyValue } from '../components/common/MoneyValue';
import { usePrivacy } from '../contexts/PrivacyContext';
import type { PanelDashboardData } from '../types/api';

interface DashboardPageProps {
  month: string;
}

export function DashboardPage({ month }: DashboardPageProps) {
  const { blurValues } = usePrivacy();
  const [data, setData] = useState<PanelDashboardData | null>(null);

  useEffect(() => {
    api.get<PanelDashboardData>(`/dashboard/panel?month=${month}`).then(setData);
  }, [month]);

  if (!data) {
    return <div className="h-96 animate-pulse rounded-2xl bg-surface" />;
  }

  const fmtTick = (v: number) => (blurValues ? '•••' : `R$${Math.round(v)}`);
  const fmtTooltip = (v: number) => (blurValues ? 'R$ •••••' : formatBRL(v));

  return (
    <div className="space-y-5">
      <div>
        <h1 className="text-lg font-semibold text-white">Painel do Mês</h1>
        <p className="text-xs text-slate-400">
          Comparativo direto com {data.previous_month}
        </p>
      </div>

      {/* Month-over-Month summary */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Receita atual</p>
          <p className="mt-1 text-base font-semibold text-emerald-400">
            <MoneyValue value={data.comparison.current_income} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Receita anterior</p>
          <p className="mt-1 text-base font-semibold text-slate-300">
            <MoneyValue value={data.comparison.previous_income} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Despesa atual</p>
          <p className="mt-1 text-base font-semibold text-slate-100">
            <MoneyValue value={data.comparison.current_expense} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Variação despesas</p>
          <p
            className={`mt-1 text-base font-semibold ${
              (data.comparison.expense_delta_percent ?? 0) > 0 ? 'text-red-400' : 'text-emerald-400'
            }`}
          >
            {data.comparison.expense_delta_percent !== null
              ? `${data.comparison.expense_delta_percent > 0 ? '+' : ''}${data.comparison.expense_delta_percent}%`
              : '-'}
          </p>
        </div>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        {/* Category Donut */}
        <section className="card">
          <h2 className="mb-3 text-sm font-semibold text-white">Gastos por categoria</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <PieChart>
                <Pie
                  data={data.category_breakdown}
                  dataKey="value"
                  nameKey="name"
                  cx="50%"
                  cy="50%"
                  innerRadius={58}
                  outerRadius={90}
                  paddingAngle={2}
                >
                  {data.category_breakdown.map((entry) => (
                    <Cell key={entry.name} fill={entry.color} stroke="transparent" />
                  ))}
                </Pie>
                <Tooltip
                  formatter={(v: number) => fmtTooltip(v)}
                  contentStyle={{ backgroundColor: '#12161F', borderColor: '#222938', borderRadius: 12, fontSize: 12, color: '#F1F5F9' }}
                  itemStyle={{ color: '#F1F5F9' }}
                  labelStyle={{ color: '#94A3B8', fontWeight: 600 }}
                />
              </PieChart>
            </ResponsiveContainer>
          </div>
          <div className="mt-2 space-y-1.5">
            {data.category_breakdown.slice(0, 6).map((c) => (
              <div key={c.name} className="flex items-center justify-between text-xs">
                <div className="flex items-center gap-2">
                  <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: c.color }} />
                  <span className="text-slate-300">{c.name}</span>
                </div>
                <div className="flex items-center gap-2">
                  <span className="text-slate-500">{c.share_percent}%</span>
                  <MoneyValue value={c.value} className="font-medium text-slate-100" />
                </div>
              </div>
            ))}
          </div>
        </section>

        {/* Balance Evolution */}
        <section className="card">
          <h2 className="mb-3 text-sm font-semibold text-white">Evolução do saldo no mês</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <AreaChart data={data.balance_evolution}>
                <defs>
                  <linearGradient id="emeraldGrad" x1="0" y1="0" x2="0" y2="1">
                    <stop offset="5%" stopColor="#10B981" stopOpacity={0.35} />
                    <stop offset="95%" stopColor="#10B981" stopOpacity={0.0} />
                  </linearGradient>
                </defs>
                <CartesianGrid strokeDasharray="3 3" stroke="#222938" />
                <XAxis dataKey="day" tick={{ fill: '#64748B', fontSize: 10 }} interval={4} />
                <YAxis tickFormatter={fmtTick} tick={{ fill: '#64748B', fontSize: 10 }} width={62} />
                <Tooltip
                  formatter={(v: number) => fmtTooltip(v)}
                  contentStyle={{ backgroundColor: '#12161F', borderColor: '#222938', borderRadius: 12, fontSize: 12, color: '#F1F5F9' }}
                  itemStyle={{ color: '#F1F5F9' }}
                  labelStyle={{ color: '#94A3B8', fontWeight: 600 }}
                />
                <Area type="monotone" dataKey="balance" name="Saldo acumulado" stroke="#10B981" strokeWidth={2} fill="url(#emeraldGrad)" />
              </AreaChart>
            </ResponsiveContainer>
          </div>
        </section>

        {/* Daily Cash Flow */}
        <section className="card lg:col-span-2">
          <h2 className="mb-3 text-sm font-semibold text-white">Fluxo de caixa diário (Receita vs. Despesa)</h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.daily_cash_flow}>
                <CartesianGrid strokeDasharray="3 3" stroke="#222938" />
                <XAxis dataKey="day" tick={{ fill: '#64748B', fontSize: 10 }} interval={2} />
                <YAxis tickFormatter={fmtTick} tick={{ fill: '#64748B', fontSize: 10 }} width={62} />
                <Tooltip
                  formatter={(v: number) => fmtTooltip(v)}
                  contentStyle={{ backgroundColor: '#12161F', borderColor: '#222938', borderRadius: 12, fontSize: 12, color: '#F1F5F9' }}
                  itemStyle={{ color: '#F1F5F9' }}
                  labelStyle={{ color: '#94A3B8', fontWeight: 600 }}
                />
                <Bar dataKey="income" name="Receitas" fill="#10B981" radius={[4, 4, 0, 0]} />
                <Bar dataKey="expense" name="Despesas" fill="#EF4444" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>

        {/* Category comparison vs previous month */}
        <section className="card lg:col-span-2">
          <h2 className="mb-3 text-sm font-semibold text-white">
            Comparativo por categoria ({month} vs. {data.previous_month})
          </h2>
          <div className="h-72">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.category_breakdown}>
                <CartesianGrid strokeDasharray="3 3" stroke="#222938" />
                <XAxis dataKey="name" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <YAxis tickFormatter={fmtTick} tick={{ fill: '#64748B', fontSize: 10 }} width={62} />
                <Tooltip
                  formatter={(v: number) => fmtTooltip(v)}
                  contentStyle={{ backgroundColor: '#12161F', borderColor: '#222938', borderRadius: 12, fontSize: 12, color: '#F1F5F9' }}
                  itemStyle={{ color: '#F1F5F9' }}
                  labelStyle={{ color: '#94A3B8', fontWeight: 600 }}
                />
                <Bar dataKey="previous_value" name="Mês anterior" fill="#475569" radius={[4, 4, 0, 0]} />
                <Bar dataKey="value" name="Mês atual" fill="#8B5CF6" radius={[4, 4, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>
    </div>
  );
}
