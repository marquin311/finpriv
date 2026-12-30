import { Loader2 } from 'lucide-react';
import { useCallback, useEffect, useState } from 'react';
import { api, currentMonthISO } from './api/client';
import { AiAssistantDrawer } from './components/ai/AiAssistantDrawer';
import { AppShell } from './components/layout/AppShell';
import { NotificationsDrawer } from './components/notifications/NotificationsDrawer';
import { InstallPromptBanner } from './components/pwa/InstallPromptBanner';
import { SettingsDrawer } from './components/settings/SettingsDrawer';
import { AuthProvider, useAuth } from './contexts/AuthContext';
import { PrivacyProvider } from './contexts/PrivacyContext';
import { DashboardPage } from './pages/DashboardPage';
import { GoalsPage } from './pages/GoalsPage';
import { HomePage } from './pages/HomePage';
import { InvestmentsPage } from './pages/InvestmentsPage';
import { LoginPage } from './pages/LoginPage';
import { PlanPage } from './pages/PlanPage';
import { TransactionsPage } from './pages/TransactionsPage';
import type { AiContext, AlertsListResponse, NavPage } from './types/api';

const VALID_TABS: NavPage[] = ['home', 'transactions', 'dashboard', 'investments', 'goals', 'plan'];

function readTabFromUrl(): NavPage {
  try {
    const t = new URLSearchParams(window.location.search).get('tab');
    if (t && VALID_TABS.includes(t as NavPage)) return t as NavPage;
  } catch {
    /* ignore */
  }
  return 'home';
}

function MainApp() {
  const { user, loading } = useAuth();
  const [activePage, setActivePage] = useState<NavPage>(() => readTabFromUrl());
  const [month, setMonth] = useState(currentMonthISO());
  const [aiOpen, setAiOpen] = useState(false);
  const [aiContext, setAiContext] = useState<AiContext>('general');
  const [aiInitialPrompt, setAiInitialPrompt] = useState<string | null>(null);
  const [settingsOpen, setSettingsOpen] = useState(false);
  const [notificationsOpen, setNotificationsOpen] = useState(false);
  const [unreadAlerts, setUnreadAlerts] = useState(0);
  const [txReviewFilter, setTxReviewFilter] = useState(false);
  const [refreshKey, setRefreshKey] = useState(0);

  useEffect(() => {
    const onPop = () => setActivePage(readTabFromUrl());
    window.addEventListener('popstate', onPop);
    return () => window.removeEventListener('popstate', onPop);
  }, []);

  useEffect(() => {
    if (!user) return;
    api
      .get<AlertsListResponse>('/notifications/alerts')
      .then((res) => setUnreadAlerts(res.unread_count))
      .catch(() => undefined);
  }, [user, refreshKey]);

  const openAi = useCallback((prompt?: string, context?: AiContext) => {
    setAiContext(context || 'general');
    setAiInitialPrompt(prompt || null);
    setAiOpen(true);
  }, []);

  if (loading) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-emerald-400">
        <Loader2 className="h-7 w-7 animate-spin" />
      </div>
    );
  }

  if (!user) {
    return <LoginPage />;
  }

  const handleNavigate = (page: NavPage, opts?: { needsReview?: boolean }) => {
    setTxReviewFilter(Boolean(opts?.needsReview));
    setActivePage(page);
  };

  return (
    <>
      <AppShell
        activePage={activePage}
        onNavigate={handleNavigate}
        month={month}
        onMonthChange={setMonth}
        onOpenAi={() => openAi(undefined, activePage === 'goals' || activePage === 'plan' || activePage === 'investments' ? activePage : 'general')}
        onOpenSettings={() => setSettingsOpen(true)}
        onOpenNotifications={() => setNotificationsOpen(true)}
        unreadAlerts={unreadAlerts}
      >
        {activePage === 'home' && (
          <HomePage
            key={`home-${refreshKey}`}
            month={month}
            onNavigate={handleNavigate}
            onOpenAi={() => openAi(undefined, 'general')}
            onAskAi={(prompt) => openAi(prompt, 'general')}
          />
        )}
        {activePage === 'transactions' && (
          <TransactionsPage key={`tx-${refreshKey}`} month={month} initialNeedsReview={txReviewFilter} />
        )}
        {activePage === 'dashboard' && <DashboardPage key={`dash-${refreshKey}`} month={month} />}
        {activePage === 'investments' && (
          <InvestmentsPage
            key={`inv-${refreshKey}`}
            month={month}
            onAskAi={(prompt) => openAi(prompt, 'investments')}
          />
        )}
        {activePage === 'goals' && (
          <GoalsPage
            key={`goals-${refreshKey}`}
            month={month}
            onAskAi={(prompt) => openAi(prompt, 'goals')}
          />
        )}
        {activePage === 'plan' && (
          <PlanPage
            key={`plan-${refreshKey}`}
            month={month}
            onAskAi={(prompt) => openAi(prompt, 'plan')}
          />
        )}
      </AppShell>

      <AiAssistantDrawer
        open={aiOpen}
        month={month}
        context={aiContext}
        initialPrompt={aiInitialPrompt}
        onPromptConsumed={() => setAiInitialPrompt(null)}
        onDataChanged={() => setRefreshKey((k) => k + 1)}
        onClose={() => setAiOpen(false)}
      />
      <SettingsDrawer
        open={settingsOpen}
        onClose={() => setSettingsOpen(false)}
        onDataChanged={() => setRefreshKey((k) => k + 1)}
      />
      <NotificationsDrawer
        open={notificationsOpen}
        month={month}
        onClose={() => setNotificationsOpen(false)}
        onNavigate={(page) => handleNavigate(page)}
        onUnreadChange={setUnreadAlerts}
      />
      <InstallPromptBanner />
    </>
  );
}

export default function App() {
  return (
    <PrivacyProvider>
      <AuthProvider>
        <MainApp />
      </AuthProvider>
    </PrivacyProvider>
  );
}
