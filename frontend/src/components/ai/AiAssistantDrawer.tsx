import {
  Brain,
  Check,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Copy,
  Loader2,
  PieChart,
  Plus,
  Send,
  ShieldCheck,
  Sparkles,
  Target,
  Trash2,
  User as UserIcon,
  X,
} from 'lucide-react';
import { useCallback, useEffect, useRef, useState, type FormEvent } from 'react';
import { api } from '../../api/client';
import type { AiContext, AiMemoryItem, AiMessage, ProposedAction } from '../../types/api';
import { MarkdownMessage } from './MarkdownMessage';

interface AiAssistantDrawerProps {
  open: boolean;
  month: string;
  initialPrompt?: string | null;
  context?: AiContext;
  onPromptConsumed?: () => void;
  onDataChanged?: () => void;
  onClose: () => void;
}

const PROMPTS_BY_CONTEXT: Record<AiContext, string[]> = {
  general: [
    'Onde gastei fora do padrão este mês?',
    'Como está minha saúde financeira?',
    'Quero comprar uma moto de R$ 12.000',
    'Monte meu plano de orçamento mensal',
  ],
  goals: [
    'Quero uma moto de R$ 12.000',
    'Quero um carro até R$ 50.000',
    'Quero financiar um apartamento de R$ 250.000',
    'Como acelerar minha reserva de emergência?',
  ],
  plan: [
    'Monte meu plano de orçamento mensal',
    'Onde posso cortar R$ 400 por mês?',
    'Como equilibrar renda fixa e gastos variáveis?',
  ],
  investments: [
    'Como está minha alocação de investimentos?',
    'Vale quitar dívidas antes de investir?',
    'Onde reforçar minha carteira pelo meu perfil?',
  ],
};

