import { Bell, BellOff, CheckCheck, RefreshCw, Send, ShieldCheck, X } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api } from '../../api/client';
import type { AlertLogItem, AlertsListResponse, NavPage, NotificationPreferences } from '../../types/api';

interface NotificationsDrawerProps {
  open: boolean;
  month: string;
  onClose: () => void;
  onNavigate: (page: NavPage) => void;
  onUnreadChange: (count: number) => void;
}

function urlBase64ToUint8Array(base64String: string): Uint8Array {
  const padding = '='.repeat((4 - (base64String.length % 4)) % 4);
  const base64 = (base64String + padding).replace(/-/g, '+').replace(/_/g, '/');
  const rawData = window.atob(base64);
  const outputArray = new Uint8Array(rawData.length);
  for (let i = 0; i < rawData.length; ++i) {
    outputArray[i] = rawData.charCodeAt(i);
  }
  return outputArray;
}

function isIosNonStandalone(): boolean {
  const ua = window.navigator.userAgent;
  const isIos = /iPad|iPhone|iPod/.test(ua);
  const standalone =
    window.matchMedia('(display-mode: standalone)').matches ||
    (window.navigator as unknown as { standalone?: boolean }).standalone === true;
  return isIos && !standalone;
}

export function NotificationsDrawer({
  open,
  month,
  onClose,
  onNavigate,
  onUnreadChange,
}: NotificationsDrawerProps) {
  const [prefs, setPrefs] = useState<NotificationPreferences | null>(null);
  const [alerts, setAlerts] = useState<AlertLogItem[]>([]);
  const [unread, setUnread] = useState(0);
  const [subscribedLocal, setSubscribedLocal] = useState(false);
  const [busy, setBusy] = useState(false);
  const [feedback, setFeedback] = useState<string | null>(null);

  const pushSupported =
    typeof window !== 'undefined' &&
    'serviceWorker' in navigator &&
    'PushManager' in window &&
    'Notification' in window;

  const load = useCallback(async () => {
    try {
      const [p, a] = await Promise.all([
        api.get<NotificationPreferences>('/notifications/preferences'),
        api.get<AlertsListResponse>('/notifications/alerts'),
      ]);
      setPrefs(p);
      setAlerts(a.items);
      setUnread(a.unread_count);
      onUnreadChange(a.unread_count);
    } catch {
      /* ignore */
    }
    if (pushSupported) {
      try {
        const reg = await navigator.serviceWorker.ready;
        const sub = await reg.pushManager.getSubscription();
        setSubscribedLocal(Boolean(sub));
      } catch {
        setSubscribedLocal(false);
      }
    }
  }, [onUnreadChange, pushSupported]);

  useEffect(() => {
    if (open) {
      setFeedback(null);
      load();
    }
  }, [open, load]);

  if (!open) return null;

  const handleEnablePush = async () => {
    if (!pushSupported) {
      setFeedback('Este navegador não suporta notificações Web Push.');
      return;
    }
    setBusy(true);
    setFeedback(null);
    try {
      const perm = await Notification.requestPermission();
      if (perm !== 'granted') {
        setFeedback('Permissão de notificações negada no navegador.');
        return;
      }
      const keyResp = await api.get<{ configured: boolean; public_key: string }>(
        '/notifications/vapid-public-key'
      );
      if (!keyResp.configured || !keyResp.public_key) {
        setFeedback('Chaves VAPID ainda não configuradas no servidor (ver DEPLOY_NUVEM.md).');
        return;
      }
      const reg = await navigator.serviceWorker.ready;
      const appServerKey = urlBase64ToUint8Array(keyResp.public_key);
      const sub = await reg.pushManager.subscribe({
        userVisibleOnly: true,
        applicationServerKey: appServerKey.buffer as ArrayBuffer,
      });
      const json = sub.toJSON();
      await api.post('/notifications/subscribe', {
        endpoint: json.endpoint,
        p256dh: json.keys?.p256dh,
        auth: json.keys?.auth,
        device_label: navigator.userAgent.includes('Mobile') ? 'Celular' : 'PC',
      });
      setSubscribedLocal(true);
      setFeedback('Notificações ativadas neste dispositivo!');
      load();
    } catch (err) {
      setFeedback(err instanceof Error ? err.message : 'Erro ao ativar notificações.');
    } finally {
      setBusy(false);
    }
  };

  const handleDisablePush = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      if (pushSupported) {
        const reg = await navigator.serviceWorker.ready;
        const sub = await reg.pushManager.getSubscription();
        if (sub) {
          const ep = sub.endpoint;
          await sub.unsubscribe();
          await api.del(`/notifications/subscribe?endpoint=${encodeURIComponent(ep)}`);
        }
      }
      setSubscribedLocal(false);
      setFeedback('Notificações desativadas neste dispositivo.');
      load();
    } finally {
      setBusy(false);
    }
  };

  const handleTestPush = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.post<{ sent: number; push_configured: boolean }>('/notifications/test');
      if (!res.push_configured) {
        setFeedback('Chaves VAPID não configuradas no servidor.');
      } else if (res.sent === 0) {
        setFeedback('Nenhum dispositivo ativo. Clique em "Ativar neste dispositivo" primeiro.');
      } else {
        setFeedback(`Notificação de teste enviada para ${res.sent} dispositivo(s)!`);
      }
    } finally {
      setBusy(false);
    }
  };

  const handleEvaluate = async () => {
    setBusy(true);
    setFeedback(null);
    try {
      const res = await api.post<{ created: number; push_sent: number }>(
        `/notifications/evaluate?month=${month}`
      );
      setFeedback(
        res.created > 0
          ? `${res.created} novo(s) alerta(s) encontrado(s) (${res.push_sent} push enviado(s)).`
          : 'Tudo em dia! Nenhum alerta novo no momento.'
      );
      load();
    } finally {
      setBusy(false);
    }
  };

  const handleTogglePref = async (key: keyof NotificationPreferences, value: boolean | number) => {
    const updated = await api.put<NotificationPreferences>('/notifications/preferences', {
      [key]: value,
    });
    setPrefs(updated);
  };

  const handleMarkAllRead = async () => {
    await api.post('/notifications/alerts/read', {});
    load();
  };

  const handleAlertClick = async (a: AlertLogItem) => {
    if (!a.is_read) {
      await api.post('/notifications/alerts/read', { alert_id: a.id });
    }
    const allowed: NavPage[] = ['home', 'transactions', 'dashboard', 'investments', 'goals', 'plan'];
    if (allowed.includes(a.target_page as NavPage)) {
      onNavigate(a.target_page as NavPage);
    }
    onClose();
    load();
  };

  return (
    <div className="fixed inset-0 z-50 flex justify-end bg-black/60 backdrop-blur-sm">
      <div className="flex h-full w-full flex-col border-l border-border bg-surface shadow-2xl sm:max-w-md">
        <div className="flex items-center justify-between border-b border-border px-4 py-3.5">
          <div className="flex items-center gap-2">
            <Bell className="h-4 w-4 text-emerald-400" />
            <div>
              <h2 className="text-sm font-semibold text-white">Alertas e Notificações</h2>
              <p className="text-[11px] text-slate-400">
                {unread > 0 ? `${unread} não lido(s)` : 'Tudo lido'} · {prefs?.active_devices_count ?? 0} dispositivo(s)
              </p>
            </div>
          </div>
          <button type="button" onClick={onClose} className="rounded-lg p-1.5 text-slate-400 hover:bg-elevated hover:text-white">
            <X className="h-5 w-5" />
          </button>
        </div>

        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {isIosNonStandalone() && (
            <div className="rounded-xl border border-amber-500/35 bg-amber-500/10 p-3 text-xs text-amber-200">
              No iPhone, adicione o FinPriv à Tela de Início (<strong>Safari → Compartilhar → Adicionar à Tela de Início</strong>) para liberar notificações push.
            </div>
          )}

          {feedback && (
            <div className="rounded-xl border border-emerald-500/35 bg-emerald-500/10 p-3 text-xs text-emerald-200">
              {feedback}
            </div>
          )}

          {/* Device Push Controls */}
          <div className="rounded-xl border border-border bg-canvas/60 p-3.5 space-y-3">
            <div className="flex items-center gap-2 text-xs text-emerald-300">
              <ShieldCheck className="h-4 w-4 shrink-0" />
              <span>Alertas discretos: sem nomes reais, CPFs ou bancos.</span>
            </div>
            <div className="flex flex-wrap gap-2">
              {subscribedLocal ? (
                <button type="button" disabled={busy} onClick={handleDisablePush} className="btn-ghost text-xs flex-1">
                  <BellOff className="h-3.5 w-3.5" />
                  Desativar aqui
                </button>
              ) : (
                <button type="button" disabled={busy} onClick={handleEnablePush} className="btn-primary text-xs flex-1">
                  <Bell className="h-3.5 w-3.5" />
                  Ativar neste dispositivo
                </button>
              )}
              <button type="button" disabled={busy} onClick={handleTestPush} className="btn-ghost text-xs">
                <Send className="h-3.5 w-3.5" />
                Testar
              </button>
              <button type="button" disabled={busy} onClick={handleEvaluate} className="btn-ghost text-xs" title="Verificar novos alertas agora">
                <RefreshCw className={`h-3.5 w-3.5 ${busy ? 'animate-spin' : ''}`} />
              </button>
            </div>
          </div>

          {/* Preferences */}
          {prefs && (
            <div className="rounded-xl border border-border bg-canvas/50 p-3.5 space-y-2.5 text-xs">
              <p className="font-semibold text-slate-200">Preferências de alerta</p>
              {[
                { key: 'show_amounts' as const, label: 'Mostrar valores (R$) nas notificações' },
                { key: 'budget_warn_80' as const, label: 'Aviso quando orçamento atingir 80%' },
                { key: 'budget_over_100' as const, label: 'Alerta quando orçamento passar de 100%' },
                { key: 'pending_review_alert' as const, label: 'Lembrete de lançamentos pendentes' },
              ].map((item) => (
                <label key={item.key} className="flex items-center justify-between gap-2 text-slate-300 cursor-pointer">
                  <span>{item.label}</span>
                  <input
                    type="checkbox"
                    checked={Boolean(prefs[item.key])}
                    onChange={(e) => handleTogglePref(item.key, e.target.checked)}
                    className="h-4 w-4 rounded border-border bg-canvas accent-emerald-500"
                  />
                </label>
              ))}
              <div className="flex items-center justify-between gap-2 pt-1 text-slate-300">
                <span>Avisar vencimento da fatura</span>
                <select
                  value={prefs.bill_due_days_before}
                  onChange={(e) => handleTogglePref('bill_due_days_before', Number(e.target.value))}
                  className="rounded-lg border border-border bg-canvas px-2 py-1 text-xs text-white"
                >
                  <option value={1}>1 dia antes</option>
                  <option value={2}>2 dias antes</option>
                  <option value={3}>3 dias antes</option>
                  <option value={5}>5 dias antes</option>
                  <option value={7}>7 dias antes</option>
                </select>
              </div>
            </div>
          )}

          {/* Alert Feed */}
          <div className="space-y-2">
            <div className="flex items-center justify-between">
              <h3 className="text-xs font-semibold uppercase tracking-wider text-slate-400">
                Alertas recentes
              </h3>
              {unread > 0 && (
                <button
                  type="button"
                  onClick={handleMarkAllRead}
                  className="inline-flex items-center gap-1 text-[11px] text-emerald-400 hover:text-emerald-300"
                >
                  <CheckCheck className="h-3.5 w-3.5" />
                  Marcar todas como lidas
                </button>
              )}
            </div>

            {alerts.length === 0 ? (
              <p className="py-6 text-center text-xs text-slate-500">
                Nenhum alerta registrado ainda. Clique no ícone de atualizar para verificar agora.
              </p>
            ) : (
              alerts.map((a) => {
                const borderStyle =
                  a.severity === 'danger'
                    ? 'border-red-500/35 bg-red-500/5'
                    : a.severity === 'warning'
                    ? 'border-amber-500/35 bg-amber-500/5'
                    : a.severity === 'success'
                    ? 'border-emerald-500/35 bg-emerald-500/5'
                    : 'border-border bg-canvas/60';
                return (
                  <button
                    key={a.id}
                    type="button"
                    onClick={() => handleAlertClick(a)}
                    className={`w-full rounded-xl border p-3 text-left transition hover:brightness-110 ${borderStyle}`}
                  >
                    <div className="flex items-start justify-between gap-2">
                      <p className="text-xs font-semibold text-white">{a.title}</p>
                      {!a.is_read && <span className="mt-1 h-2 w-2 shrink-0 rounded-full bg-emerald-400" />}
                    </div>
                    <p className="mt-1 text-[11px] text-slate-300">{a.body}</p>
                    <p className="mt-1.5 text-[10px] text-slate-500">
                      {new Date(a.created_at).toLocaleString('pt-BR')}
                      {a.push_sent ? ' · Push enviado' : ''}
                    </p>
                  </button>
                );
              })
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
