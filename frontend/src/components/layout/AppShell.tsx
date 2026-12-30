import {
  ArrowLeftRight,
  BarChart3,
  Bell,
  Eye,
  EyeOff,
  Home,
  LogOut,
  PieChart,
  Settings,
  ShieldCheck,
  Sparkles,
  Target,
  TrendingUp,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { useAuth } from '../../contexts/AuthContext';
import { usePrivacy } from '../../contexts/PrivacyContext';
import type { NavPage } from '../../types/api';
import { MonthPicker } from '../common/MonthPicker';

interface AppShellProps {
  activePage: NavPage;
  onNavigate: (page: NavPage) => void;
  month: string;
  onMonthChange: (m: string) => void;
  onOpenAi: () => void;
  onOpenSettings: () => void;
  onOpenNotifications: () => void;
  unreadAlerts: number;
  children: ReactNode;
}

const NAV_ITEMS: { id: NavPage; label: string; shortLabel: string; icon: typeof Home }[] = [
  { id: 'home', label: 'Início', shortLabel: 'Início', icon: Home },
  { id: 'transactions', label: 'Lançamentos', shortLabel: 'Lançam.', icon: ArrowLeftRight },
  { id: 'dashboard', label: 'Painel', shortLabel: 'Painel', icon: BarChart3 },
  { id: 'investments', label: 'Carteira', shortLabel: 'Carteira', icon: TrendingUp },
  { id: 'goals', label: 'Metas', shortLabel: 'Metas', icon: Target },
  { id: 'plan', label: 'Plano', shortLabel: 'Plano', icon: PieChart },
];

export function AppShell({
  activePage,
  onNavigate,
  month,
  onMonthChange,
  onOpenAi,
  onOpenSettings,
  onOpenNotifications,
  unreadAlerts,
  children,
}: AppShellProps) {
  const { user, logout } = useAuth();
  const { blurValues, toggleBlur } = usePrivacy();

  return (
    <div className="min-h-screen bg-canvas text-slate-100 md:flex">
      {/* Desktop Sidebar */}
      <aside className="hidden md:flex md:w-64 md:flex-col md:fixed md:inset-y-0 border-r border-border bg-surface">
        <div className="flex items-center gap-3 border-b border-border px-5 py-5">
          <div className="flex h-9 w-9 items-center justify-center rounded-xl bg-emerald-500/15 ring-1 ring-emerald-500/30">
            <ShieldCheck className="h-5 w-5 text-emerald-400" />
          </div>
          <div>
            <p className="text-sm font-semibold tracking-tight text-white">FinPriv</p>
            <p className="text-[11px] text-emerald-400/90">Cópia Limpa ativa</p>
          </div>
        </div>

        <nav className="flex-1 space-y-1 p-3">
          {NAV_ITEMS.map(({ id, label, icon: Icon }) => {
            const active = activePage === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => onNavigate(id)}
                className={`flex w-full items-center gap-3 rounded-xl px-3.5 py-2.5 text-sm font-medium transition ${
                  active
                    ? 'bg-emerald-500/15 text-emerald-300 ring-1 ring-emerald-500/30'
                    : 'text-slate-400 hover:bg-elevated hover:text-slate-100'
                }`}
              >
                <Icon className="h-4 w-4" />
                {label}
              </button>
            );
          })}

          <div className="pt-4 space-y-2">
            <button
              type="button"
              onClick={onOpenAi}
              className="flex w-full items-center justify-center gap-2 rounded-xl bg-gradient-to-r from-indigo-500/90 to-violet-500/90 px-3.5 py-2.5 text-sm font-medium text-white shadow-lg shadow-indigo-950/50 transition hover:from-indigo-400 hover:to-violet-400"
            >
              <Sparkles className="h-4 w-4" />
              Assistente IA
            </button>
            <button
              type="button"
              onClick={onOpenNotifications}
              className="flex w-full items-center justify-between gap-3 rounded-xl px-3.5 py-2 text-xs font-medium text-slate-400 transition hover:bg-elevated hover:text-slate-100"
            >
              <span className="flex items-center gap-3">
                <Bell className="h-4 w-4" />
                Alertas e Notificações
              </span>
              {unreadAlerts > 0 && (
                <span className="flex h-4 min-w-[16px] items-center justify-center rounded-full bg-emerald-500 px-1 text-[9px] font-bold text-slate-950">
                  {unreadAlerts > 9 ? '9+' : unreadAlerts}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={onOpenSettings}
              className="flex w-full items-center gap-3 rounded-xl px-3.5 py-2 text-xs font-medium text-slate-400 transition hover:bg-elevated hover:text-slate-100"
            >
              <Settings className="h-4 w-4" />
              Configurações e Backup
            </button>
          </div>
        </nav>

        <div className="border-t border-border p-4">
          <div className="flex items-center justify-between gap-2">
            <div className="min-w-0">
              <p className="truncate text-xs font-medium text-slate-200">{user?.full_name}</p>
              <p className="truncate text-[11px] text-slate-500">{user?.email}</p>
            </div>
            <button
              type="button"
              onClick={logout}
              className="rounded-lg p-2 text-slate-400 transition hover:bg-elevated hover:text-red-400"
              title="Sair"
              aria-label="Sair"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </div>
      </aside>

      {/* Main Content Area */}
      <div className="flex flex-1 flex-col md:pl-64">
        {/* Top Header */}
        <header className="sticky top-0 z-30 flex items-center justify-between gap-2 border-b border-border bg-canvas/85 px-4 py-3 backdrop-blur-md md:px-6">
          <div className="flex items-center gap-2.5">
            <div className="flex h-8 w-8 items-center justify-center rounded-lg bg-emerald-500/15 md:hidden">
              <ShieldCheck className="h-4 w-4 text-emerald-400" />
            </div>
            <MonthPicker month={month} onChange={onMonthChange} />
          </div>

          <div className="flex items-center gap-2">
            <button
              type="button"
              onClick={toggleBlur}
              className={`inline-flex items-center gap-1.5 rounded-xl border px-2.5 py-1.5 text-xs font-medium transition ${
                blurValues
                  ? 'border-emerald-500/40 bg-emerald-500/15 text-emerald-300'
                  : 'border-border bg-surface text-slate-300 hover:bg-elevated hover:text-white'
              }`}
              title={blurValues ? 'Mostrar valores' : 'Ocultar valores (Privacidade Visual)'}
              aria-label={blurValues ? 'Mostrar valores' : 'Ocultar valores'}
            >
              {blurValues ? <EyeOff className="h-4 w-4" /> : <Eye className="h-4 w-4" />}
              <span className="hidden sm:inline">{blurValues ? 'Oculto' : 'Valores'}</span>
            </button>

            <button
              type="button"
              onClick={onOpenNotifications}
              className="relative rounded-xl border border-border bg-surface p-1.5 text-slate-300 transition hover:bg-elevated hover:text-white"
              title="Alertas e Notificações"
              aria-label="Alertas e Notificações"
            >
              <Bell className="h-4 w-4" />
              {unreadAlerts > 0 && (
                <span className="absolute -right-1 -top-1 flex h-4 min-w-[16px] items-center justify-center rounded-full bg-emerald-500 px-1 text-[9px] font-bold text-slate-950">
                  {unreadAlerts > 9 ? '9+' : unreadAlerts}
                </span>
              )}
            </button>

            <button
              type="button"
              onClick={onOpenSettings}
              className="rounded-xl border border-border bg-surface p-1.5 text-slate-400 transition hover:bg-elevated hover:text-white"
              title="Configurações"
              aria-label="Configurações"
            >
              <Settings className="h-4 w-4" />
            </button>

            <button
              type="button"
              onClick={onOpenAi}
              className="inline-flex items-center gap-1.5 rounded-xl bg-gradient-to-r from-indigo-500 to-violet-500 px-3 py-1.5 text-xs font-medium text-white transition hover:from-indigo-400 hover:to-violet-400 md:hidden"
              aria-label="Abrir Assistente IA"
            >
              <Sparkles className="h-3.5 w-3.5" />
              IA
            </button>

            <button
              type="button"
              onClick={logout}
              className="rounded-xl border border-border bg-surface p-1.5 text-slate-400 transition hover:bg-elevated hover:text-red-400 md:hidden"
              aria-label="Sair"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </div>
        </header>

        <main className="flex-1 px-4 pb-24 pt-5 md:px-6 md:pb-8">{children}</main>
      </div>

      {/* Mobile Bottom Navigation (6 tabs) */}
      <nav className="safe-bottom fixed inset-x-0 bottom-0 z-30 border-t border-border bg-surface/95 backdrop-blur-md md:hidden">
        <div className="grid grid-cols-6">
          {NAV_ITEMS.map(({ id, shortLabel, icon: Icon }) => {
            const active = activePage === id;
            return (
              <button
                key={id}
                type="button"
                onClick={() => onNavigate(id)}
                className={`flex flex-col items-center gap-1 py-2.5 text-[9.5px] font-medium transition ${
                  active ? 'text-emerald-400' : 'text-slate-400'
                }`}
              >
                <Icon className={`h-4 w-4 ${active ? 'text-emerald-400' : 'text-slate-400'}`} />
                <span>{shortLabel}</span>
              </button>
            );
          })}
        </div>
      </nav>
    </div>
  );
}
