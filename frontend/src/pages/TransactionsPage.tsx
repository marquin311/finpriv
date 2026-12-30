import {
  AlertCircle,
  CheckCircle2,
  Plus,
  Search,
  Sparkles,
  Upload,
} from 'lucide-react';
import { useCallback, useEffect, useState, type FormEvent } from 'react';
import { api } from '../api/client';
import { Modal } from '../components/common/Modal';
import { MoneyValue } from '../components/common/MoneyValue';
import { OpenFinanceConnect } from '../components/integrations/OpenFinanceConnect';
import type { Account, Category, Transaction, TransactionsListResponse } from '../types/api';

interface TransactionsPageProps {
  month: string;
  initialNeedsReview?: boolean;
}

export function TransactionsPage({ month, initialNeedsReview = false }: TransactionsPageProps) {
  const [data, setData] = useState<TransactionsListResponse | null>(null);
  const [accounts, setAccounts] = useState<Account[]>([]);
  const [categories, setCategories] = useState<Category[]>([]);
  const [search, setSearch] = useState('');
  const [accountId, setAccountId] = useState('');
  const [categoryId, setCategoryId] = useState('');
  const [txType, setTxType] = useState('');
  const [needsReviewOnly, setNeedsReviewOnly] = useState(initialNeedsReview);
  const [allMonths, setAllMonths] = useState(initialNeedsReview);
  const [page, setPage] = useState(1);

  const [newTxOpen, setNewTxOpen] = useState(false);
  const [importOpen, setImportOpen] = useState(false);
  const [ruleModalTx, setRuleModalTx] = useState<Transaction | null>(null);
  const [ruleCategoryId, setRuleCategoryId] = useState('');
  const [rulePattern, setRulePattern] = useState('');
  const [importResult, setImportResult] = useState<string | null>(null);
  const [importAccountId, setImportAccountId] = useState('');
  const [importFile, setImportFile] = useState<File | null>(null);
  const [importFormat, setImportFormat] = useState<'csv' | 'ofx'>('csv');

  const [txForm, setTxForm] = useState({
    account_id: '',
    date: new Date().toISOString().slice(0, 10),
    amount: '',
    type: 'expense',
    description_raw: '',
    counterparty_name: '',
    category_id: '',
  });

  useEffect(() => {
    setNeedsReviewOnly(initialNeedsReview);
    if (initialNeedsReview) {
      setAllMonths(true);
    }
  }, [initialNeedsReview]);

  useEffect(() => {
    api.get<Account[]>('/accounts').then((list) => {
      setAccounts(list);
      if (list.length > 0) {
        setImportAccountId((prev) => prev || String(list[0].id));
        setTxForm((prev) => ({ ...prev, account_id: prev.account_id || String(list[0].id) }));
      }
    });
    api.get<Category[]>('/categories').then(setCategories);
  }, []);

  const loadTransactions = useCallback(async () => {
    const params = new URLSearchParams();
    if (!allMonths) params.set('month', month);
    params.set('page', String(page));
    params.set('page_size', '30');
    if (search.trim()) params.set('search', search.trim());
    if (accountId) params.set('account_id', accountId);
    if (categoryId) params.set('category_id', categoryId);
    if (txType) params.set('type', txType);
    if (needsReviewOnly) params.set('needs_review', 'true');

    const resp = await api.get<TransactionsListResponse>(`/transactions?${params.toString()}`);
    setData(resp);
  }, [month, allMonths, page, search, accountId, categoryId, txType, needsReviewOnly]);

  useEffect(() => {
    loadTransactions();
  }, [loadTransactions]);

  const handleQuickCategory = async (tx: Transaction, newCatId: number) => {
    await api.post(`/transactions/${tx.id}/categorize`, { category_id: newCatId, create_rule: false });
    loadTransactions();
  };

  const handleSaveRule = async (e: FormEvent) => {
    e.preventDefault();
    if (!ruleModalTx || !ruleCategoryId || !rulePattern.trim()) return;
    await api.post(`/transactions/${ruleModalTx.id}/categorize`, {
      category_id: Number(ruleCategoryId),
      create_rule: true,
      rule_name: `Regra: ${rulePattern.slice(0, 28)}`,
      rule_pattern: rulePattern.trim(),
      rule_match_field: 'description',
      rule_match_type: 'contains',
      apply_to_pending: true,
    });
    setRuleModalTx(null);
    loadTransactions();
  };

  const handleCreateTx = async (e: FormEvent) => {
    e.preventDefault();
    await api.post('/transactions', {
      account_id: Number(txForm.account_id),
      date: txForm.date,
      amount: Number(txForm.amount),
      type: txForm.type,
      description_raw: txForm.description_raw,
      counterparty_name: txForm.counterparty_name || null,
      category_id: txForm.category_id ? Number(txForm.category_id) : null,
    });
    setNewTxOpen(false);
    setTxForm((prev) => ({ ...prev, amount: '', description_raw: '', counterparty_name: '' }));
    loadTransactions();
  };

  const handleImport = async (e: FormEvent) => {
    e.preventDefault();
    if (!importFile || !importAccountId) return;
    const fd = new FormData();
    fd.append('account_id', importAccountId);
    fd.append('file', importFile);
    try {
      const resp = await api.post<{ imported: number; skipped: number; total_parsed: number }>(
        `/transactions/import/${importFormat}`,
        fd
      );
      setImportResult(
        `Importação concluída: ${resp.imported} novo(s), ${resp.skipped} duplicado(s) ignorado(s).`
      );
      loadTransactions();
    } catch (err) {
      setImportResult(err instanceof Error ? err.message : 'Falha na importação.');
    }
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-white">Lançamentos</h1>
          <p className="text-xs text-slate-400">
            {data
              ? `${data.total} registro(s) ${allMonths ? '(todos os meses)' : 'no mês'}`
              : 'Carregando...'}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <OpenFinanceConnect
            onConnected={() => {
              loadTransactions();
              api.get<Account[]>('/accounts').then(setAccounts);
            }}
          />
          <button type="button" onClick={() => { setImportResult(null); setImportOpen(true); }} className="btn-ghost text-xs">
            <Upload className="h-3.5 w-3.5" />
            Importar OFX/CSV
          </button>
          <button type="button" onClick={() => setNewTxOpen(true)} className="btn-primary text-xs">
            <Plus className="h-3.5 w-3.5" />
            Novo
          </button>
        </div>
      </div>

      {/* Filters */}
      <div className="card space-y-3 p-3.5">
        <div className="flex flex-wrap gap-2">
          <div className="relative flex-1 min-w-[180px]">
            <Search className="pointer-events-none absolute left-3 top-2.5 h-4 w-4 text-slate-500" />
            <input
              value={search}
              onChange={(e) => { setSearch(e.target.value); setPage(1); }}
              placeholder="Buscar descrição, contraparte ou MCC..."
              className="input-field pl-9"
            />
          </div>

          <button
            type="button"
            onClick={() => {
              const next = !needsReviewOnly;
              setNeedsReviewOnly(next);
              if (next) setAllMonths(true);
              setPage(1);
            }}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
              needsReviewOnly
                ? 'border-amber-500/40 bg-amber-500/15 text-amber-300'
                : 'border-border bg-canvas text-slate-400 hover:text-slate-200'
            }`}
          >
            <AlertCircle className="h-3.5 w-3.5" />
            Pendentes de revisão
          </button>

          <button
            type="button"
            onClick={() => { setAllMonths(!allMonths); setPage(1); }}
            className={`inline-flex items-center gap-1.5 rounded-xl border px-3 py-2 text-xs font-medium transition ${
              allMonths
                ? 'border-cyan-500/40 bg-cyan-500/15 text-cyan-300'
                : 'border-border bg-canvas text-slate-400 hover:text-slate-200'
            }`}
          >
            {allMonths ? 'Todos os períodos' : 'Só este mês'}
          </button>
        </div>

        <div className="grid grid-cols-2 gap-2 sm:grid-cols-3">
          <select value={accountId} onChange={(e) => { setAccountId(e.target.value); setPage(1); }} className="input-field text-xs">
            <option value="">Todas as contas</option>
            {accounts.map((a) => (
              <option key={a.id} value={a.id}>{a.name}</option>
            ))}
          </select>
          <select value={categoryId} onChange={(e) => { setCategoryId(e.target.value); setPage(1); }} className="input-field text-xs">
            <option value="">Todas as categorias</option>
            {categories.map((c) => (
              <option key={c.id} value={c.id}>{c.name}</option>
            ))}
          </select>
          <select value={txType} onChange={(e) => { setTxType(e.target.value); setPage(1); }} className="input-field text-xs col-span-2 sm:col-span-1">
            <option value="">Todos os tipos</option>
            <option value="income">Receitas</option>
            <option value="expense">Despesas</option>
            <option value="transfer">Transferências</option>
          </select>
        </div>
      </div>

      {/* List */}
      <div className="space-y-2">
        {data?.items.map((tx) => (
          <div
            key={tx.id}
            className={`card flex flex-col gap-3 p-3.5 sm:flex-row sm:items-center sm:justify-between ${
              tx.needs_review ? 'border-amber-500/35' : ''
            }`}
          >
            <div className="min-w-0 flex-1">
              <div className="flex flex-wrap items-center gap-2">
                <p className="truncate text-sm font-medium text-slate-100">{tx.description_raw}</p>
                {tx.needs_review ? (
                  <span className="inline-flex items-center gap-1 rounded-md bg-amber-500/15 px-1.5 py-0.5 text-[10px] font-medium text-amber-300">
                    <AlertCircle className="h-3 w-3" /> Revisar
                  </span>
                ) : (
                  <CheckCircle2 className="h-3.5 w-3.5 text-emerald-500/70" />
                )}
              </div>
              <p className="mt-0.5 text-[11px] text-slate-500">
                {new Date(tx.date + 'T12:00:00').toLocaleDateString('pt-BR')} · {tx.account_name}
                {tx.mcc_code ? ` · MCC ${tx.mcc_code}` : ''}
                {tx.categorization_source ? ` · ${tx.categorization_source}` : ''}
              </p>
            </div>

            <div className="flex flex-wrap items-center gap-2 sm:justify-end">
              <select
                value={tx.category_id ?? ''}
                onChange={(e) => {
                  const val = Number(e.target.value);
                  if (val) handleQuickCategory(tx, val);
                }}
                className="rounded-lg border border-border bg-canvas px-2 py-1 text-xs text-slate-200 focus:border-emerald-500 focus:outline-none"
              >
                <option value="">Sem categoria</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>

              <button
                type="button"
                onClick={() => {
                  setRuleModalTx(tx);
                  setRuleCategoryId(String(tx.category_id ?? categories[0]?.id ?? ''));
                  setRulePattern(tx.description_raw.slice(0, 24));
                }}
                className="rounded-lg border border-border bg-elevated/60 px-2 py-1 text-[11px] text-violet-300 transition hover:bg-violet-500/15"
                title="Criar regra automática a partir deste lançamento"
              >
                <Sparkles className="inline h-3 w-3 mr-1" />
                Regra
              </button>

              <div
                className={`min-w-[96px] text-right text-sm font-semibold ${
                  tx.type === 'income' ? 'text-emerald-400' : tx.type === 'transfer' ? 'text-cyan-300' : 'text-slate-100'
                }`}
              >
                <MoneyValue value={tx.amount} showSign={tx.type === 'income'} />
              </div>
            </div>
          </div>
        ))}

        {data && data.items.length === 0 && (
          <div className="card py-10 text-center text-sm text-slate-500">
            Nenhum lançamento encontrado com os filtros atuais.
          </div>
        )}
      </div>

      {/* Pagination */}
      {data && data.pages > 1 && (
        <div className="flex items-center justify-between pt-2 text-xs text-slate-400">
          <button
            type="button"
            disabled={page <= 1}
            onClick={() => setPage((p) => p - 1)}
            className="btn-ghost py-1.5 px-3 text-xs"
          >
            Anterior
          </button>
          <span>Página {data.page} de {data.pages}</span>
          <button
            type="button"
            disabled={page >= data.pages}
            onClick={() => setPage((p) => p + 1)}
            className="btn-ghost py-1.5 px-3 text-xs"
          >
            Próxima
          </button>
        </div>
      )}

      {/* New Transaction Modal */}
      <Modal open={newTxOpen} title="Novo lançamento manual" onClose={() => setNewTxOpen(false)}>
        <form onSubmit={handleCreateTx} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Conta / Cartão</label>
              <select
                required
                value={txForm.account_id}
                onChange={(e) => setTxForm({ ...txForm, account_id: e.target.value })}
                className="input-field"
              >
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Tipo</label>
              <select
                value={txForm.type}
                onChange={(e) => setTxForm({ ...txForm, type: e.target.value })}
                className="input-field"
              >
                <option value="expense">Despesa</option>
                <option value="income">Receita</option>
                <option value="transfer">Transferência</option>
              </select>
            </div>
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Data</label>
              <input
                required
                type="date"
                value={txForm.date}
                onChange={(e) => setTxForm({ ...txForm, date: e.target.value })}
                className="input-field"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Valor (R$)</label>
              <input
                required
                type="number"
                step="0.01"
                value={txForm.amount}
                onChange={(e) => setTxForm({ ...txForm, amount: e.target.value })}
                className="input-field"
              />
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Descrição</label>
            <input
              required
              value={txForm.description_raw}
              onChange={(e) => setTxForm({ ...txForm, description_raw: e.target.value })}
              className="input-field"
              placeholder="Ex: Supermercado, Pix..."
            />
          </div>
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Contraparte (opcional)</label>
              <input
                value={txForm.counterparty_name}
                onChange={(e) => setTxForm({ ...txForm, counterparty_name: e.target.value })}
                className="input-field"
                placeholder="Anonimizada p/ IA"
              />
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Categoria (opcional)</label>
              <select
                value={txForm.category_id}
                onChange={(e) => setTxForm({ ...txForm, category_id: e.target.value })}
                className="input-field"
              >
                <option value="">Categorizar automático</option>
                {categories.map((c) => (
                  <option key={c.id} value={c.id}>{c.name}</option>
                ))}
              </select>
            </div>
          </div>
          <button type="submit" className="btn-primary w-full">Salvar lançamento</button>
        </form>
      </Modal>

      {/* Import OFX/CSV Modal */}
      <Modal open={importOpen} title="Importar extrato OFX ou CSV" onClose={() => setImportOpen(false)}>
        <form onSubmit={handleImport} className="space-y-3">
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="mb-1 block text-xs text-slate-400">Formato</label>
              <select value={importFormat} onChange={(e) => setImportFormat(e.target.value as 'csv' | 'ofx')} className="input-field">
                <option value="csv">CSV (; ou ,)</option>
                <option value="ofx">OFX bancário</option>
              </select>
            </div>
            <div>
              <label className="mb-1 block text-xs text-slate-400">Conta destino</label>
              <select value={importAccountId} onChange={(e) => setImportAccountId(e.target.value)} className="input-field">
                {accounts.map((a) => (
                  <option key={a.id} value={a.id}>{a.name}</option>
                ))}
              </select>
            </div>
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Arquivo</label>
            <input
              type="file"
              accept={importFormat === 'ofx' ? '.ofx,.qfx' : '.csv,.txt'}
              onChange={(e) => setImportFile(e.target.files?.[0] || null)}
              className="input-field text-xs"
              required
            />
          </div>
          {importResult && (
            <div className="rounded-xl border border-emerald-500/30 bg-emerald-500/10 p-3 text-xs text-emerald-200">
              {importResult}
            </div>
          )}
          <button type="submit" className="btn-primary w-full" disabled={!importFile}>
            <Upload className="h-4 w-4" />
            Importar agora
          </button>
        </form>
      </Modal>

      {/* Create Rule Modal */}
      <Modal open={!!ruleModalTx} title="Criar regra automática" onClose={() => setRuleModalTx(null)}>
        <form onSubmit={handleSaveRule} className="space-y-3">
          <p className="text-xs text-slate-400">
            Sempre que uma descrição contiver o texto abaixo, ela será categorizada automaticamente.
          </p>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Se a descrição contiver</label>
            <input
              required
              value={rulePattern}
              onChange={(e) => setRulePattern(e.target.value)}
              className="input-field"
            />
          </div>
          <div>
            <label className="mb-1 block text-xs text-slate-400">Aplicar categoria</label>
            <select
              required
              value={ruleCategoryId}
              onChange={(e) => setRuleCategoryId(e.target.value)}
              className="input-field"
            >
              {categories.map((c) => (
                <option key={c.id} value={c.id}>{c.name}</option>
              ))}
            </select>
          </div>
          <button type="submit" className="btn-primary w-full">
            Categorizar e criar regra
          </button>
        </form>
      </Modal>
    </div>
  );
}
