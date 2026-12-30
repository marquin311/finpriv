import { AlertCircle, Copy, Plus, Sparkles, Trash2 } from 'lucide-react';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api } from '../api/client';
import { Modal } from '../components/common/Modal';
import { MoneyValue } from '../components/common/MoneyValue';
import type { BudgetsResponse, Category } from '../types/api';

interface PlanPageProps {
  month: string;
  onAskAi?: (prompt: string) => void;
}

export function PlanPage({ month, onAskAi }: PlanPageProps) {
  const [data, setData] = useState<BudgetsResponse | null>(null);
  const [categories, setCategories] = useState<Category[]>([]);
  const [modalOpen, setModalOpen] = useState(false);
  const [clearModalOpen, setClearModalOpen] = useState(false);
  const [selectedCatId, setSelectedCatId] = useState('');
  const [plannedAmount, setPlannedAmount] = useState('');
  const [feedback, setFeedback] = useState<string | null>(null);

  const load = useCallback(async () => {
    const resp = await api.get<BudgetsResponse>(`/budgets?month=${month}`);
    setData(resp);
  }, [month]);

  useEffect(() => {
    load();
    api.get<Category[]>('/categories').then((list) => {
      const expenseRoots = list.filter((c) => c.type === 'expense' && c.parent_id === null);
      setCategories(expenseRoots);
      if (expenseRoots.length > 0) setSelectedCatId(String(expenseRoots[0].id));
    });
  }, [load]);

  const handleSave = async (e: FormEvent) => {
    e.preventDefault();
    if (!selectedCatId || !plannedAmount) return;
    await api.put('/budgets', {
      month,
      category_id: Number(selectedCatId),
      planned_amount: Number(plannedAmount),
    });
    setModalOpen(false);
    setPlannedAmount('');
    load();
  };

  const handleDeleteItem = async (id: number, catName: string) => {
    await api.del(`/budgets/${id}`);
    setFeedback(`Teto de "${catName}" removido.`);
    load();
  };

  const handleClearMonth = async () => {
    const resp = await api.del<{ deleted: number }>(`/budgets?month=${month}`);
    setClearModalOpen(false);
    setFeedback(`${resp.deleted} teto(s) removido(s) de ${month}.`);
    load();
  };

  const handleCopyPrevious = async () => {
    try {
      const resp = await api.post<{ copied: number; from_month: string }>(
        `/budgets/copy-previous?month=${month}`
      );
      setFeedback(`${resp.copied} categoria(s) copiada(s) de ${resp.from_month}.`);
      load();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'Não foi possível copiar.');
    }
  };

  if (!data) {
    return <div className="h-64 animate-pulse rounded-2xl bg-surface" />;
  }

  const eq = data.month_equation;

  return (
    <div className="space-y-5">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">Plano Mensal</h1>
          <p className="text-xs text-slate-400">Orçado vs. Realizado integrado com Metas, Fixos e Cartão</p>
        </div>
        <div className="flex flex-wrap gap-2">
          {onAskAi && (
            <button
              type="button"
              onClick={() =>
                onAskAi(
                  `Monte um plano de orçamento mensal realista para ${month} considerando minha média dos últimos 3 meses, parcelas futuras e metas.`
                )
              }
              className="btn-ai text-xs"
            >
              <Sparkles className="h-3.5 w-3.5" />
              Montar com IA
            </button>
          )}
          <button type="button" onClick={handleCopyPrevious} className="btn-ghost text-xs">
            <Copy className="h-3.5 w-3.5" />
            Copiar mês anterior
          </button>
          {data.items.length > 0 && (
            <button
              type="button"
              onClick={() => setClearModalOpen(true)}
              className="btn-ghost text-xs text-red-300 hover:border-red-500/40 hover:bg-red-500/10"
            >
              <Trash2 className="h-3.5 w-3.5" />
              Limpar mês
            </button>
          )}
          <button type="button" onClick={() => setModalOpen(true)} className="btn-primary text-xs">
            <Plus className="h-3.5 w-3.5" />
            Definir teto
          </button>
        </div>
      </div>

      {feedback && (
        <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 px-3 py-2 text-xs text-emerald-200">
          {feedback}
        </div>
      )}

      {/* Month Equation Strip */}
      {eq && eq.expected_income_3m > 0 && (
        <section className="card border-cyan-500/25 bg-gradient-to-r from-cyan-500/5 via-surface to-surface p-4">
          <div className="flex flex-wrap items-center justify-between gap-2 mb-2.5">
            <p className="text-xs font-semibold text-cyan-200">Equação do Mês (Visão Integrada)</p>
            <span
              className={`rounded-full px-2.5 py-0.5 text-[10px] font-semibold ${
                eq.projected_surplus >= 0
                  ? 'bg-emerald-500/15 text-emerald-300'
                  : 'bg-red-500/15 text-red-300'
              }`}
            >
              Sobra projetada: <MoneyValue value={eq.projected_surplus} showSign />
            </span>
          </div>
          <div className="grid grid-cols-2 gap-3 sm:grid-cols-4 text-xs">
            <div>
              <p className="text-[10px] text-slate-400">Receita média (3m)</p>
              <p className="mt-0.5 font-semibold text-emerald-300">
                <MoneyValue value={eq.expected_income_3m} />
              </p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400">Fixos / Cartão no mês</p>
              <p className="mt-0.5 font-semibold text-slate-200">
                <MoneyValue value={Math.max(eq.committed_recurring, eq.committed_card_in_month)} />
              </p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400">Aporte mensal metas</p>
              <p className="mt-0.5 font-semibold text-violet-300">
                − <MoneyValue value={eq.required_goals_monthly} />
              </p>
            </div>
            <div>
              <p className="text-[10px] text-slate-400">Margem p/ orçar</p>
              <p
                className={`mt-0.5 font-semibold ${
                  eq.available_to_budget >= 0 ? 'text-cyan-300' : 'text-red-400'
                }`}
              >
                <MoneyValue value={eq.available_to_budget} />
              </p>
            </div>
          </div>
        </section>
      )}

      {/* Totals */}
      <div className="grid grid-cols-3 gap-3">
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Orçado total</p>
          <p className="mt-1 text-base font-semibold text-slate-100">
            <MoneyValue value={data.total_planned} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Realizado</p>
          <p className="mt-1 text-base font-semibold text-slate-100">
            <MoneyValue value={data.total_actual} />
          </p>
        </div>
        <div className="card p-3.5">
          <p className="text-[11px] text-slate-400">Saldo restante</p>
          <p
            className={`mt-1 text-base font-semibold ${
              data.total_remaining >= 0 ? 'text-emerald-400' : 'text-red-400'
            }`}
          >
            <MoneyValue value={data.total_remaining} showSign />
          </p>
        </div>
      </div>

      {/* Category Progress Rows */}
      <div className="space-y-3">
        {data.items.map((item) => {
          const barColor =
            item.status === 'red'
              ? 'bg-red-500'
              : item.status === 'yellow'
              ? 'bg-amber-400'
              : 'bg-emerald-500';
          const badgeColor =
            item.status === 'red'
              ? 'text-red-300 bg-red-500/15'
              : item.status === 'yellow'
              ? 'text-amber-300 bg-amber-500/15'
              : 'text-emerald-300 bg-emerald-500/15';
          const committedOver = (item.committed_amount ?? 0) > item.planned_amount;

          return (
            <div key={item.id} className="card space-y-2.5 p-4">
              <div className="flex items-center justify-between gap-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span
                    className="h-2.5 w-2.5 rounded-full"
                    style={{ backgroundColor: item.category_color }}
                  />
                  <span className="text-sm font-semibold text-white">{item.category_name}</span>
                  <span className={`rounded-md px-2 py-0.5 text-[10px] font-semibold ${badgeColor}`}>
                    {item.usage_percent.toFixed(0)}%
                  </span>
                  {committedOver && (
                    <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/15 px-2 py-0.5 text-[10px] text-amber-300">
                      <AlertCircle className="h-3 w-3" />
                      Fixos/cartão já comprometem <MoneyValue value={item.committed_amount ?? 0} />
                    </span>
                  )}
                </div>
                <div className="flex items-center gap-2">
                  <button
                    type="button"
                    onClick={() => {
                      setSelectedCatId(String(item.category_id));
                      setPlannedAmount(String(item.planned_amount));
                      setModalOpen(true);
                    }}
                    className="text-xs text-slate-400 hover:text-emerald-400"
                  >
                    Editar
                  </button>
                  <button
                    type="button"
                    onClick={() => handleDeleteItem(item.id, item.category_name)}
                    className="rounded-lg p-1 text-slate-500 transition hover:bg-elevated hover:text-red-400"
                    title="Remover teto"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              </div>

              <div className="h-2.5 overflow-hidden rounded-full bg-canvas">
                <div
                  className={`h-full rounded-full transition-all ${barColor}`}
                  style={{ width: `${Math.min(100, item.usage_percent)}%` }}
                />
              </div>

              <div className="flex items-center justify-between text-xs text-slate-400">
                <span>
                  Realizado: <MoneyValue value={item.actual_amount} className="text-slate-200 font-medium" />
                  {' '}de <MoneyValue value={item.planned_amount} />
                </span>
                <span className={item.remaining_amount >= 0 ? 'text-emerald-400' : 'text-red-400'}>
                  {item.remaining_amount >= 0 ? 'Resta ' : 'Excedeu '}
                  <MoneyValue value={Math.abs(item.remaining_amount)} />
                </span>
              </div>
            </div>
          );
        })}

        {data.items.length === 0 && (
          <div className="card py-10 text-center space-y-3">
            <p className="text-sm text-slate-400">Nenhum orçamento definido para este mês.</p>
            {onAskAi && (
              <button
                type="button"
                onClick={() =>
                  onAskAi(
                    `Monte um plano de orçamento mensal realista para ${month} considerando minha média dos últimos 3 meses, parcelas futuras e metas.`
                  )
                }
                className="btn-ai mx-auto text-xs"
              >
                <Sparkles className="h-3.5 w-3.5" />
                Gerar orçamento automático com IA
              </button>
            )}
          </div>
        )}
      </div>

      <Modal open={modalOpen} title="Definir orçamento da categoria" onClose={() => setModalOpen(false)}>
        <form onSubmit={handleSave} className="space-y-3">
          <div>
            <label className="mb-1 block text-xs text-slate-400">Categoria</label>
            <select
              value={selectedCatId}
              onChange={(e) => setSelectedCatId(e.target.value)}
              className="input-field"
            >
              {categories.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Teto mensal (R$)</label>
            <input
              required
              type="number"
              step="0.01"
              min="0"
              value={plannedAmount}
              onChange={(e) => setPlannedAmount(e.target.value)}
              className="input-field"
            />
          </div>
          <button type="submit" className="btn-primary w-full">Salvar orçamento</button>
        </form>
      </Modal>

      <Modal open={clearModalOpen} title={`Limpar plano de ${month}`} onClose={() => setClearModalOpen(false)}>
        <div className="space-y-4">
          <p className="text-sm text-slate-300">
            Deseja remover todos os <strong className="text-white">{data.items.length}</strong> tetos de orçamento definidos para <strong className="text-white">{month}</strong>?
          </p>
          <div className="flex justify-end gap-2">
            <button type="button" onClick={() => setClearModalOpen(false)} className="btn-ghost text-xs">
              Cancelar
            </button>
            <button
              type="button"
              onClick={handleClearMonth}
              className="rounded-xl bg-red-600 px-4 py-2 text-xs font-semibold text-white transition hover:bg-red-500"
            >
              Limpar mês
            </button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
