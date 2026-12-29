import { useCallback, useEffect, useRef, useState } from 'react';
import { api, ApiError } from './api/client';
import { AccountSettings } from './components/AccountSettings';
import { Layout, type NavTab } from './components/Layout';
import { CycleConfigPage } from './pages/CycleConfigPage';
import { DashboardPage } from './pages/DashboardPage';
import { LoginPage } from './pages/LoginPage';
import { LogsPage } from './pages/LogsPage';
import { ReceiptsPage } from './pages/ReceiptsPage';
import { ResidentsPage } from './pages/ResidentsPage';
import type { AuthUser, CycleSummary } from './types';
import { currentUnit, switchUnit } from './units';

function defaultBillingMonth(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, '0')}`;
}

export function App() {
  const [user, setUser] = useState<AuthUser | null>(null);
  const [authChecked, setAuthChecked] = useState(false);
  const [activeTab, setActiveTab] = useState<NavTab>('dashboard');
  const [selectedMonth, setSelectedMonth] = useState<string>(defaultBillingMonth);

  const [cycle, setCycle] = useState<CycleSummary | null>(null);
  const [cycleLoading, setCycleLoading] = useState(false);
  const [cycleError, setCycleError] = useState<string | null>(null);

  const accountRef = useRef<HTMLDialogElement>(null);
  const [toast, setToast] = useState<{ msg: string; tone: 'ok' | 'err' } | null>(null);

  const showToast = useCallback((msg: string, tone: 'ok' | 'err' = 'ok') => {
    setToast({ msg, tone });
  }, []);

  useEffect(() => {
    if (!toast) return;
    const t = setTimeout(() => setToast(null), 4000);
    return () => clearTimeout(t);
  }, [toast]);

  useEffect(() => {
    api
      .me()
      .then((u) => (u.locked && u.unit !== currentUnit.id ? switchUnit(u.unit) : setUser(u)))
      .catch(() => setUser(null))
      .finally(() => setAuthChecked(true));
  }, []);

  const loadCycle = useCallback(async () => {
    if (!user) return;
    setCycleLoading(true);
    setCycleError(null);
    try {
      const data = await api.getCycle(selectedMonth);
      setCycle(data);
    } catch (err) {
      if (err instanceof ApiError && err.status === 401) {
        setUser(null);
        return;
      }
      setCycleError(err instanceof ApiError ? err.message : 'Erro ao carregar competência.');
    } finally {
      setCycleLoading(false);
    }
  }, [user, selectedMonth]);

  useEffect(() => {
    void loadCycle();
  }, [loadCycle]);

  // Cada aba começa do topo, e não na rolagem da anterior.
  useEffect(() => {
    window.scrollTo(0, 0);
  }, [activeTab]);

  async function handleLogout() {
    try {
      await api.logout();
    } finally {
      setUser(null);
      setCycle(null);
    }
  }

  if (!authChecked) {
    return (
      <div className="flex min-h-screen items-center justify-center bg-canvas text-sm text-muted">
        Carregando painel Nexo...
      </div>
    );
  }

  if (!user) {
    // Cada login abre direto no seu apartamento.
    return (
      <LoginPage onSuccess={(u) => (u.unit !== currentUnit.id ? switchUnit(u.unit) : setUser(u))} />
    );
  }

  return (
    <>
      <Layout
        activeTab={activeTab}
        onSelectTab={setActiveTab}
        selectedMonth={selectedMonth}
        onChangeMonth={setSelectedMonth}
        attentionCount={cycle?.stats.attention_count ?? 0}
        username={user.username}
        canSwitchUnit={!user.locked}
        onLogout={handleLogout}
        onAccount={() => accountRef.current?.showModal()}
      >
        {activeTab === 'dashboard' && (
          <DashboardPage
            cycle={cycle}
            loading={cycleLoading}
            error={cycleError}
            onReload={loadCycle}
            onNavigateResidents={() => setActiveTab('residents')}
            onNavigateConfig={() => setActiveTab('config')}
            onToast={showToast}
          />
        )}
        {activeTab === 'config' && (
          <CycleConfigPage
            cycle={cycle}
            loading={cycleLoading}
            error={cycleError}
            onReload={loadCycle}
            onToast={showToast}
          />
        )}
        {activeTab === 'residents' && (
          <ResidentsPage onChanged={loadCycle} onToast={showToast} />
        )}
        {activeTab === 'receipts' && (
          <ReceiptsPage cycle={cycle} onReviewed={loadCycle} onToast={showToast} />
        )}
        {activeTab === 'logs' && <LogsPage />}
      </Layout>

      <dialog
        ref={accountRef}
        aria-label="Meu login"
        onClick={(e) => e.target === e.currentTarget && e.currentTarget.close()}
        className="m-auto w-[min(92vw,26rem)] rounded-[18px] bg-transparent p-0 text-ink backdrop:bg-black/60"
      >
        <AccountSettings user={user} onUpdated={setUser} onToast={showToast} />
        <form method="dialog">
          <button className="mt-2 min-h-11 w-full rounded-[14px] bg-raised text-sm font-semibold cursor-pointer">Fechar</button>
        </form>
      </dialog>

      {toast && (
        <div
          role="status"
          className={`fixed inset-x-4 bottom-[calc(5rem+env(safe-area-inset-bottom))] z-50 rounded-2xl sm:left-auto sm:max-w-sm border px-4 py-3 text-xs font-medium shadow-xl shadow-black/40 md:bottom-5 ${
            toast.tone === 'ok'
              ? 'border-ok/35 bg-surface text-ok'
              : 'border-bad/40 bg-surface text-bad'
          }`}
        >
          {toast.msg}
        </div>
      )}
    </>
  );
}
export default App;
