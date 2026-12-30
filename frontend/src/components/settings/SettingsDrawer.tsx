import {
  ArrowLeftRight,
  Download,
  RefreshCw,
  ShieldCheck,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { api } from '../../api/client';
import type { CategorizationRuleItem, PluggyConnectedItem, SyncLogItem } from '../../types/api';

interface SettingsDrawerProps {
  open: boolean;
  onClose: () => void;
  onDataChanged: () => void;
}

interface AiStatusResp {
  clean_copy_mode: boolean;
  roles: Record<string, { role: string; provider: string; model: string; key_configured: boolean; effective_mode: string }>;
}

export function SettingsDrawer({ open, onClose, onDataChanged }: SettingsDrawerProps) {
  const [tab, setTab] = useState<'connections' | 'rules' | 'ai'>('connections');
  const [items, setItems] = useState<PluggyConnectedItem[]>([]);
  const [logs, setLogs] = useState<SyncLogItem[]>([]);
  const [rules, setRules] = useState<CategorizationRuleItem[]>([]);
  const [aiStatus, setAiStatus] = useState<AiStatusResp | null>(null);
  const [feedback, setFeedback] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const [newCatName, setNewCatName] = useState('');
  const [newCatType, setNewCatType] = useState<'expense' | 'income' | 'transfer'>('expense');
  const [newCatColor, setNewCatColor] = useState('#10B981');

  const loadAll = async () => {
    api.get<PluggyConnectedItem[]>('/pluggy/items').then(setItems).catch(() => undefined);
    api.get<SyncLogItem[]>('/sync/logs').then(setLogs).catch(() => undefined);
    api.get<CategorizationRuleItem[]>('/rules').then(setRules).catch(() => undefined);
    api.get<AiStatusResp>('/ai/status').then(setAiStatus).catch(() => undefined);
  };

  useEffect(() => {
    if (open) {
      setFeedback(null);
      loadAll();
    }
  }, [open]);

  if (!open) return null;

  const handleSyncAll = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.post<{
        status: string;
        imported?: number;
        investments_synced?: number;
        transfers_reconciled?: number;
        message?: string;
      }>('/sync/pluggy');
      setFeedback(
        res.status === 'skipped'
          ? res.message || 'Pluggy não configurado.'
          : `Sync OK: ${res.imported ?? 0} lançamentos, ${res.investments_synced ?? 0} investimentos, ${res.transfers_reconciled ?? 0} transferências reconciliadas.`
      );
      loadAll();
      onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleReconcile = async () => {
    setBusy(true);
    try {
      const res = await api.post<{ reconciled: number }>('/transactions/reconcile-transfers');
      setFeedback(`${res.reconciled} transferência(s)/pagamento(s) de fatura reconciliado(s).`);
      onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleCleanupSeed = async () => {
    if (!window.confirm('Remover apenas os dados fictícios (seed) preservando seus dados reais da Pluggy?')) {
      return;
    }
    setBusy(true);
    try {
      const res = await api.post<{ removed_seed_transactions: number; removed_seed_accounts: number }>(
        '/settings/cleanup-seed'
      );
      setFeedback(
        `Limpeza concluída: ${res.removed_seed_transactions} transação(ões) e ${res.removed_seed_accounts} conta(s) fictícias removidas.`
      );
      onDataChanged();
    } finally {
      setBusy(false);
    }
  };

  const handleRemoveItem = async (itemId: string) => {
    await api.del(`/pluggy/items/${itemId}`);
    loadAll();
  };

  const handleDeleteRule = async (id: number) => {
    await api.del(`/rules/${id}`);
    setRules((prev) => prev.filter((r) => r.id !== id));
  };

  const handleCreateCategory = async (e: FormEvent) => {
    e.preventDefault();
    if (!newCatName.trim()) return;
    await api.post('/categories', {
      name: newCatName.trim(),
      type: newCatType,
      color: newCatColor,
    });
    setNewCatName('');
    setFeedback(`Categoria "${newCatName.trim()}" criada.`);
    onDataChanged();
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
      <div className="flex h-full w-full flex-col border-l border-border bg-surface shadow-2xl sm:max-w-lg">
        <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
          <div>
            <h2 className="text-sm font-semibold text-white">Configurações e Manutenção</h2>
            <p className="text-[11px] text-slate-400">Conexões, regras, backup e status de IA</p>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-elevated hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex gap-2 border-b border-border px-4 py-2">
          {[
            { id: 'connections', label: 'Conexões & Backup' },
            { id: 'rules', label: 'Regras & Categorias' },
            { id: 'ai', label: 'IA & Privacidade' },
          ].map((t) => (
            <button
              key={t.id}
              type="button"
              onClick={() => setTab(t.id as typeof tab)}
              className={`rounded-lg px-2.5 py-1.5 text-xs font-medium transition ${
                tab === t.id
                  ? 'bg-emerald-500/20 text-emerald-300 ring-1 ring-emerald-500/30'
                  : 'text-slate-400 hover:bg-elevated hover:text-slate-200'
              }`}
            >
              {t.label}
            </button>
          ))}
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {feedback && (
            <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3 text-xs text-emerald-200">
              {feedback}
            </div>
          )}

          {tab === 'connections' && (
            <>
              <div className="grid grid-cols-2 gap-2">
                <button type="button" disabled={busy} onClick={handleSyncAll} className="btn-primary text-xs">
                  <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
                  Sincronizar tudo
                </button>
                <button type="button" disabled={busy} onClick={handleReconcile} className="btn-ghost text-xs">
                  <ArrowLeftRight className="h-3.5 w-3.5" />
                  Reconciliar faturas
                </button>
                <a href="/api/v1/settings/export/json" className="btn-ghost text-xs">
                  <Download className="h-3.5 w-3.5" />
                  Backup JSON
                </a>
                <a href="/api/v1/settings/export/csv" className="btn-ghost text-xs">
                  <Download className="h-3.5 w-3.5" />
                  Exportar CSV
                </a>
              </div>

              <button
                type="button"
                disabled={busy}
                onClick={handleCleanupSeed}
                className="flex w-full items-center justify-center gap-2 rounded-xl border border-red-500/35 bg-red-500/10 px-3 py-2 text-xs font-medium text-red-300 transition hover:bg-red-500/20"
              >
                <Trash2 className="h-3.5 w-3.5" />
                Limpar dados fictícios (preserva Pluggy)
              </button>

              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Bancos Pluggy conectados ({items.length})
                </h3>
                {items.map((pi) => (
                  <div key={pi.id} className="flex items-center justify-between rounded-xl border border-border bg-canvas/60 px-3 py-2.5 text-xs">
                    <div>
                      <p className="font-medium text-slate-100">{pi.connector_name}</p>
                      <p className="text-[11px] text-slate-500">
                        {pi.status} · {pi.last_synced_at ? new Date(pi.last_synced_at).toLocaleString('pt-BR') : 'nunca'}
                      </p>
                    </div>
                    <button
                      type="button"
                      onClick={() => handleRemoveItem(pi.item_id)}
                      className="rounded p-1.5 text-slate-500 hover:text-red-400"
                      title="Remover da lista de sync diário"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
                {items.length === 0 && (
                  <p className="text-xs text-slate-500">
                    Nenhum banco salvo ainda. Ao conectar um banco pelo widget, ele aparece aqui automaticamente para o sync diário.
                  </p>
                )}
              </div>

              <div className="space-y-1.5">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Últimos logs de sincronização
                </h3>
                {logs.slice(0, 8).map((l) => (
                  <div key={l.id} className="rounded-lg border border-border bg-canvas/50 px-3 py-2 text-[11px]">
                    <div className="flex justify-between">
                      <span className="font-medium text-slate-200">{l.source} · {l.status}</span>
                      <span className="text-slate-500">+{l.records_imported} / {l.records_skipped} dup</span>
                    </div>
                    {l.error_message && <p className="mt-1 text-red-300">{l.error_message}</p>}
                  </div>
                ))}
              </div>
            </>
          )}

          {tab === 'rules' && (
            <>
              <form onSubmit={handleCreateCategory} className="space-y-2 rounded-xl border border-border bg-canvas/60 p-3">
                <p className="text-xs font-medium text-slate-200">Nova categoria personalizada</p>
                <div className="flex gap-2">
                  <input
                    value={newCatName}
                    onChange={(e) => setNewCatName(e.target.value)}
                    placeholder="Ex: Pets, Viagem..."
                    className="input-field flex-1 text-xs"
                  />
                  <select value={newCatType} onChange={(e) => setNewCatType(e.target.value as typeof newCatType)} className="input-field w-28 text-xs">
                    <option value="expense">Despesa</option>
                    <option value="income">Receita</option>
                    <option value="transfer">Transf.</option>
                  </select>
                  <input type="color" value={newCatColor} onChange={(e) => setNewCatColor(e.target.value)} className="h-9 w-9 cursor-pointer rounded-lg border border-border bg-canvas" />
                </div>
                <button type="submit" className="btn-primary w-full py-1.5 text-xs">Criar categoria</button>
              </form>

              <div className="space-y-2">
                <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                  Regras automáticas ({rules.length})
                </h3>
                {rules.map((r) => (
                  <div key={r.id} className="flex items-center justify-between rounded-xl border border-border bg-canvas/60 px-3 py-2 text-xs">
                    <div>
                      <p className="font-medium text-slate-200">{r.name}</p>
                      <p className="text-[11px] text-slate-500">
                        {r.match_field} {r.match_type} "{r.pattern}" → {r.category_name || r.category_id}
                      </p>
                    </div>
                    <button type="button" onClick={() => handleDeleteRule(r.id)} className="rounded p-1 text-slate-500 hover:text-red-400">
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                ))}
              </div>
            </>
          )}

          {tab === 'ai' && (
            <div className="space-y-3">
              <div className="flex items-center gap-2 rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3 text-xs text-emerald-200">
                <ShieldCheck className="h-4 w-4 shrink-0" />
                <span>Barreira Cópia Limpa ativa: bancos, corretoras, nomes e CPFs nunca saem do servidor.</span>
              </div>

              {aiStatus &&
                Object.values(aiStatus.roles).map((r) => (
                  <div key={r.role} className="rounded-xl border border-border bg-canvas/60 p-3 text-xs">
                    <div className="flex items-center justify-between">
                      <span className="flex items-center gap-1.5 font-semibold capitalize text-violet-300">
                        <Sparkles className="h-3.5 w-3.5" />
                        {r.role}
                      </span>
                      <span className="rounded bg-elevated px-2 py-0.5 text-[10px] text-slate-300">
                        {r.effective_mode}
                      </span>
                    </div>
                    <p className="mt-1 text-[11px] text-slate-400">
                      Provedor: {r.provider} · Modelo: <code className="text-slate-200">{r.model}</code>
                    </p>
                  </div>
                ))}
            </div>
          )}
        </div>
      </div>
    </div>
  );
}
