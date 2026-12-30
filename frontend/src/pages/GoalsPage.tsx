import { Link2, Pencil, Plus, Shield, Sparkles, Target, Trash2, X } from 'lucide-react';
import { useCallback, useEffect, useMemo, useState, type FormEvent } from 'react';
import { api, formatBRL } from '../api/client';
import { Modal } from '../components/common/Modal';
import { MoneyValue } from '../components/common/MoneyValue';
import type { GoalItem, GoalsResponse, InvestmentItem, InvestmentsResponse } from '../types/api';

interface GoalsPageProps {
  month: string;
  onAskAi?: (prompt: string) => void;
}

const GOAL_AI_CHIPS = [
  'Quero uma moto de R$ 12.000',
  'Quero um carro até R$ 50.000',
  'Quero financiar um apartamento de R$ 250.000',
];

interface GroupedInvOption {
  key: string;
  label: string;
  totalBalance: number;
  ids: number[];
  lotCount: number;
}

export function GoalsPage({ month, onAskAi }: GoalsPageProps) {
  const [data, setData] = useState<GoalsResponse | null>(null);
  const [aiGoalInput, setAiGoalInput] = useState('');
  const [newGoalOpen, setNewGoalOpen] = useState(false);
  const [contribGoal, setContribGoal] = useState<GoalItem | null>(null);
  const [contribAmount, setContribAmount] = useState('');

  const [editGoal, setEditGoal] = useState<GoalItem | null>(null);
  const [editForm, setEditForm] = useState({ name: '', target_amount: '', current_amount: '', target_date: '' });

  const [deleteTarget, setDeleteTarget] = useState<GoalItem | null>(null);

  const [linkGoal, setLinkGoal] = useState<GoalItem | null>(null);
  const [invOptions, setInvOptions] = useState<InvestmentItem[]>([]);
  const [selectedGroupKey, setSelectedGroupKey] = useState('');
  const [linkAmount, setLinkAmount] = useState('');
  const [linking, setLinking] = useState(false);

  const [form, setForm] = useState({
    name: '',
    target_amount: '',
    current_amount: '0',
    target_date: '',
  });

  const load = useCallback(async () => {
    const resp = await api.get<GoalsResponse>(`/goals?month=${month}`);
    setData(resp);
  }, [month]);

  useEffect(() => {
    load();
  }, [load]);

  const groupedOptions = useMemo<GroupedInvOption[]>(() => {
    const active = invOptions.filter((i) => i.current_balance > 0);
    const map = new Map<string, GroupedInvOption>();
    for (const inv of active) {
      const ratePart = inv.annual_rate ? `${inv.annual_rate}% ${inv.rate_type || 'a.a.'}` : '';
      const key = `${inv.name}|${inv.institution_raw}|${inv.asset_class}|${ratePart}`;
      const existing = map.get(key);
      if (existing) {
        existing.totalBalance += inv.current_balance;
        existing.ids.push(inv.id);
        existing.lotCount += 1;
      } else {
        map.set(key, {
          key,
          label: `${inv.name}${ratePart ? ` · ${ratePart}` : ''}`,
          totalBalance: inv.current_balance,
          ids: [inv.id],
          lotCount: 1,
        });
      }
    }
    return Array.from(map.values()).sort((a, b) => b.totalBalance - a.totalBalance);
  }, [invOptions]);

  const openLinkModal = async (goal: GoalItem) => {
    setLinkGoal(goal);
    setLinkAmount('');
    const resp = await api.get<InvestmentsResponse>(`/investments?month=${month}`);
    setInvOptions(resp.items);
    const active = resp.items.filter((i) => i.current_balance > 0);
    if (active.length > 0) {
      const first = active[0];
      const ratePart = first.annual_rate ? `${first.annual_rate}% ${first.rate_type || 'a.a.'}` : '';
      setSelectedGroupKey(`${first.name}|${first.institution_raw}|${first.asset_class}|${ratePart}`);
    } else {
      setSelectedGroupKey('');
    }
  };

  const handleLinkSubmit = async (e: FormEvent) => {
    e.preventDefault();
    if (!linkGoal || !selectedGroupKey) return;
    const grp = groupedOptions.find((g) => g.key === selectedGroupKey);
    if (!grp) return;
    setLinking(true);
    try {
      await api.post(`/goals/${linkGoal.id}/links`, {
        investment_ids: grp.ids,
        allocated_amount: linkAmount ? Number(linkAmount) : null,
      });
      setLinkGoal(null);
      setLinkAmount('');
      load();
    } finally {
      setLinking(false);
    }
  };

  const handleUnlink = async (goalId: number, linkId: number) => {
    await api.del(`/goals/${goalId}/links/${linkId}`);
    load();
  };

  const handleCreate = async (e: FormEvent) => {
    e.preventDefault();
    await api.post('/goals', {
      name: form.name,
      target_amount: Number(form.target_amount),
      current_amount: Number(form.current_amount || 0),
      target_date: form.target_date || null,
      is_emergency_fund: false,
    });
    setNewGoalOpen(false);
    setForm({ name: '', target_amount: '', current_amount: '0', target_date: '' });
    load();
  };

  const openEditModal = (g: GoalItem) => {
    setEditGoal(g);
    setEditForm({
      name: g.name,
      target_amount: String(g.target_amount),
      current_amount: String(g.current_amount),
      target_date: g.target_date || '',
    });
  };

  const handleEdit = async (e: FormEvent) => {
    e.preventDefault();
    if (!editGoal) return;
    await api.patch(`/goals/${editGoal.id}`, {
      name: editForm.name,
      target_amount: Number(editForm.target_amount),
      current_amount: Number(editForm.current_amount || 0),
      target_date: editForm.target_date || null,
    });
    setEditGoal(null);
    load();
  };

  const handleDelete = async () => {
    if (!deleteTarget) return;
    await api.del(`/goals/${deleteTarget.id}`);
    setDeleteTarget(null);
    load();
  };

  const handleContribute = async (e: FormEvent) => {
    e.preventDefault();
    if (!contribGoal || !contribAmount) return;
    await api.post(`/goals/${contribGoal.id}/contribute`, { amount: Number(contribAmount) });
    setContribGoal(null);
    setContribAmount('');
    load();
  };

  if (!data) {
    return <div className="h-64 animate-pulse rounded-2xl bg-surface" />;
  }

  const emergency = data.items.find((g) => g.is_emergency_fund);
  const customGoals = data.items.filter((g) => !g.is_emergency_fund);
  const suggestedEmergencyTarget = Math.round((data.avg_monthly_expense_3m || 0) * 6 * 100) / 100;

  const handleActivateEmergency = async () => {
    await api.post('/goals', {
      name: 'Reserva de Emergência',
      is_emergency_fund: true,
      emergency_months_target: 6,
      target_amount: suggestedEmergencyTarget,
      current_amount: 0,
      notes: 'Calculada automaticamente em 6 meses de custo de vida médio.',
    });
    load();
  };

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">Metas e Reserva</h1>
          <p className="text-xs text-slate-400">
            Custo de vida médio (3m):{' '}
            <MoneyValue value={data.avg_monthly_expense_3m} className="text-slate-200 font-medium" />
            {(data.portfolio_free_total ?? 0) > 0 && (
              <>
                {' '}· Livre na carteira:{' '}
                <MoneyValue value={data.portfolio_free_total ?? 0} className="text-emerald-300 font-medium" />
              </>
            )}
          </p>
        </div>
        <button type="button" onClick={() => setNewGoalOpen(true)} className="btn-primary text-xs">
          <Plus className="h-3.5 w-3.5" />
          Nova meta
        </button>
      </div>

      {/* Plan Goal with AI */}
      {onAskAi && (
        <section className="card border-violet-500/30 bg-gradient-to-r from-violet-500/10 via-indigo-500/5 to-surface space-y-3">
          <div className="flex items-center gap-2 text-sm font-semibold text-white">
            <Sparkles className="h-4 w-4 text-violet-300" />
            <span>Planejar objetivo com a IA</span>
          </div>
          <form
            onSubmit={(e) => {
              e.preventDefault();
              if (!aiGoalInput.trim()) return;
              onAskAi(aiGoalInput.trim());
              setAiGoalInput('');
            }}
            className="flex flex-col gap-2 sm:flex-row"
          >
            <input
              value={aiGoalInput}
              onChange={(e) => setAiGoalInput(e.target.value)}
              placeholder="Ex: Quero comprar uma moto de R$ 12.000 ou financiar uma casa..."
              className="input-field flex-1"
            />
            <button type="submit" disabled={!aiGoalInput.trim()} className="btn-ai text-xs shrink-0">
              <Sparkles className="h-3.5 w-3.5" />
              Simular e criar
            </button>
          </form>
          <div className="flex flex-wrap gap-1.5">
            {GOAL_AI_CHIPS.map((chip) => (
              <button
                key={chip}
                type="button"
                onClick={() => onAskAi(chip)}
                className="rounded-full border border-violet-500/30 bg-canvas/60 px-2.5 py-1 text-[11px] text-violet-200 transition hover:bg-violet-500/20"
              >
                {chip}
              </button>
            ))}
          </div>
        </section>
      )}

      {/* Emergency Fund Hero Card */}
      {emergency ? (
        <section className="card relative overflow-hidden border-emerald-500/35 bg-gradient-to-br from-emerald-500/10 via-surface to-surface">
          <div className="flex flex-wrap items-start justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-500/20 ring-1 ring-emerald-500/35">
                <Shield className="h-6 w-6 text-emerald-400" />
              </div>
              <div>
                <h2 className="text-base font-semibold text-white">{emergency.name}</h2>
                <p className="text-xs text-emerald-300">
                  {emergency.months_covered ?? 0} de {emergency.emergency_months_target} meses de custo de vida cobertos
                </p>
              </div>
            </div>
            <div className="flex flex-wrap items-center gap-1.5">
              <button
                type="button"
                onClick={() => openLinkModal(emergency)}
                className="btn-ghost py-1.5 px-2.5 text-xs"
                title="Vincular investimentos da carteira"
              >
                <Link2 className="h-3.5 w-3.5 text-cyan-300" />
                Vincular
              </button>
              <button
                type="button"
                onClick={() => setContribGoal(emergency)}
                className="btn-primary text-xs py-1.5 px-3"
              >
                + Aporte
              </button>
              <button
                type="button"
                onClick={() => openEditModal(emergency)}
                className="rounded-lg p-1.5 text-slate-400 transition hover:bg-elevated hover:text-white"
                title="Editar meta"
              >
                <Pencil className="h-3.5 w-3.5" />
              </button>
              <button
                type="button"
                onClick={() => setDeleteTarget(emergency)}
                className="rounded-lg p-1.5 text-slate-500 transition hover:bg-elevated hover:text-red-400"
                title="Excluir meta"
              >
                <Trash2 className="h-3.5 w-3.5" />
              </button>
            </div>
          </div>

          <div className="mt-4 flex flex-wrap items-baseline justify-between gap-2 text-sm">
            <div>
              <MoneyValue value={emergency.effective_current_amount ?? emergency.current_amount} className="text-xl font-bold text-white" />
              <span className="ml-2 text-xs text-slate-400">
                de <MoneyValue value={emergency.target_amount} />
              </span>
              {(emergency.liquid_investments_included ?? 0) > 0 && (
                <p className="mt-0.5 text-[11px] text-cyan-300">
                  Inclui <MoneyValue value={emergency.liquid_investments_included ?? 0} /> em investimentos líquidos livres
                </p>
              )}
            </div>
            <span className="text-xs font-semibold text-emerald-400">
              {emergency.raw_progress_percent.toFixed(1)}%
            </span>
          </div>

          <div className="mt-2.5 h-2.5 overflow-hidden rounded-full bg-canvas">
            <div
              className="h-full rounded-full bg-emerald-500 transition-all"
              style={{ width: `${emergency.progress_percent}%` }}
            />
          </div>

          {emergency.linked_investments && emergency.linked_investments.length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {emergency.linked_investments.map((lnk) => (
                <span
                  key={lnk.link_id}
                  className="inline-flex items-center gap-1 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2.5 py-0.5 text-[10px] text-cyan-200"
                >
                  {lnk.investment_name}: <MoneyValue value={lnk.effective_amount} />
                  <button
                    type="button"
                    onClick={() => handleUnlink(emergency.id, lnk.link_id)}
                    className="ml-0.5 text-cyan-300 hover:text-white"
                    title="Desvincular"
                  >
                    <X className="h-2.5 w-2.5" />
                  </button>
                </span>
              ))}
            </div>
          )}

          {emergency.monthly_contribution_suggested ? (
            <p className="mt-3 text-xs text-slate-400">
              Aporte mensal sugerido:{' '}
              <MoneyValue value={emergency.monthly_contribution_suggested} className="text-emerald-300 font-medium" />
            </p>
          ) : null}
        </section>
      ) : (
        <section className="card border-dashed border-emerald-500/40 bg-emerald-500/5 space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-3">
            <div className="flex items-center gap-3">
              <div className="flex h-11 w-11 items-center justify-center rounded-xl bg-emerald-500/15 ring-1 ring-emerald-500/30">
                <Shield className="h-6 w-6 text-emerald-400" />
              </div>
              <div>
                <h2 className="text-base font-semibold text-white">Ativar Reserva de Emergência</h2>
                <p className="text-xs text-slate-400">
                  Meta sugerida (6 meses):{' '}
                  <MoneyValue value={suggestedEmergencyTarget} className="font-semibold text-emerald-300" />
                  {(data.liquid_investments_total ?? 0) > 0 && (
                    <> · já inclui <MoneyValue value={data.liquid_investments_total ?? 0} className="text-cyan-300" /> líquidos</>
                  )}
                </p>
              </div>
            </div>
            <button type="button" onClick={handleActivateEmergency} className="btn-primary text-xs">
              <Plus className="h-3.5 w-3.5" />
              Ativar Reserva (6 meses)
            </button>
          </div>
        </section>
      )}

      {/* Custom Goals Grid */}
      {customGoals.length > 0 ? (
        <div className="grid gap-4 sm:grid-cols-2">
          {customGoals.map((g) => {
            const effectiveCurrent = g.effective_current_amount ?? g.current_amount;
            const linkedTotal = g.linked_investments_total ?? 0;
            return (
              <div key={g.id} className="card space-y-3">
                <div className="flex items-start justify-between gap-2">
                  <div className="flex items-center gap-2.5">
                    <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-violet-500/15 ring-1 ring-violet-500/30">
                      <Target className="h-4 w-4 text-violet-300" />
                    </div>
                    <div>
                      <h3 className="text-sm font-semibold text-white">{g.name}</h3>
                      {g.target_date && (
                        <p className="text-[11px] text-slate-500">
                          Prazo: {new Date(g.target_date + 'T12:00:00').toLocaleDateString('pt-BR')}
                        </p>
                      )}
                    </div>
                  </div>
                  <div className="flex items-center gap-1">
                    <button
                      type="button"
                      onClick={() => openLinkModal(g)}
                      className="rounded-lg p-1.5 text-cyan-300 transition hover:bg-cyan-500/15"
                      title="Vincular da carteira"
                    >
                      <Link2 className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => openEditModal(g)}
                      className="rounded-lg p-1.5 text-slate-400 transition hover:bg-elevated hover:text-white"
                      title="Editar meta"
                    >
                      <Pencil className="h-3.5 w-3.5" />
                    </button>
                    <button
                      type="button"
                      onClick={() => setDeleteTarget(g)}
                      className="rounded-lg p-1.5 text-slate-500 transition hover:bg-elevated hover:text-red-400"
                      title="Excluir meta"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>

                <div className="flex items-baseline justify-between">
                  <div>
                    <MoneyValue value={effectiveCurrent} className="text-base font-semibold text-white" />
                    <span className="ml-1.5 text-xs text-slate-400">
                      / <MoneyValue value={g.target_amount} />
                    </span>
                    {linkedTotal > 0 && (
                      <p className="text-[10px] text-cyan-300">
                        Manual: <MoneyValue value={g.current_amount} /> · Carteira: <MoneyValue value={linkedTotal} />
                      </p>
                    )}
                  </div>
                  <span className="text-xs font-medium text-violet-300">{g.raw_progress_percent.toFixed(0)}%</span>
                </div>

                <div className="h-2 overflow-hidden rounded-full bg-canvas">
                  <div
                    className="h-full rounded-full bg-gradient-to-r from-indigo-500 to-violet-500"
                    style={{ width: `${g.progress_percent}%` }}
                  />
                </div>

                {g.linked_investments && g.linked_investments.length > 0 && (
                  <div className="flex flex-wrap gap-1.5">
                    {g.linked_investments.map((lnk) => (
                      <span
                        key={lnk.link_id}
                        className="inline-flex items-center gap-1 rounded-full border border-cyan-500/30 bg-cyan-500/10 px-2 py-0.5 text-[10px] text-cyan-200"
                      >
                        {lnk.investment_name}: <MoneyValue value={lnk.effective_amount} />
                        <button
                          type="button"
                          onClick={() => handleUnlink(g.id, lnk.link_id)}
                          className="ml-0.5 text-cyan-300 hover:text-white"
                          title="Desvincular"
                        >
                          <X className="h-2.5 w-2.5" />
                        </button>
                      </span>
                    ))}
                  </div>
                )}

                <div className="flex items-center justify-between gap-2 pt-1">
                  {g.monthly_contribution_suggested ? (
                    <p className="text-[11px] text-slate-400">
                      Aporte sugerido: <MoneyValue value={g.monthly_contribution_suggested} className="text-slate-200" />/mês
                    </p>
                  ) : (
                    <span />
                  )}
                  <button
                    type="button"
                    onClick={() => setContribGoal(g)}
                    className="btn-ghost py-1 px-2.5 text-xs"
                  >
                    + Aporte
                  </button>
                </div>
              </div>
            );
          })}
        </div>
      ) : (
        <div className="card py-8 text-center space-y-2">
          <Target className="mx-auto h-6 w-6 text-slate-500" />
          <p className="text-sm font-medium text-slate-300">Nenhuma meta personalizada cadastrada</p>
          <p className="text-xs text-slate-500">Crie objetivos como viagem, troca de carro ou entrada de imóvel.</p>
          <button type="button" onClick={() => setNewGoalOpen(true)} className="btn-ghost mx-auto mt-2 text-xs">
            <Plus className="h-3.5 w-3.5" />
            Criar primeira meta
          </button>
        </div>
      )}

      {/* Create Goal Modal */}
      <Modal open={newGoalOpen} title="Nova meta financeira" onClose={() => setNewGoalOpen(false)}>
        <form onSubmit={handleCreate} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Nome da meta</label>
            <input required value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} className="input-field" placeholder="Ex: Trocar de carro" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor alvo (R$)</label>
              <input required type="number" step="0.01" value={form.target_amount} onChange={(e) => setForm({ ...form, target_amount: e.target.value })} className="input-field" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor atual (R$)</label>
              <input type="number" step="0.01" value={form.current_amount} onChange={(e) => setForm({ ...form, current_amount: e.target.value })} className="input-field" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Data alvo (opcional)</label>
            <input type="date" value={form.target_date} onChange={(e) => setForm({ ...form, target_date: e.target.value })} className="input-field" />
          </div>
          <button type="submit" className="btn-primary w-full">Criar meta</button>
        </form>
      </Modal>

      {/* Edit Goal Modal */}
      <Modal open={!!editGoal} title={`Editar meta — ${editGoal?.name ?? ''}`} onClose={() => setEditGoal(null)}>
        <form onSubmit={handleEdit} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Nome</label>
            <input required value={editForm.name} onChange={(e) => setEditForm({ ...editForm, name: e.target.value })} className="input-field" />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor alvo (R$)</label>
              <input required type="number" step="0.01" value={editForm.target_amount} onChange={(e) => setEditForm({ ...editForm, target_amount: e.target.value })} className="input-field" />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Aporte manual (R$)</label>
              <input type="number" step="0.01" value={editForm.current_amount} onChange={(e) => setEditForm({ ...editForm, current_amount: e.target.value })} className="input-field" />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Data alvo (opcional)</label>
            <input type="date" value={editForm.target_date} onChange={(e) => setEditForm({ ...editForm, target_date: e.target.value })} className="input-field" />
          </div>
          <button type="submit" className="btn-primary w-full">Salvar alterações</button>
        </form>
      </Modal>

      {/* Delete Confirmation Modal */}
      <Modal open={!!deleteTarget} title="Excluir meta" onClose={() => setDeleteTarget(null)}>
        <div className="space-y-4">
          <p className="text-sm text-slate-300">
            Tem certeza que deseja excluir a meta <strong className="text-white">{deleteTarget?.name}</strong>?
            Vínculos com investimentos serão desfeitos (os ativos continuam intactos na Carteira).
          </p>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setDeleteTarget(null)} className="btn-ghost text-xs">
              Cancelar
            </button>
            <button
              type="button"
              onClick={handleDelete}
              className="rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-red-500"
            >
              Excluir meta
            </button>
          </div>
        </div>
      </Modal>

      {/* Link Investment Modal */}
      <Modal open={!!linkGoal} title={`Vincular da Carteira — ${linkGoal?.name ?? ''}`} onClose={() => setLinkGoal(null)}>
        <form onSubmit={handleLinkSubmit} className="space-y-3">
          {groupedOptions.length === 0 ? (
            <p className="text-xs text-slate-400">Nenhum investimento com saldo positivo encontrado na Carteira.</p>
          ) : (
            <>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Posição / Grupo de investimentos</label>
                <select
                  value={selectedGroupKey}
                  onChange={(e) => setSelectedGroupKey(e.target.value)}
                  className="input-field"
                >
                  {groupedOptions.map((grp) => (
                    <option key={grp.key} value={grp.key}>
                      {grp.label} ({grp.lotCount > 1 ? `${grp.lotCount} lotes · ` : ''}{formatBRL(grp.totalBalance)})
                    </option>
                  ))}
                </select>
              </div>
              <div>
                <label className="mb-1 block text-xs text-slate-400">Valor a reservar (R$ — deixe vazio para 100%)</label>
                <input
                  type="number"
                  step="0.01"
                  min="0.01"
                  value={linkAmount}
                  onChange={(e) => setLinkAmount(e.target.value)}
                  className="input-field"
                  placeholder="Ex: 3000.00"
                />
              </div>
              <button type="submit" disabled={linking} className="btn-primary w-full">
                {linking ? 'Vinculando...' : 'Confirmar vínculo'}
              </button>
            </>
          )}
        </form>
      </Modal>

      {/* Contribution Modal */}
      <Modal open={!!contribGoal} title={`Registrar aporte — ${contribGoal?.name ?? ''}`} onClose={() => setContribGoal(null)}>
        <form onSubmit={handleContribute} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Valor do aporte (R$)</label>
            <input
              required
              type="number"
              step="0.01"
              min="0.01"
              value={contribAmount}
              onChange={(e) => setContribAmount(e.target.value)}
              className="input-field"
              placeholder="Ex: 500.00"
            />
          </div>
          <button type="submit" className="btn-primary w-full">Confirmar aporte</button>
        </form>
      </Modal>
    </div>
  );
}