export function AiAssistantDrawer({
  open,
  month,
  initialPrompt,
  context = 'general',
  onPromptConsumed,
  onDataChanged,
  onClose,
}: AiAssistantDrawerProps) {
  const [tab, setTab] = useState<'chat' | 'memory'>('chat');
  const [messages, setMessages] = useState<AiMessage[]>([]);
  const [memories, setMemories] = useState<AiMemoryItem[]>([]);
  const [input, setInput] = useState('');
  const [sending, setSending] = useState(false);
  const [expandedDiag, setExpandedDiag] = useState<number | null>(null);
  const [copiedIdx, setCopiedIdx] = useState<number | null>(null);
  const [appliedActions, setAppliedActions] = useState<Record<string, string>>({});
  const [applyingId, setApplyingId] = useState<string | null>(null);

  const [newFactKey, setNewFactKey] = useState('');
  const [newFactContent, setNewFactContent] = useState('');
  const [newFactCategory, setNewFactCategory] = useState<AiMemoryItem['category']>('preference');

  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    api.get<AiMessage[]>('/ai/history').then(setMessages).catch(() => undefined);
    api.get<AiMemoryItem[]>('/ai/memory').then(setMemories).catch(() => undefined);
  }, [open]);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, sending]);

  const sendMessage = useCallback(
    async (text: string) => {
      const trimmed = text.trim();
      if (!trimmed || sending) return;
      setTab('chat');
      setSending(true);
      setInput('');
      setMessages((prev) => [...prev, { role: 'user', content: trimmed, clean_copy_verified: true }]);

      try {
        const resp = await api.post<{
          reply: string;
          investigator_summary: string;
          provider_used: string;
          clean_copy_verified: boolean;
          memories_updated: number;
          proposed_actions?: ProposedAction[];
        }>('/ai/chat', { message: trimmed, month, context });

        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: resp.reply,
            investigator_summary: resp.investigator_summary,
            provider_used: resp.provider_used,
            clean_copy_verified: resp.clean_copy_verified,
            proposed_actions: resp.proposed_actions || [],
          },
        ]);
        if (resp.memories_updated > 0) {
          api.get<AiMemoryItem[]>('/ai/memory').then(setMemories).catch(() => undefined);
        }
      } catch (err) {
        setMessages((prev) => [
          ...prev,
          {
            role: 'assistant',
            content: `Não foi possível consultar a IA agora: ${err instanceof Error ? err.message : 'erro inesperado'}.`,
          },
        ]);
      } finally {
        setSending(false);
      }
    },
    [context, month, sending]
  );

  // Auto-send prompt when opened from Goals / Plan / Investments shortcut
  useEffect(() => {
    if (open && initialPrompt && !sending) {
      onPromptConsumed?.();
      sendMessage(initialPrompt);
    }
  }, [open, initialPrompt, sending, onPromptConsumed, sendMessage]);

  if (!open) return null;

  const handleApplyAction = async (action: ProposedAction) => {
    setApplyingId(action.id);
    try {
      const res = await api.post<{ ok: boolean; message: string }>('/ai/actions/apply', {
        action_type: action.action_type,
        payload: action.payload,
      });
      setAppliedActions((prev) => ({ ...prev, [action.id]: res.message || 'Adicionado!' }));
      onDataChanged?.();
    } catch (err) {
      setAppliedActions((prev) => ({
        ...prev,
        [action.id]: `Erro: ${err instanceof Error ? err.message : 'falha ao aplicar'}`,
      }));
    } finally {
      setApplyingId(null);
    }
  };

  const handleCopy = (text: string, idx: number) => {
    navigator.clipboard?.writeText(text).catch(() => undefined);
    setCopiedIdx(idx);
    setTimeout(() => setCopiedIdx(null), 1500);
  };

  const handleSubmit = (e: FormEvent) => {
    e.preventDefault();
    sendMessage(input);
  };

  const handleClearHistory = async () => {
    await api.del('/ai/history');
    setMessages([]);
    setAppliedActions({});
  };

  const handleAddMemory = async (e: FormEvent) => {
    e.preventDefault();
    if (!newFactKey.trim() || !newFactContent.trim()) return;
    await api.post('/ai/memory', {
      fact_key: newFactKey.trim().toLowerCase().replace(/\s+/g, '_'),
      content: newFactContent.trim(),
      category: newFactCategory,
    });
    setNewFactKey('');
    setNewFactContent('');
    const list = await api.get<AiMemoryItem[]>('/ai/memory');
    setMemories(list);
  };

  const handleDeleteMemory = async (id: number) => {
    await api.del(`/ai/memory/${id}`);
    setMemories((prev) => prev.filter((m) => m.id !== id));
  };

  const quickPrompts = PROMPTS_BY_CONTEXT[context] || PROMPTS_BY_CONTEXT.general;

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/65 backdrop-blur-sm">
      <div className="flex h-full w-full flex-col border-l border-border bg-surface shadow-2xl sm:max-w-xl">
        {/* Header */}
        <div className="flex items-center justify-between border-b border-border bg-canvas/50 px-4 py-3.5">
          <div className="flex items-center gap-3">
            <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-gradient-to-br from-indigo-500/30 to-violet-500/30 ring-1 ring-violet-500/45 shadow-lg shadow-violet-950/50">
              <Sparkles className="h-4 w-4 text-violet-200" />
            </div>
            <div>
              <h2 className="text-sm font-semibold text-white">Assistente IA Financeiro</h2>
              <div className="flex items-center gap-1.5 text-[11px] text-emerald-400">
                <ShieldCheck className="h-3 w-3" />
                <span>Modo Cópia Limpa ativo (zero PII)</span>
              </div>
            </div>
          </div>
          <button
            type="button"
            onClick={onClose}
            className="rounded-lg p-1.5 text-slate-400 transition hover:bg-elevated hover:text-white"
            aria-label="Fechar Assistente IA"
          >
            <X className="h-5 w-5" />
          </button>
        </div>

        {/* Tabs */}
        <div className="flex items-center gap-2 border-b border-border px-4 py-2">
          <button
            type="button"
            onClick={() => setTab('chat')}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              tab === 'chat'
                ? 'bg-violet-500/20 text-violet-200 ring-1 ring-violet-500/35'
                : 'text-slate-400 hover:bg-elevated hover:text-slate-200'
            }`}
          >
            <Sparkles className="h-3.5 w-3.5" />
            Chat ({messages.length})
          </button>
          <button
            type="button"
            onClick={() => setTab('memory')}
            className={`flex items-center gap-1.5 rounded-lg px-3 py-1.5 text-xs font-medium transition ${
              tab === 'memory'
                ? 'bg-indigo-500/20 text-indigo-200 ring-1 ring-indigo-500/35'
                : 'text-slate-400 hover:bg-elevated hover:text-slate-200'
            }`}
          >
            <Brain className="h-3.5 w-3.5" />
            Memória ({memories.length})
          </button>
          {tab === 'chat' && messages.length > 0 && (
            <button
              type="button"
              onClick={handleClearHistory}
              className="ml-auto rounded-lg px-2 py-1 text-[11px] text-slate-500 transition hover:bg-elevated hover:text-red-400"
            >
              Limpar
            </button>
          )}
        </div>

        {tab === 'chat' ? (
          <>
            {/* Message feed */}
            <div className="flex-1 space-y-4 overflow-y-auto px-4 py-4">
              {messages.length === 0 && (
                <div className="rounded-2xl border border-violet-500/25 bg-gradient-to-br from-violet-500/10 via-indigo-500/5 to-transparent p-5 text-center">
                  <div className="mx-auto mb-3 flex h-11 w-11 items-center justify-center rounded-2xl bg-violet-500/20 ring-1 ring-violet-500/35">
                    <Sparkles className="h-5 w-5 text-violet-300" />
                  </div>
                  <p className="text-sm font-semibold text-white">
                    Converse sobre suas metas, plano ou carteira
                  </p>
                  <p className="mt-1.5 text-xs leading-relaxed text-slate-400">
                    Experimente dizer <span className="text-emerald-300">"Quero uma moto de R$ 12.000"</span> ou{' '}
                    <span className="text-violet-300">"Monte meu orçamento mensal"</span> — eu simulo com seus dados anonimizados e gero o card para adicionar em 1 clique.
                  </p>
                </div>
              )}

              {messages.map((m, idx) => (
                <div
                  key={idx}
                  className={`flex gap-2.5 ${m.role === 'user' ? 'justify-end' : 'justify-start'}`}
                >
                  {m.role === 'assistant' && (
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-gradient-to-br from-indigo-500/25 to-violet-500/25 ring-1 ring-violet-500/35">
                      <Sparkles className="h-3.5 w-3.5 text-violet-300" />
                    </div>
                  )}

                  <div className={`max-w-[88%] space-y-2 ${m.role === 'user' ? 'items-end' : 'items-start'}`}>
                    <div
                      className={`rounded-2xl px-4 py-3 ${
                        m.role === 'user'
                          ? 'bg-emerald-500/18 text-sm text-emerald-50 ring-1 ring-emerald-500/35'
                          : 'border border-border bg-elevated/75 text-slate-100 shadow-sm'
                      }`}
                    >
                      {m.role === 'assistant' ? (
                        <MarkdownMessage content={m.content} />
                      ) : (
                        <p className="text-[13.5px] leading-relaxed">{m.content}</p>
                      )}
                    </div>

                    {/* Action Cards (Goals / Budgets) */}
                    {m.role === 'assistant' && m.proposed_actions && m.proposed_actions.length > 0 && (
                      <div className="space-y-2">
                        {m.proposed_actions.map((action) => {
                          const doneMsg = appliedActions[action.id];
                          const isGoal = action.action_type === 'create_goal';
                          return (
                            <div
                              key={action.id}
                              className="rounded-xl border border-emerald-500/35 bg-gradient-to-r from-emerald-500/10 to-cyan-500/5 p-3"
                            >
                              <div className="flex items-start justify-between gap-3">
                                <div className="flex items-start gap-2.5">
                                  <div className="mt-0.5 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-emerald-500/20 text-emerald-300">
                                    {isGoal ? <Target className="h-4 w-4" /> : <PieChart className="h-4 w-4" />}
                                  </div>
                                  <div>
                                    <p className="text-xs font-semibold text-white">{action.title}</p>
                                    <p className="mt-0.5 text-[11px] leading-relaxed text-slate-300">
                                      {action.description}
                                    </p>
                                  </div>
                                </div>
                              </div>
                              <div className="mt-2.5 flex justify-end">
                                {doneMsg ? (
                                  <span className="inline-flex items-center gap-1 rounded-lg bg-emerald-500/20 px-2.5 py-1 text-[11px] font-medium text-emerald-300">
                                    <CheckCircle2 className="h-3.5 w-3.5" />
                                    {doneMsg}
                                  </span>
                                ) : (
                                  <button
                                    type="button"
                                    disabled={applyingId === action.id}
                                    onClick={() => handleApplyAction(action)}
                                    className="btn-primary py-1.5 px-3 text-xs"
                                  >
                                    {applyingId === action.id ? (
                                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                    ) : (
                                      <Plus className="h-3.5 w-3.5" />
                                    )}
                                    {isGoal ? 'Adicionar às Metas' : 'Aplicar ao Plano'}
                                  </button>
                                )}
                              </div>
                            </div>
                          );
                        })}
                      </div>
                    )}

                    {/* Assistant message footer actions */}
                    {m.role === 'assistant' && (
                      <div className="flex flex-wrap items-center gap-3 px-1">
                        {m.investigator_summary && (
                          <button
                            type="button"
                            onClick={() => setExpandedDiag(expandedDiag === idx ? null : idx)}
                            className="inline-flex items-center gap-1 text-[11px] text-violet-400 transition hover:text-violet-300"
                          >
                            {expandedDiag === idx ? (
                              <ChevronUp className="h-3 w-3" />
                            ) : (
                              <ChevronDown className="h-3 w-3" />
                            )}
                            Diagnóstico técnico
                          </button>
                        )}
                        <button
                          type="button"
                          onClick={() => handleCopy(m.content, idx)}
                          className="inline-flex items-center gap-1 text-[11px] text-slate-500 transition hover:text-slate-300"
                        >
                          {copiedIdx === idx ? (
                            <>
                              <Check className="h-3 w-3 text-emerald-400" /> Copiado
                            </>
                          ) : (
                            <>
                              <Copy className="h-3 w-3" /> Copiar
                            </>
                          )}
                        </button>
                      </div>
                    )}

                    {m.role === 'assistant' && expandedDiag === idx && m.investigator_summary && (
                      <div className="rounded-xl border border-violet-500/25 bg-canvas p-3 text-[11.5px] leading-relaxed text-slate-300 whitespace-pre-wrap">
                        {m.investigator_summary}
                        {m.provider_used && (
                          <p className="mt-2 border-t border-border pt-1.5 text-[10px] text-slate-500">
                            Pipeline: {m.provider_used}
                          </p>
                        )}
                      </div>
                    )}
                  </div>

                  {m.role === 'user' && (
                    <div className="mt-1 flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-emerald-500/20 ring-1 ring-emerald-500/35">
                      <UserIcon className="h-3.5 w-3.5 text-emerald-300" />
                    </div>
                  )}
                </div>
              ))}

              {sending && (
                <div className="flex items-center gap-2.5 rounded-2xl border border-violet-500/25 bg-violet-500/5 px-3.5 py-2.5 text-xs text-violet-200">
                  <Loader2 className="h-4 w-4 animate-spin text-violet-400" />
                  <span>Investigando Cópia Limpa → Redigindo plano → Atualizando memória...</span>
                </div>
              )}

              <div ref={bottomRef} />
            </div>

            {/* Always-accessible quick chips + Input */}
            <div className="border-t border-border bg-canvas/50 p-3 space-y-2.5">
              <div className="flex gap-1.5 overflow-x-auto pb-0.5">
                {quickPrompts.map((q) => (
                  <button
                    key={q}
                    type="button"
                    disabled={sending}
                    onClick={() => sendMessage(q)}
                    className="shrink-0 rounded-full border border-border bg-elevated/60 px-3 py-1 text-[11px] text-slate-300 transition hover:border-violet-500/40 hover:bg-violet-500/15 hover:text-white disabled:opacity-50"
                  >
                    {q}
                  </button>
                ))}
              </div>
              <form onSubmit={handleSubmit} className="flex gap-2">
                <input
                  value={input}
                  onChange={(e) => setInput(e.target.value)}
                  placeholder="Ex: Quero uma moto de 12000 ou monte meu plano..."
                  className="input-field flex-1"
                  disabled={sending}
                />
                <button
                  type="submit"
                  disabled={sending || !input.trim()}
                  className="btn-ai px-3.5"
                  aria-label="Enviar"
                >
                  <Send className="h-4 w-4" />
                </button>
              </form>
            </div>
          </>
        ) : (
          <div className="flex-1 overflow-y-auto p-4 space-y-4">
            <form onSubmit={handleAddMemory} className="space-y-2 rounded-xl border border-border bg-canvas p-3">
              <p className="text-xs font-medium text-slate-300">Adicionar memória (sem PII)</p>
              <div className="grid grid-cols-2 gap-2">
                <input
                  value={newFactKey}
                  onChange={(e) => setNewFactKey(e.target.value)}
                  placeholder="chave (ex: teto_lazer)"
                  className="input-field text-xs"
                />
                <select
                  value={newFactCategory}
                  onChange={(e) => setNewFactCategory(e.target.value as AiMemoryItem['category'])}
                  className="input-field text-xs"
                >
                  <option value="preference">Preferência</option>
                  <option value="goal">Meta</option>
                  <option value="debt_strategy">Estratégia de Dívida</option>
                  <option value="budget_rule">Regra de Orçamento</option>
                  <option value="general">Geral</option>
                </select>
              </div>
              <input
                value={newFactContent}
                onChange={(e) => setNewFactContent(e.target.value)}
                placeholder="Ex: Quero gastar no máximo R$ 800 em alimentação"
                className="input-field text-xs"
              />
              <button type="submit" className="btn-ai w-full py-1.5 text-xs">
                <Plus className="h-3.5 w-3.5" />
                Salvar memória
              </button>
            </form>

            <div className="space-y-2">
              {memories.map((mem) => (
                <div
                  key={mem.id}
                  className="flex items-start justify-between gap-3 rounded-xl border border-border bg-elevated/40 p-3"
                >
                  <div>
                    <span className="inline-block rounded-md bg-indigo-500/15 px-2 py-0.5 text-[10px] font-medium text-indigo-300">
                      {mem.category} · {mem.fact_key}
                    </span>
                    <p className="mt-1.5 text-xs text-slate-200">{mem.content}</p>
                  </div>
                  <button
                    type="button"
                    onClick={() => handleDeleteMemory(mem.id)}
                    className="rounded-lg p-1 text-slate-500 transition hover:bg-elevated hover:text-red-400"
                    aria-label="Excluir memória"
                  >
                    <Trash2 className="h-3.5 w-3.5" />
                  </button>
                </div>
              ))}
              {memories.length === 0 && (
                <p className="py-6 text-center text-xs text-slate-500">
                  Nenhuma memória salva ainda.
                </p>
              )}
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
