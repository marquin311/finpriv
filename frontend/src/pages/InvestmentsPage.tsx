import {
  ChevronDown,
  ChevronUp,
  Coins,
  Compass,
  Droplets,
  Layers,
  List,
  Pencil,
  Plus,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  TrendingUp,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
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
import { Modal } from '../components/common/Modal';
import { MoneyValue } from '../components/common/MoneyValue';
import { OpenFinanceConnect } from '../components/integrations/OpenFinanceConnect';
import { InvestorProfileModal } from '../components/investments/InvestorProfileModal';
import { usePrivacy } from '../contexts/PrivacyContext';
import type {
  InvestmentItem,
  InvestmentsResponse,
  InvestorProfileResponse,
  LiveMarketIdea,
  MarketSearchItem,
} from '../types/api';

interface InvestmentsPageProps {
  month: string;
  onAskAi?: (prompt: string) => void;
}

const CLASS_FILTERS = [
  { id: 'all', label: 'Todos' },
  { id: 'fixed_income', label: 'Renda Fixa' },
  { id: 'equity', label: 'Ações' },
  { id: 'real_estate', label: 'FIIs' },
  { id: 'etf', label: 'ETFs' },
  { id: 'mutual_fund', label: 'Fundos' },
  { id: 'pension', label: 'Previdência' },
  { id: 'crypto', label: 'Cripto' },
];

const YIELD_LABELS: Record<string, string> = {
  dividend: 'Dividendo',
  jcp: 'JCP',
  fii_rent: 'Aluguel FII',
  interest: 'Juros RF',
  redemption_profit: 'Lucro Resgate',
  other: 'Outro',
};

export function InvestmentsPage({ month, onAskAi }: InvestmentsPageProps) {
  const { blurValues } = usePrivacy();
  const [data, setData] = useState<InvestmentsResponse | null>(null);
  const [profileData, setProfileData] = useState<InvestorProfileResponse | null>(null);
  const [quizOpen, setQuizOpen] = useState(false);
  const [marketTab, setMarketTab] = useState<'all' | 'real_estate' | 'etf' | 'equity' | 'fixed_income'>('all');
  const [contribAmount, setContribAmount] = useState(1000);
  const [contribInput, setContribInput] = useState('1000');
  const [searchQuery, setSearchQuery] = useState('');
  const [searching, setSearching] = useState(false);
  const [searchResults, setSearchResults] = useState<MarketSearchItem[] | null>(null);
  const [classFilter, setClassFilter] = useState('all');
  const [viewMode, setViewMode] = useState<'grouped' | 'detailed'>('grouped');
  const [showRedeemed, setShowRedeemed] = useState(false);
  const [expandedGroups, setExpandedGroups] = useState<Record<string, boolean>>({});
  const [syncing, setSyncing] = useState(false);
  const [syncMsg, setSyncMsg] = useState<string | null>(null);

  const [newOpen, setNewOpen] = useState(false);
  const [editItem, setEditItem] = useState<InvestmentItem | null>(null);
  const [yieldItem, setYieldItem] = useState<InvestmentItem | null>(null);

  const [form, setForm] = useState({
    name: '',
    code: '',
    institution_raw: 'Corretora Principal',
    asset_class: 'fixed_income',
    subtype: 'CDB',
    amount_invested: '',
    current_balance: '',
    annual_rate: '',
    rate_type: 'CDI',
    due_date: '',
    is_liquid: true,
  });

  const [editBalance, setEditBalance] = useState('');
  const [editInvested, setEditInvested] = useState('');

  const [yieldForm, setYieldForm] = useState({
    date: new Date().toISOString().slice(0, 10),
    amount: '',
    yield_type: 'dividend',
    notes: '',
  });

  const loadProfile = useCallback(async (contrib: number) => {
    try {
      const resp = await api.get<InvestorProfileResponse>(`/investments/profile?contribution=${contrib}`);
      setProfileData(resp);
    } catch {
      /* ignore */
    }
  }, []);

  const load = useCallback(async () => {
    const resp = await api.get<InvestmentsResponse>(`/investments?month=${month}`);
    setData(resp);
    loadProfile(contribAmount);
  }, [month, contribAmount, loadProfile]);

  const handleMarketSearch = async (e: FormEvent) => {
    e.preventDefault();
    const q = searchQuery.trim();
    if (q.length < 2) return;
    setSearching(true);
    try {
      const res = await api.get<{ query: string; items: MarketSearchItem[] }>(
        `/investments/market/search?q=${encodeURIComponent(q)}`
      );
      setSearchResults(res.items);
    } finally {
      setSearching(false);
    }
  };

  const prefillAssetFromIdea = (idea: {
    ticker: string;
    name: string;
    asset_class: string;
    price: number | null;
  }) => {
    const priceVal = idea.price && idea.price > 0 ? String(idea.price) : '';
    const allowedClasses = ['fixed_income', 'equity', 'real_estate', 'etf', 'mutual_fund', 'pension', 'crypto', 'other'];
    const cls = allowedClasses.includes(idea.asset_class) ? idea.asset_class : 'other';
    setForm({
      name: idea.name,
      code: idea.ticker === 'SELIC' || idea.ticker === 'LCI/LCA' || idea.ticker === 'IPCA+' ? '' : idea.ticker,
      institution_raw: 'Corretora Principal',
      asset_class: cls,
      subtype: cls === 'real_estate' ? 'FII' : cls === 'etf' ? 'ETF' : cls === 'equity' ? 'AÇÃO' : 'CDB',
      amount_invested: priceVal,
      current_balance: priceVal,
      annual_rate: '',
      rate_type: cls === 'fixed_income' ? 'CDI' : 'ANNUAL',
      due_date: '',
      is_liquid: cls === 'fixed_income',
    });
    setNewOpen(true);
  };

  useEffect(() => {
    load();
  }, [load]);

  const handleSyncAll = async () => {
    setSyncing(true);
    setSyncMsg(null);
    try {
      const res = await api.post<{
        status: string;
        items_count?: number;
        imported?: number;
        investments_synced?: number;
        message?: string;
      }>('/sync/pluggy');
      if (res.status === 'skipped') {
        setSyncMsg(res.message || 'Pluggy não configurado.');
      } else {
        setSyncMsg(
          `Sincronizado (${res.items_count ?? 0} conexão(ões)): ${res.investments_synced ?? 0} investimento(s) e ${res.imported ?? 0} lançamento(s) novo(s).`
        );
      }
      load();
    } catch (err) {
      setSyncMsg(err instanceof Error ? err.message : 'Erro ao sincronizar.');
    } finally {
      setSyncing(false);
    }
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    await api.post('/investments', {
      ...form,
      code: form.code || null,
      subtype: form.subtype || null,
      amount_invested: Number(form.amount_invested),
      current_balance: Number(form.current_balance),
      annual_rate: form.annual_rate ? Number(form.annual_rate) : null,
      rate_type: form.rate_type || null,
      due_date: form.due_date || null,
    });
    setNewOpen(false);
    setForm({
      name: '',
      code: '',
      institution_raw: 'Corretora Principal',
      asset_class: 'fixed_income',
      subtype: 'CDB',
      amount_invested: '',
      current_balance: '',
      annual_rate: '',
      rate_type: 'CDI',
      due_date: '',
      is_liquid: true,
    });
    load();
  };

  const handleUpdate = async (e: FormEvent) => {
    e.preventDefault();
    if (!editItem) return;
    await api.patch(`/investments/${editItem.id}`, {
      amount_invested: Number(editInvested),
      current_balance: Number(editBalance),
    });
    setEditItem(null);
    load();
  };

  const handleAddYield = async (e: FormEvent) => {
    e.preventDefault();
    if (!yieldItem) return;
    await api.post(`/investments/${yieldItem.id}/yields`, {
      ...yieldForm,
      amount: Number(yieldForm.amount),
      notes: yieldForm.notes || null,
    });
    setYieldItem(null);
    setYieldForm({ date: new Date().toISOString().slice(0, 10), amount: '', yield_type: 'dividend', notes: '' });
    load();
  };

  const handleDeleteAsset = async (id: number) => {
    await api.del(`/investments/${id}`);
    load();
  };

  const handleDeleteYield = async (id: number) => {
    await api.del(`/investments/yields/${id}`);
    load();
  };

  const filteredItems = useMemo(() => {
    if (!data) return [];
    return data.items.filter((i) => {
      if (!showRedeemed && i.current_balance <= 0) return false;
      if (classFilter !== 'all' && i.asset_class !== classFilter) return false;
      return true;
    });
  }, [data, classFilter, showRedeemed]);

  const groupedPositions = useMemo(() => {
    const map = new Map<
      string,
      {
        key: string;
        name: string;
        institution_raw: string;
        clean_institution_alias: string;
        asset_class: string;
        asset_class_label: string;
        asset_class_color: string;
        subtype?: string | null;
        annual_rate?: number | null;
        rate_type?: string | null;
        is_liquid: boolean;
        total_invested: number;
        total_balance: number;
        total_profit: number;
        next_due_date: string | null;
        lots: InvestmentItem[];
        linked_goals: { goal_id: number; goal_name: string; amount: number }[];
      }
    >();
    for (const inv of filteredItems) {
      const rateKey = inv.annual_rate ? `${inv.annual_rate}-${inv.rate_type || ''}` : 'none';
      const key = `${inv.name}|${inv.institution_raw}|${inv.asset_class}|${rateKey}`;
      const existing = map.get(key);
      if (!existing) {
        const goalTotals = new Map<number, { goal_id: number; goal_name: string; amount: number }>();
        for (const lg of inv.linked_goals || []) {
          goalTotals.set(lg.goal_id, {
            goal_id: lg.goal_id,
            goal_name: lg.goal_name,
            amount: lg.effective_amount,
          });
        }
        map.set(key, {
          key,
          name: inv.name,
          institution_raw: inv.institution_raw,
          clean_institution_alias: inv.clean_institution_alias,
          asset_class: inv.asset_class,
          asset_class_label: inv.asset_class_label,
          asset_class_color: inv.asset_class_color,
          subtype: inv.subtype,
          annual_rate: inv.annual_rate,
          rate_type: inv.rate_type,
          is_liquid: inv.is_liquid,
          total_invested: inv.amount_invested,
          total_balance: inv.current_balance,
          total_profit: inv.profit_amount,
          next_due_date: inv.due_date || null,
          lots: [inv],
          linked_goals: Array.from(goalTotals.values()),
        });
      } else {
        existing.total_invested += inv.amount_invested;
        existing.total_balance += inv.current_balance;
        existing.total_profit += inv.profit_amount;
        if (inv.due_date && (!existing.next_due_date || inv.due_date < existing.next_due_date)) {
          existing.next_due_date = inv.due_date;
        }
        existing.lots.push(inv);
        for (const lg of inv.linked_goals || []) {
          const found = existing.linked_goals.find((g) => g.goal_id === lg.goal_id);
          if (found) found.amount += lg.effective_amount;
          else existing.linked_goals.push({ goal_id: lg.goal_id, goal_name: lg.goal_name, amount: lg.effective_amount });
        }
      }
    }
    return Array.from(map.values()).sort((a, b) => b.total_balance - a.total_balance);
  }, [filteredItems]);

  if (!data) {
    return <div className="h-72 animate-pulse rounded-2xl bg-surface" />;
  }

  const fmtTick = (v: number) => (blurValues ? '•••' : `R$${Math.round(v)}`);
  const fmtTooltip = (v: number) => (blurValues ? 'R$ •••••' : formatBRL(v));
  const yt = data.yield_tracking;
  const earmark = data.allocation_earmarked;
  const zeroCount = data.summary.zero_balance_count ?? 0;
  const activeCount = data.summary.active_count ?? data.summary.count;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">Carteira e Rendimentos</h1>
          <p className="text-xs text-slate-400">
            {activeCount} ativo(s) com saldo{zeroCount > 0 ? ` · ${zeroCount} resgatado(s) oculto(s)` : ''} · Corretoras anonimizadas para a IA
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <button
            type="button"
            onClick={handleSyncAll}
            disabled={syncing}
            className="btn-ghost text-xs py-1.5 px-2.5"
          >
            <RefreshCw className={`h-3.5 w-3.5 text-emerald-400 ${syncing ? 'animate-spin' : ''}`} />
            {syncing ? 'Sincronizando...' : 'Sincronizar'}
          </button>
          <OpenFinanceConnect onConnected={load} />
          <button type="button" onClick={() => setNewOpen(true)} className="btn-primary text-xs py-1.5 px-3">
            <Plus className="h-3.5 w-3.5" />
            Novo ativo
          </button>
        </div>
      </div>

      {syncMsg && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          {syncMsg}
        </div>
      )}

      {/* KPI Cards */}
      <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Patrimônio investido</p>
          <p className="mt-1 text-base font-semibold text-emerald-400 sm:text-lg">
            <MoneyValue value={data.summary.total_balance} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Total aplicado</p>
          <p className="mt-1 text-base font-semibold text-slate-100 sm:text-lg">
            <MoneyValue value={data.summary.total_invested} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Rendimento acumulado</p>
          <p
            className={`mt-1 text-base font-semibold sm:text-lg ${
              data.summary.total_profit >= 0 ? 'text-emerald-300' : 'text-red-400'
            }`}
          >
            <MoneyValue value={data.summary.total_profit} showSign />
            <span className="ml-1.5 text-[11px] font-medium">
              ({data.summary.profit_percent >= 0 ? '+' : ''}
              {data.summary.profit_percent.toFixed(1)}%)
            </span>
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Proventos no mês</p>
          <p className="mt-1 text-base font-semibold text-violet-300 sm:text-lg">
            <MoneyValue value={data.summary.monthly_yields} />
          </p>
        </div>
      </div>

      {/* Yield Tracking Strip (Daily / Weekly / Monthly / 12m + BCB Rates + Earmarked) */}
      {yt && yt.active_balance > 0 && (
        <section className="card space-y-4 border-emerald-500/25 bg-gradient-to-br from-emerald-500/5 via-surface to-surface">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="flex items-center gap-2 text-sm font-semibold text-white">
                <TrendingUp className="h-4 w-4 text-emerald-400" />
                Quanto sua carteira está rendendo
              </h2>
              <p className="text-[11px] text-slate-400">
                Estimativa baseada na taxa média ponderada ({yt.weighted_annual_rate_pct.toFixed(2)}% a.a.)
              </p>
            </div>
            <div className="flex flex-wrap gap-1.5 text-[10px]">
              <span className="rounded-full border border-emerald-500/30 bg-emerald-500/10 px-2.5 py-0.5 text-emerald-300">
                Selic {yt.rates.selic_annual.toFixed(2)}%
              </span>
              <span className="rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-cyan-300">
                CDI {yt.rates.cdi_annual.toFixed(2)}%
              </span>
              <span className="rounded-full border border-amber-500/30 bg-amber-500/10 px-2.5 py-0.5 text-amber-300">
                IPCA 12m {yt.rates.ipca_12m.toFixed(2)}%
              </span>
              <span className="rounded-full border border-border bg-canvas px-2 py-0.5 text-slate-400">
                {yt.rates.source === 'bcb' ? 'BCB ao vivo' : 'Ref.'}
              </span>
            </div>
          </div>

          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4">
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Por dia útil (1 d.u.)</p>
              <p className="mt-1 text-base font-semibold text-emerald-400">
                +<MoneyValue value={yt.daily_gross} />
              </p>
            </div>
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Por semana (5 d.u.)</p>
              <p className="mt-1 text-base font-semibold text-emerald-300">
                +<MoneyValue value={yt.weekly_gross} />
              </p>
            </div>
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Por mês (21 d.u.)</p>
              <p className="mt-1 text-base font-semibold text-emerald-300">
                +<MoneyValue value={yt.monthly_gross} />
              </p>
              <p className="mt-0.5 text-[10px] text-slate-500">
                ~<MoneyValue value={yt.monthly_net_est} /> líq. IR
              </p>
            </div>
            <div className="rounded-xl border border-border bg-canvas/60 p-3">
              <p className="text-[10px] text-slate-400">Projeção 12 meses</p>
              <p className="mt-1 text-base font-semibold text-cyan-300">
                +<MoneyValue value={yt.annual_gross} />
              </p>
            </div>
          </div>

          {/* Earmarked vs Free Portfolio Bar */}
          {earmark && (
            <div className="rounded-xl border border-border bg-canvas/50 p-3 space-y-2">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <span className="flex items-center gap-1.5 text-slate-300">
                  <Target className="h-3.5 w-3.5 text-violet-300" />
                  Alocado em Metas:{' '}
                  <MoneyValue value={earmark.earmarked_total} className="font-semibold text-violet-300" />
                </span>
                <span className="text-slate-400">
                  Livre para novos objetivos:{' '}
                  <MoneyValue value={earmark.free_total} className="font-semibold text-emerald-300" />
                </span>
              </div>
              <div className="h-2 overflow-hidden rounded-full bg-elevated">
                <div
                  className="h-full rounded-full bg-gradient-to-r from-violet-500 to-cyan-400 transition-all"
                  style={{
                    width: `${Math.min(
                      100,
                      yt.active_balance > 0 ? (earmark.earmarked_total / yt.active_balance) * 100 : 0
                    )}%`,
                  }}
                />
              </div>
            </div>
          )}

          {/* Historical Snapshot Chart (when >= 2 days recorded) */}
          {yt.snapshots_history.length >= 2 && (
            <div className="space-y-1.5">
              <div className="flex items-center justify-between text-[11px] text-slate-400">
                <span>Evolução real registrada (snapshots diários)</span>
                <div className="flex gap-3">
                  {yt.snapshot_delta_7d !== null && (
                    <span className={yt.snapshot_delta_7d >= 0 ? 'text-emerald-400' : 'text-red-400'}>
                      7d: <MoneyValue value={yt.snapshot_delta_7d} showSign />
                    </span>
                  )}
                  {yt.snapshot_delta_30d !== null && (
                    <span className={yt.snapshot_delta_30d >= 0 ? 'text-emerald-400' : 'text-red-400'}>
                      30d: <MoneyValue value={yt.snapshot_delta_30d} showSign />
                    </span>
                  )}
                </div>
              </div>
              <div className="h-36">
                <ResponsiveContainer width="100%" height="100%">
                  <AreaChart data={yt.snapshots_history}>
                    <CartesianGrid strokeDasharray="3 3" stroke="#222938" />
                    <XAxis dataKey="date" tick={{ fill: '#64748B', fontSize: 10 }} />
                    <YAxis tickFormatter={fmtTick} tick={{ fill: '#64748B', fontSize: 10 }} width={62} />
                    <Tooltip
                      formatter={(v: number) => fmtTooltip(v)}
                      contentStyle={{ backgroundColor: '#12161F', borderColor: '#222938', borderRadius: 12, fontSize: 12, color: '#F1F5F9' }}
                      itemStyle={{ color: '#F1F5F9' }}
                      labelStyle={{ color: '#94A3B8', fontWeight: 600 }}
                    />
                    <Area type="monotone" dataKey="total_balance" name="Saldo" stroke="#10B981" fill="#10B98128" strokeWidth={2} />
                  </AreaChart>
                </ResponsiveContainer>
              </div>
            </div>
          )}
        </section>
      )}

      {/* Charts */}
      <div className="grid gap-5 lg:grid-cols-2">
        <section className="card">
          <h2 className="mb-3 text-sm font-semibold text-white">Alocação por classe</h2>
          {data.by_class.length > 0 ? (
            <>
              <div className="h-56">
                <ResponsiveContainer width="100%" height="100%">
                  <PieChart>
                    <Pie
                      data={data.by_class}
                      dataKey="value"
                      nameKey="name"
                      cx="50%"
                      cy="50%"
                      innerRadius={52}
                      outerRadius={82}
                      paddingAngle={2}
                    >
                      {data.by_class.map((entry) => (
                        <Cell key={entry.asset_class} fill={entry.color} stroke="transparent" />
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
                {data.by_class.map((c) => (
                  <div key={c.asset_class} className="flex items-center justify-between text-xs">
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
            </>
          ) : (
            <p className="py-16 text-center text-xs text-slate-500">
              Conecte sua corretora ou adicione seu primeiro ativo para ver a alocação.
            </p>
          )}
        </section>

        <section className="card">
          <h2 className="mb-3 text-sm font-semibold text-white">Rendimentos / Proventos (6 meses)</h2>
          <div className="h-64">
            <ResponsiveContainer width="100%" height="100%">
              <BarChart data={data.monthly_yield_history}>
                <CartesianGrid strokeDasharray="3 3" stroke="#222938" />
                <XAxis dataKey="month" tick={{ fill: '#94A3B8', fontSize: 11 }} />
                <YAxis tickFormatter={fmtTick} tick={{ fill: '#64748B', fontSize: 10 }} width={62} />
                <Tooltip
                  formatter={(v: number) => fmtTooltip(v)}
                  contentStyle={{ backgroundColor: '#12161F', borderColor: '#222938', borderRadius: 12, fontSize: 12, color: '#F1F5F9' }}
                  itemStyle={{ color: '#F1F5F9' }}
                  labelStyle={{ color: '#94A3B8', fontWeight: 600 }}
                />
                <Bar dataKey="total" name="Proventos" fill="#10B981" radius={[6, 6, 0, 0]} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </section>
      </div>

      {/* Investor Profile & Opportunities */}
      {profileData && (
        <section className="card space-y-4 border-violet-500/30 bg-gradient-to-br from-violet-500/5 via-surface to-surface">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-violet-500/15 ring-1 ring-violet-500/35">
                <Compass className="h-5 w-5 text-violet-300" />
              </div>
              <div>
                <h2 className="text-sm font-semibold text-white">Perfil de Investidor e Oportunidades</h2>
                {profileData.has_profile && profileData.profile ? (
                  <p className="text-xs text-slate-400">
                    Perfil atual:{' '}
                    <span
                      className="font-semibold"
                      style={{ color: profileData.profile.color }}
                    >
                      {profileData.profile.label}
                    </span>{' '}
                    · score {profileData.profile.score}/15 · {profileData.profile.summary}
                  </p>
                ) : (
                  <p className="text-xs text-slate-400">
                    Faça o teste rápido (5 perguntas) para comparar sua carteira e ver oportunidades.
                  </p>
                )}
              </div>
            </div>
            <button type="button" onClick={() => setQuizOpen(true)} className="btn-ai text-xs py-1.5 px-3">
              <ShieldCheck className="h-3.5 w-3.5" />
              {profileData.has_profile ? 'Refazer teste' : 'Fazer teste de perfil'}
            </button>
          </div>

          {profileData.has_profile && (
            <>
              {/* Current vs Target Allocation Bars */}
              <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                {profileData.allocation_comparison.map((a) => (
                  <div key={a.asset_class} className="rounded-xl border border-border bg-canvas/60 p-3 space-y-1.5">
                    <div className="flex items-center justify-between text-xs">
                      <span className="font-medium text-slate-200">{a.label}</span>
                      <span
                        className={`rounded px-1.5 py-0.5 text-[10px] font-medium ${
                          a.status === 'under'
                            ? 'bg-amber-500/15 text-amber-300'
                            : a.status === 'over'
                            ? 'bg-cyan-500/15 text-cyan-300'
                            : 'bg-emerald-500/15 text-emerald-300'
                        }`}
                      >
                        {a.actual_percent}% / alvo {a.target_percent}%
                      </span>
                    </div>
                    <div className="h-1.5 overflow-hidden rounded-full bg-elevated">
                      <div
                        className="h-full rounded-full"
                        style={{ width: `${Math.min(100, a.actual_percent)}%`, backgroundColor: a.color }}
                      />
                    </div>
                  </div>
                ))}
              </div>

              {/* Opportunities */}
              <div className="grid gap-3 md:grid-cols-3">
                {profileData.opportunities.map((opp) => (
                  <div
                    key={opp.id}
                    className={`flex flex-col justify-between rounded-xl border p-3.5 space-y-2.5 ${
                      opp.priority
                        ? 'border-emerald-500/35 bg-emerald-500/5'
                        : 'border-border bg-canvas/60'
                    }`}
                  >
                    <div className="space-y-1.5">
                      <div className="flex items-center justify-between gap-2">
                        <span className="rounded bg-elevated px-2 py-0.5 text-[10px] font-medium text-slate-300">
                          {opp.asset_class_label}
                        </span>
                        {opp.priority && (
                          <span className="rounded bg-emerald-500/20 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                            Prioritário
                          </span>
                        )}
                      </div>
                      <h3 className="text-xs font-semibold text-white">{opp.title}</h3>
                      <p className="text-[11px] leading-relaxed text-slate-400">{opp.why_it_fits}</p>
                      <p className="text-[10px] text-slate-500">
                        Risco: {opp.risk_level} · Liquidez: {opp.liquidity} · {opp.tax_info}
                      </p>
                    </div>
                    {onAskAi && (
                      <button
                        type="button"
                        onClick={() => onAskAi(opp.ai_prompt)}
                        className="inline-flex items-center justify-center gap-1.5 rounded-lg border border-violet-500/35 bg-violet-500/10 px-2.5 py-1.5 text-[11px] font-medium text-violet-200 transition hover:bg-violet-500/20"
                      >
                        <Sparkles className="h-3 w-3" />
                        Analisar com a IA
                      </button>
                    )}
                  </div>
                ))}
              </div>

              {/* Live Market Ideas (BCB + brapi.dev) — Basket Simulator, Tabs & B3 Search */}
              {profileData.live_market_ideas && profileData.live_market_ideas.length > 0 && (() => {
                const plan = profileData.diversification_plan;
                const filteredIdeas: LiveMarketIdea[] =
                  marketTab === 'all'
                    ? profileData.live_market_ideas
                    : profileData.live_market_ideas.filter((i) => i.asset_class === marketTab);

                return (
                  <div className="space-y-4 pt-3 border-t border-border/60">
                    {/* A. Diversification Basket Simulator */}
                    {plan && plan.suggested_items.length > 0 && (
                      <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/5 p-3.5 space-y-3">
                        <div className="flex flex-wrap items-center justify-between gap-2">
                          <div>
                            <h3 className="text-xs font-semibold text-white">
                              Simulador de Cesta (ETFs & FIIs)
                            </h3>
                            <p className="text-[10px] text-slate-400">
                              Sugestão de cotas inteiras para diversificar seu perfil{' '}
                              <span className="text-emerald-300 font-medium">{profileData.profile?.label}</span>
                            </p>
                          </div>
                          <div className="flex flex-wrap items-center gap-1.5">
                            {[500, 1000, 2000, 5000].map((val) => (
                              <button
                                key={val}
                                type="button"
                                onClick={() => {
                                  setContribAmount(val);
                                  setContribInput(String(val));
                                  loadProfile(val);
                                }}
                                className={`rounded-lg border px-2 py-1 text-[10px] font-medium transition ${
                                  contribAmount === val
                                    ? 'border-emerald-500/50 bg-emerald-500/20 text-emerald-200'
                                    : 'border-border bg-canvas/70 text-slate-400 hover:text-white'
                                }`}
                              >
                                R$ {val.toLocaleString('pt-BR')}
                              </button>
                            ))}
                            <form
                              onSubmit={(e) => {
                                e.preventDefault();
                                const parsed = Math.max(50, Number(contribInput) || 1000);
                                setContribAmount(parsed);
                                loadProfile(parsed);
                              }}
                              className="flex items-center gap-1"
                            >
                              <input
                                type="number"
                                min={50}
                                step={50}
                                value={contribInput}
                                onChange={(e) => setContribInput(e.target.value)}
                                className="w-20 rounded-lg border border-border bg-canvas px-2 py-1 text-[10px] text-white"
                                aria-label="Valor do aporte"
                              />
                              <button type="submit" className="rounded-lg bg-emerald-600 px-2 py-1 text-[10px] font-medium text-white hover:bg-emerald-500">
                                OK
                              </button>
                            </form>
                          </div>
                        </div>

                        <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
                          {plan.suggested_items.map((it) => (
                            <div
                              key={it.ticker}
                              className="flex items-center justify-between gap-2 rounded-lg border border-border/70 bg-canvas/70 px-3 py-2 text-[11px]"
                            >
                              <div className="min-w-0">
                                <div className="flex items-center gap-1.5">
                                  <span className="font-mono font-bold text-white">{it.ticker}</span>
                                  <span className="rounded bg-elevated px-1.5 py-0.5 text-[9px] text-slate-300">
                                    {it.asset_class_label}
                                  </span>
                                </div>
                                <p className="truncate text-[10px] text-slate-400">{it.segment}</p>
                                {it.estimated_monthly_dividend > 0 && (
                                  <p className="text-[9px] text-emerald-400">
                                    ~<MoneyValue value={it.estimated_monthly_dividend} />/mês est.
                                  </p>
                                )}
                              </div>
                              <div className="text-right shrink-0">
                                <p className="font-semibold text-emerald-300">
                                  {it.shares}x <MoneyValue value={it.price} />
                                </p>
                                <p className="text-[10px] text-slate-400">
                                  <MoneyValue value={it.estimated_cost} />
                                </p>
                              </div>
                            </div>
                          ))}
                        </div>

                        <div className="flex flex-wrap items-center justify-between gap-2 text-[11px] pt-1">
                          <div className="flex flex-wrap gap-3 text-slate-300">
                            <span>
                              Alocado: <MoneyValue value={plan.total_allocated} className="font-semibold text-white" />
                            </span>
                            <span>
                              Caixa restante: <MoneyValue value={plan.remaining_cash} className="font-medium text-slate-200" />
                            </span>
                            {plan.estimated_monthly_dividends > 0 && (
                              <span className="text-emerald-300">
                                Proventos FIIs est.: +<MoneyValue value={plan.estimated_monthly_dividends} />/mês
                              </span>
                            )}
                          </div>
                          {onAskAi && (
                            <button
                              type="button"
                              onClick={() => onAskAi(plan.ai_prompt)}
                              className="inline-flex items-center gap-1 rounded-lg border border-violet-500/40 bg-violet-500/15 px-2.5 py-1 text-[10px] font-medium text-violet-200 hover:bg-violet-500/25"
                            >
                              <Sparkles className="h-3 w-3" />
                              Pedir à IA para montar o plano desta cesta
                            </button>
                          )}
                        </div>
                      </div>
                    )}

                    {/* B. Header + Filter Tabs + Live B3 Search */}
                    <div className="flex flex-wrap items-center justify-between gap-2">
                      <h3 className="text-xs font-semibold text-white">
                        Oportunidades Reais de Mercado (BCB + B3)
                      </h3>
                      {!profileData.brapi_token_configured && (
                        <span className="text-[10px] text-slate-500">
                          Dica: adicione <code className="text-slate-400">BRAPI_TOKEN</code> no <code>.env</code> p/ cotações completas de FIIs/ETFs.
                        </span>
                      )}
                    </div>

                    <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
                      <div className="flex flex-wrap gap-1.5">
                        {[
                          { id: 'all', label: 'Recomendados' },
                          { id: 'real_estate', label: 'FIIs' },
                          { id: 'etf', label: 'ETFs' },
                          { id: 'equity', label: 'Ações' },
                          { id: 'fixed_income', label: 'Renda Fixa' },
                        ].map((tab) => (
                          <button
                            key={tab.id}
                            type="button"
                            onClick={() => setMarketTab(tab.id as typeof marketTab)}
                            className={`rounded-lg border px-2.5 py-1 text-[10px] font-medium transition ${
                              marketTab === tab.id
                                ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-200'
                                : 'border-border bg-canvas/60 text-slate-400 hover:text-white'
                            }`}
                          >
                            {tab.label}
                          </button>
                        ))}
                      </div>

                      <form onSubmit={handleMarketSearch} className="flex items-center gap-1.5">
                        <div className="relative">
                          <Search className="absolute left-2.5 top-1/2 h-3 w-3 -translate-y-1/2 text-slate-500" />
                          <input
                            value={searchQuery}
                            onChange={(e) => setSearchQuery(e.target.value)}
                            placeholder="Buscar FII/ETF (ex: KNRI11)"
                            className="w-48 rounded-lg border border-border bg-canvas pl-7 pr-2 py-1 text-[11px] text-white placeholder:text-slate-500"
                          />
                        </div>
                        <button
                          type="submit"
                          disabled={searching || searchQuery.trim().length < 2}
                          className="rounded-lg border border-border bg-elevated px-2.5 py-1 text-[10px] font-medium text-slate-200 hover:bg-slate-700 disabled:opacity-50"
                        >
                          {searching ? '...' : 'Buscar'}
                        </button>
                        {searchResults !== null && (
                          <button
                            type="button"
                            onClick={() => {
                              setSearchResults(null);
                              setSearchQuery('');
                            }}
                            className="rounded p-1 text-slate-400 hover:text-white"
                            title="Limpar busca"
                          >
                            <X className="h-3.5 w-3.5" />
                          </button>
                        )}
                      </form>
                    </div>

                    {/* Live Search Results */}
                    {searchResults !== null && (
                      <div className="rounded-xl border border-cyan-500/30 bg-cyan-500/5 p-3 space-y-2">
                        <p className="text-[10px] font-semibold text-cyan-200">
                          Resultados da busca na B3 ({searchResults.length})
                        </p>
                        {searchResults.length === 0 ? (
                          <p className="text-[11px] text-slate-400">Nenhum ticker encontrado para "{searchQuery}".</p>
                        ) : (
                          <div className="grid gap-2 sm:grid-cols-2 lg:grid-cols-4">
                            {searchResults.map((res) => (
                              <div
                                key={res.ticker}
                                className="flex flex-col justify-between rounded-lg border border-border bg-canvas/80 p-2.5 space-y-1.5"
                              >
                                <div>
                                  <div className="flex items-center justify-between gap-1">
                                    <span className="font-mono text-xs font-bold text-white">{res.ticker}</span>
                                    <span className="rounded bg-elevated px-1.5 py-0.5 text-[9px] text-slate-300">
                                      {res.asset_class_label}
                                    </span>
                                  </div>
                                  <p className="truncate text-[10px] text-slate-300">{res.name}</p>
                                  {res.price !== null && (
                                    <p className="text-[11px] font-semibold text-emerald-300">
                                      <MoneyValue value={res.price} />
                                      {res.change_percent !== null && (
                                        <span className={`ml-1 text-[9px] ${res.change_percent >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                                          ({res.change_percent >= 0 ? '+' : ''}{res.change_percent.toFixed(2)}%)
                                        </span>
                                      )}
                                    </p>
                                  )}
                                  {res.dividend_yield_12m !== null && (
                                    <p className="text-[9px] text-cyan-300">
                                      DY 12m: {res.dividend_yield_12m.toFixed(2)}%
                                      {res.last_dividend ? ` · Últ.: R$ ${res.last_dividend.toFixed(2)}` : ''}
                                    </p>
                                  )}
                                </div>
                                <div className="flex gap-1">
                                  {onAskAi && (
                                    <button
                                      type="button"
                                      onClick={() => onAskAi(res.ai_prompt)}
                                      className="flex-1 rounded border border-violet-500/35 bg-violet-500/10 py-1 text-[9px] font-medium text-violet-200 hover:bg-violet-500/20"
                                    >
                                      IA
                                    </button>
                                  )}
                                  <button
                                    type="button"
                                    onClick={() => prefillAssetFromIdea(res)}
                                    className="flex-1 rounded border border-emerald-500/35 bg-emerald-500/10 py-1 text-[9px] font-medium text-emerald-200 hover:bg-emerald-500/20"
                                  >
                                    + Carteira
                                  </button>
                                </div>
                              </div>
                            ))}
                          </div>
                        )}
                      </div>
                    )}

                    {/* C. Enriched Cards Grid */}
                    <div className="grid gap-2.5 sm:grid-cols-2 lg:grid-cols-3">
                      {filteredIdeas.map((idea) => (
                        <div
                          key={idea.ticker}
                          className={`flex flex-col justify-between rounded-xl border p-3 space-y-2 ${
                            idea.helps_diversify
                              ? 'border-cyan-500/35 bg-cyan-500/5'
                              : 'border-border bg-canvas/60'
                          }`}
                        >
                          <div className="space-y-1">
                            <div className="flex items-center justify-between gap-2">
                              <span className="font-mono text-xs font-bold text-white">{idea.ticker}</span>
                              <div className="flex flex-wrap items-center gap-1">
                                {idea.segment && (
                                  <span className="rounded bg-elevated px-1.5 py-0.5 text-[9px] text-slate-300">
                                    {idea.segment}
                                  </span>
                                )}
                                {idea.helps_diversify && (
                                  <span className="rounded bg-cyan-500/20 px-1.5 py-0.5 text-[9px] font-medium text-cyan-300">
                                    Diversificação
                                  </span>
                                )}
                                <span className="rounded bg-canvas px-1.5 py-0.5 text-[9px] text-slate-500">
                                  {idea.source}
                                </span>
                              </div>
                            </div>
                            <p className="text-[11px] font-medium text-slate-200">{idea.name}</p>
                            {idea.price !== null ? (
                              <p className="text-xs font-semibold text-emerald-300">
                                <MoneyValue value={idea.price} />
                                {idea.change_percent !== null && (
                                  <span
                                    className={`ml-1.5 text-[10px] ${
                                      idea.change_percent >= 0 ? 'text-emerald-400' : 'text-red-400'
                                    }`}
                                  >
                                    ({idea.change_percent >= 0 ? '+' : ''}
                                    {idea.change_percent.toFixed(2)}%)
                                  </span>
                                )}
                              </p>
                            ) : (
                              <p className="text-[11px] font-semibold text-emerald-300">{idea.yield_label}</p>
                            )}
                            {idea.dividend_yield_12m !== null && idea.dividend_yield_12m !== undefined && (
                              <p className="text-[10px] font-medium text-emerald-400">
                                DY 12m: {idea.dividend_yield_12m.toFixed(2)}%
                                {idea.last_dividend ? ` · Últ.: R$ ${idea.last_dividend.toFixed(2)}/cota` : ''}
                              </p>
                            )}
                            {idea.week_52_low !== null && idea.week_52_low !== undefined && idea.week_52_high !== null && idea.week_52_high !== undefined && idea.asset_class !== 'real_estate' && (
                              <p className="text-[9px] text-slate-500">
                                52 sem: <MoneyValue value={idea.week_52_low} /> – <MoneyValue value={idea.week_52_high} />
                              </p>
                            )}
                            <p className="text-[10px] leading-relaxed text-slate-400">{idea.rationale}</p>
                          </div>
                          <div className="flex gap-1.5">
                            {onAskAi && (
                              <button
                                type="button"
                                onClick={() => onAskAi(idea.ai_prompt)}
                                className="flex-1 inline-flex items-center justify-center gap-1 rounded-lg border border-violet-500/35 bg-violet-500/10 px-2 py-1 text-[10px] font-medium text-violet-200 transition hover:bg-violet-500/20"
                              >
                                <Sparkles className="h-2.5 w-2.5" />
                                Analisar com a IA
                              </button>
                            )}
                            <button
                              type="button"
                              onClick={() => prefillAssetFromIdea(idea)}
                              className="inline-flex items-center justify-center gap-1 rounded-lg border border-emerald-500/35 bg-emerald-500/10 px-2 py-1 text-[10px] font-medium text-emerald-200 transition hover:bg-emerald-500/20"
                              title="Adicionar na sua Carteira"
                            >
                              <Plus className="h-2.5 w-2.5" />
                              Carteira
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                );
              })()}

              <p className="text-[10px] text-slate-500">{profileData.disclaimer}</p>
            </>
          )}
        </section>
      )}

      {/* Filter Pills + View Mode */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex flex-wrap gap-2">
          {CLASS_FILTERS.map((f) => (
            <button
              key={f.id}
              type="button"
              onClick={() => setClassFilter(f.id)}
              className={`rounded-xl border px-3 py-1.5 text-xs font-medium transition ${
                classFilter === f.id
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  : 'border-border bg-surface text-slate-400 hover:text-slate-100'
              }`}
            >
              {f.label}
            </button>
          ))}
        </div>

        <div className="flex flex-wrap items-center gap-2">
          {zeroCount > 0 && (
            <button
              type="button"
              onClick={() => setShowRedeemed((v) => !v)}
              className={`rounded-xl border px-2.5 py-1.5 text-[11px] font-medium transition ${
                showRedeemed
                  ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300'
                  : 'border-border bg-surface text-slate-400 hover:text-slate-200'
              }`}
            >
              {showRedeemed ? 'Ocultar' : 'Mostrar'} resgatados ({zeroCount})
            </button>
          )}
          <div className="inline-flex rounded-xl border border-border bg-surface p-0.5 text-[11px]">
            <button
              type="button"
              onClick={() => setViewMode('grouped')}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 transition ${
                viewMode === 'grouped' ? 'bg-elevated text-white' : 'text-slate-400'
              }`}
            >
              <Layers className="h-3 w-3" /> Agrupado
            </button>
            <button
              type="button"
              onClick={() => setViewMode('detailed')}
              className={`inline-flex items-center gap-1 rounded-lg px-2.5 py-1 transition ${
                viewMode === 'detailed' ? 'bg-elevated text-white' : 'text-slate-400'
              }`}
            >
              <List className="h-3 w-3" /> Por lote
            </button>
          </div>
        </div>
      </div>

      {/* Assets List */}
      <div className="space-y-2.5">
        {viewMode === 'grouped'
          ? groupedPositions.map((grp) => {
              const pct = grp.total_invested > 0 ? (grp.total_profit / grp.total_invested) * 100 : 0;
              const isExpanded = Boolean(expandedGroups[grp.key]);
              const isMulti = grp.lots.length > 1;

              return (
                <div key={grp.key} className="card space-y-3 p-4">
                  <div className="flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
                    <div className="min-w-0 space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: grp.asset_class_color }} />
                        <p className="text-sm font-semibold text-white">{grp.name}</p>
                        <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                          {grp.subtype || grp.asset_class_label}
                        </span>
                        {isMulti && (
                          <span className="rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] font-medium text-emerald-300">
                            {grp.lots.length} lotes
                          </span>
                        )}
                        {grp.is_liquid && (
                          <span className="inline-flex items-center gap-1 rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-medium text-cyan-300">
                            <Droplets className="h-2.5 w-2.5" /> Liquidez / Reserva
                          </span>
                        )}
                        {grp.linked_goals.map((lg) => (
                          <span
                            key={lg.goal_id}
                            className="inline-flex items-center gap-1 rounded bg-violet-500/15 px-1.5 py-0.5 text-[10px] text-violet-300"
                          >
                            <Target className="h-2.5 w-2.5" /> {lg.goal_name}: <MoneyValue value={lg.amount} />
                          </span>
                        ))}
                      </div>
                      <p className="text-[11px] text-slate-500">
                        {grp.institution_raw} · alias IA:{' '}
                        <span className="text-emerald-400/80">{grp.clean_institution_alias}</span>
                        {grp.annual_rate ? ` · ${grp.annual_rate}% ${grp.rate_type || 'a.a.'}` : ''}
                        {grp.next_due_date
                          ? ` · Próx. venc. ${new Date(grp.next_due_date + 'T12:00:00').toLocaleDateString('pt-BR')}`
                          : ''}
                      </p>
                    </div>

                    <div className="flex flex-wrap items-center gap-3 sm:justify-end">
                      <div className="text-right">
                        <p className="text-sm font-semibold text-white">
                          <MoneyValue value={grp.total_balance} />
                        </p>
                        <p className={`text-[11px] ${grp.total_profit >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                          <MoneyValue value={grp.total_profit} showSign /> ({pct.toFixed(1)}%)
                        </p>
                      </div>
                      {isMulti ? (
                        <button
                          type="button"
                          onClick={() => setExpandedGroups((prev) => ({ ...prev, [grp.key]: !prev[grp.key] }))}
                          className="btn-ghost py-1 px-2.5 text-xs"
                        >
                          {isExpanded ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />}
                          {isExpanded ? 'Ocultar lotes' : 'Ver lotes'}
                        </button>
                      ) : (
                        <div className="flex items-center gap-1.5">
                          <button
                            type="button"
                            onClick={() => setYieldItem(grp.lots[0])}
                            className="rounded-lg border border-border bg-elevated/60 px-2 py-1 text-[11px] text-emerald-300 transition hover:bg-emerald-500/15"
                          >
                            <Coins className="inline h-3 w-3 mr-1" /> Provento
                          </button>
                          <button
                            type="button"
                            onClick={() => {
                              setEditItem(grp.lots[0]);
                              setEditBalance(String(grp.lots[0].current_balance));
                              setEditInvested(String(grp.lots[0].amount_invested));
                            }}
                            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-elevated hover:text-white"
                          >
                            <Pencil className="h-3.5 w-3.5" />
                          </button>
                          <button
                            type="button"
                            onClick={() => handleDeleteAsset(grp.lots[0].id)}
                            className="rounded-lg p-1.5 text-slate-500 transition hover:bg-elevated hover:text-red-400"
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                          </button>
                        </div>
                      )}
                    </div>
                  </div>

                  {isMulti && isExpanded && (
                    <div className="space-y-1.5 border-t border-border/60 pt-3">
                      {grp.lots.map((lot) => (
                        <div
                          key={lot.id}
                          className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-border/60 bg-canvas/50 px-3 py-2 text-xs"
                        >
                          <div className="text-slate-300">
                            Lote #{lot.id}
                            {lot.due_date
                              ? ` · Venc. ${new Date(lot.due_date + 'T12:00:00').toLocaleDateString('pt-BR')}`
                              : ''}
                            {lot.linked_goals && lot.linked_goals.length > 0 && (
                              <span className="ml-2 text-[10px] text-violet-300">
                                ({lot.linked_goals.map((g) => g.goal_name).join(', ')})
                              </span>
                            )}
                          </div>
                          <div className="flex items-center gap-3">
                            <div className="text-right">
                              <MoneyValue value={lot.current_balance} className="font-medium text-white" />
                              <span className={`ml-2 text-[10px] ${lot.profit_amount >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                                <MoneyValue value={lot.profit_amount} showSign />
                              </span>
                            </div>
                            <button
                              type="button"
                              onClick={() => setYieldItem(lot)}
                              className="rounded p-1 text-emerald-300 hover:bg-emerald-500/15"
                              title="Provento"
                            >
                              <Coins className="h-3 w-3" />
                            </button>
                            <button
                              type="button"
                              onClick={() => handleDeleteAsset(lot.id)}
                              className="rounded p-1 text-slate-500 hover:text-red-400"
                              title="Excluir"
                            >
                              <Trash2 className="h-3 w-3" />
                            </button>
                          </div>
                        </div>
                      ))}
                    </div>
                  )}
                </div>
              );
            })
          : filteredItems.map((inv) => (
              <div key={inv.id} className="card flex flex-col gap-3 p-4 sm:flex-row sm:items-center sm:justify-between">
                <div className="min-w-0 space-y-1">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="h-2.5 w-2.5 rounded-full" style={{ backgroundColor: inv.asset_class_color }} />
                    <p className="text-sm font-semibold text-white">{inv.name}</p>
                    {inv.code && (
                      <span className="rounded bg-elevated px-1.5 py-0.5 text-[10px] font-mono text-slate-300">
                        {inv.code}
                      </span>
                    )}
                    <span className="rounded bg-slate-800 px-1.5 py-0.5 text-[10px] text-slate-300">
                      {inv.subtype || inv.asset_class_label}
                    </span>
                    {inv.is_liquid && (
                      <span className="inline-flex items-center gap-1 rounded bg-cyan-500/15 px-1.5 py-0.5 text-[10px] font-medium text-cyan-300">
                        <Droplets className="h-2.5 w-2.5" /> Liquidez / Reserva
                      </span>
                    )}
                  </div>
                  <p className="text-[11px] text-slate-500">
                    {inv.institution_raw} · alias IA:{' '}
                    <span className="text-emerald-400/80">{inv.clean_institution_alias}</span>
                    {inv.annual_rate ? ` · ${inv.annual_rate}% ${inv.rate_type || 'a.a.'}` : ''}
                    {inv.due_date ? ` · Venc. ${new Date(inv.due_date + 'T12:00:00').toLocaleDateString('pt-BR')}` : ''}
                  </p>
                </div>

                <div className="flex flex-wrap items-center gap-3 sm:justify-end">
                  <div className="text-right">
                    <p className="text-sm font-semibold text-white">
                      <MoneyValue value={inv.current_balance} />
                    </p>
                    <p className={`text-[11px] ${inv.profit_amount >= 0 ? 'text-emerald-400' : 'text-red-400'}`}>
                      <MoneyValue value={inv.profit_amount} showSign /> ({inv.profit_percent.toFixed(1)}%)
                    </p>
                  </div>
                  <div className="flex items-center gap-1.5">
                    <button
                      type="button"
                      onClick={() => setYieldItem(inv)}
                      className="rounded-lg border border-border bg-elevated/60 px-2 py-1 text-[11px] text-emerald-300 transition hover:bg-emerald-500/15"
                      title="Registrar rendimento / provento"
                    >
                      <Coins className="inline h-3 w-3 mr-1" />
                      Provento
                    </button>
                    <button
                      type="button"
                      onClick={() => {
                        setEditItem(inv);
                        setEditBalance(String(inv.current_balance));
                        setEditInvested(String(inv.amount_invested));
                      }}
                      className="rounded-lg p-1.5 text-slate-400 transition hover:bg-elevated hover:text-white"
                      title="Atualizar saldo"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => handleDeleteAsset(inv.id)}
                      className="rounded-lg p-1.5 text-slate-500 transition hover:bg-elevated hover:text-red-400"
                      title="Excluir ativo"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              </div>
            ))}

        {filteredItems.length === 0 && (
          <div className="card py-10 text-center">
            <TrendingUp className="mx-auto mb-2 h-6 w-6 text-slate-600" />
            <p className="text-sm text-slate-400">Nenhum ativo encontrado nesta classe.</p>
          </div>
        )}
      </div>

      {/* Recent Yields */}
      {data.yields.length > 0 && (
        <section className="card space-y-3">
          <h2 className="text-sm font-semibold text-white">Últimos proventos e rendimentos</h2>
          <div className="space-y-2">
            {data.yields.map((y) => (
              <div
                key={y.id}
                className="flex items-center justify-between rounded-xl border border-border bg-canvas/50 px-3 py-2 text-xs"
              >
                <div>
                  <p className="font-medium text-slate-200">
                    {y.investment_name}{' '}
                    <span className="ml-1 rounded bg-emerald-500/15 px-1.5 py-0.5 text-[10px] text-emerald-300">
                      {YIELD_LABELS[y.yield_type] || y.yield_type}
                    </span>
                  </p>
                  <p className="text-[11px] text-slate-500">
                    {new Date(y.date + 'T12:00:00').toLocaleDateString('pt-BR')}
                    {y.notes ? ` · ${y.notes}` : ''}
                  </p>
                </div>
                <div className="flex items-center gap-2">
                  <MoneyValue value={y.amount} showSign className="font-semibold text-emerald-400" />
                  <button
                    type="button"
                    onClick={() => handleDeleteYield(y.id)}
                    className="rounded p-1 text-slate-500 hover:text-red-400"
                    aria-label="Excluir rendimento"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>
            ))}
          </div>
        </section>
      )}

      {/* New Asset Modal */}
      <Modal open={newOpen} title="Novo investimento" onClose={() => setNewOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Nome do ativo</label>
              <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="input-field" placeholder="Ex: CDB Liquidez Diária" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Código / Ticker</label>
              <input value={form.code} onChange={(e) => setForm({ ...form, code: e.target.value })} className="input-field" placeholder="Ex: PETR4, HGLG11" />
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Corretora / Banco (anonimizado)</label>
              <input required value={form.institution_raw} onChange={(e) => setForm({ ...form, institution_raw: e.target.value })} className="input-field" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Classe</label>
              <select value={form.asset_class} onChange={(e) => setForm({ ...form, asset_class: e.target.value })} className="input-field">
                <option value="fixed_income">Renda Fixa</option>
                <option value="equity">Ações</option>
                <option value="real_estate">FIIs</option>
                <option value="etf">ETFs</option>
                <option value="mutual_fund">Fundos</option>
                <option value="pension">Previdência</option>
                <option value="crypto">Cripto</option>
                <option value="other">Outros</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor aplicado (R$)</label>
              <input required type="number" step="0.01" value={form.amount_invested} onChange={(e) => setForm({ ...form, amount_invested: e.target.value })} className="input-field" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Saldo atual (R$)</label>
              <input required type="number" step="0.01" value={form.current_balance} onChange={(e) => setForm({ ...form, current_balance: e.target.value })} className="input-field" />
            </div>
          </div>
          <div className="grid grid-cols-3 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Taxa</label>
              <input type="number" step="0.01" value={form.annual_rate} onChange={(e) => setForm({ ...form, annual_rate: e.target.value })} className="input-field" placeholder="110" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Indexador</label>
              <select value={form.rate_type} onChange={(e) => setForm({ ...form, rate_type: e.target.value })} className="input-field">
                <option value="CDI">CDI</option>
                <option value="IPCA">IPCA+</option>
                <option value="SELIC">SELIC</option>
                <option value="PRE">PRE</option>
                <option value="ANNUAL">% a.a.</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Vencimento</label>
              <input type="date" value={form.due_date} onChange={(e) => setForm({ ...form, due_date: e.target.value })} className="input-field" />
            </div>
          </div>
          <label className="flex items-center gap-2 text-xs text-slate-300">
            <input type="checkbox" checked={form.is_liquid} onChange={(e) => setForm({ ...form, is_liquid: e.target.checked })} className="rounded border-border bg-canvas accent-emerald-500" />
            Possui liquidez diária (somar na Reserva de Emergência)
          </label>
          <button type="submit" className="btn-primary w-full">Salvar ativo</button>
        </form>
      </Modal>

      {/* Update Balance Modal */}
      <Modal open={!!editItem} title={`Atualizar — ${editItem?.name ?? ''}`} onClose={() => setEditItem(null)}>
        <form onSubmit={handleUpdate} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Total aplicado (R$)</label>
            <input required type="number" step="0.01" value={editInvested} onChange={(e) => setEditInvested(e.target.value)} className="input-field" />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Saldo atual (R$)</label>
            <input required type="number" step="0.01" value={editBalance} onChange={(e) => setEditBalance(e.target.value)} className="input-field" />
          </div>
          <button type="submit" className="btn-primary w-full">Atualizar saldo</button>
        </form>
      </Modal>

      {/* Register Yield Modal */}
      <Modal open={!!yieldItem} title={`Registrar provento — ${yieldItem?.name ?? ''}`} onClose={() => setYieldItem(null)}>
        <form onSubmit={handleAddYield} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Data</label>
              <input required type="date" value={yieldForm.date} onChange={(e) => setYieldForm({ ...yieldForm, date: e.target.value })} className="input-field" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor líquido (R$)</label>
              <input required type="number" step="0.01" min="0.01" value={yieldForm.amount} onChange={(e) => setYieldForm({ ...yieldForm, amount: e.target.value })} className="input-field" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Tipo</label>
            <select value={yieldForm.yield_type} onChange={(e) => setYieldForm({ ...yieldForm, yield_type: e.target.value })} className="input-field">
              <option value="dividend">Dividendo</option>
              <option value="jcp">JCP</option>
              <option value="fii_rent">Aluguel FII</option>
              <option value="interest">Juros Renda Fixa</option>
              <option value="redemption_profit">Lucro de Resgate</option>
              <option value="other">Outro</option>
            </select>
          </div>
          <input value={yieldForm.notes} onChange={(e) => setYieldForm({ ...yieldForm, notes: e.target.value })} className="input-field" placeholder="Observação (opcional)" />
          <button type="submit" className="btn-primary w-full">Salvar provento</button>
        </form>
      </Modal>
      <InvestorProfileModal
        open={quizOpen}
        questions={profileData?.questions || []}
        onClose={() => setQuizOpen(false)}
        onCompleted={(updated) => setProfileData(updated)}
      />
    </div>
  );
}
