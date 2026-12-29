import {
  ChevronDown,
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  FileCheck2,
  Heart,
  Home,
  LogOut,
  ReceiptText,
  UserRound,
  Users,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { formatMonthLabel, formatMonthShort, shiftMonth } from '../api/client';
import { currentUnit, switchUnit, UNITS } from '../units';

export type NavTab = 'dashboard' | 'config' | 'residents' | 'receipts' | 'logs';

const NAV_ITEMS: { id: NavTab; label: string; short: string; icon: typeof Home }[] = [
  { id: 'dashboard', label: 'Rateio', short: 'Rateio', icon: Home },
  {
    id: 'config',
    label: currentUnit.splitOnly ? 'Contas' : 'Contas & Enel',
    short: 'Contas',
    icon: ReceiptText,
  },
  { id: 'residents', label: 'Moradores', short: 'Moradores', icon: Users },
  { id: 'receipts', label: 'Comprovantes', short: 'Pix', icon: FileCheck2 },
  { id: 'logs', label: 'Histórico', short: 'Histórico', icon: ClipboardList },
];

function UnitSelect({ compact }: { compact?: boolean }) {
  return (
    <div className="relative shrink-0">
      <select
        value={currentUnit.id}
        onChange={(e) => switchUnit(e.target.value)}
        aria-label="Unidade"
        className={`appearance-none rounded-xl border border-line bg-surface pr-8 font-semibold text-ink outline-none focus:border-accent cursor-pointer ${
          compact ? 'h-9 pl-2.5 text-[13px]' : 'h-11 pl-3 text-sm'
        }`}
      >
        {UNITS.map((u) => (
          <option key={u.id} value={u.id}>
            {u.short}
          </option>
        ))}
      </select>
      <ChevronDown className="pointer-events-none absolute right-2.5 top-1/2 h-3.5 w-3.5 -translate-y-1/2 text-muted" />
    </div>
  );
}

function MonthSwitcher({
  month,
  onChange,
  compact,
}: {
  month: string;
  onChange: (m: string) => void;
  compact?: boolean;
}) {
  const btn = `flex items-center justify-center text-muted hover:text-ink cursor-pointer ${
    compact ? 'h-10 w-10' : 'h-11 w-11'
  }`;
  return (
    <div className="flex min-w-0 items-center rounded-xl border border-line bg-surface">
      <button type="button" onClick={() => onChange(shiftMonth(month, -1))} className={btn} aria-label="Mês anterior">
        <ChevronLeft className="h-4 w-4" />
      </button>
      <span
        className={`truncate text-center font-semibold tabular-nums text-ink ${
          compact ? 'min-w-[132px] text-[13px]' : 'min-w-16 text-sm'
        }`}
      >
        {compact ? formatMonthLabel(month) : formatMonthShort(month)}
      </span>
      <button type="button" onClick={() => onChange(shiftMonth(month, 1))} className={btn} aria-label="Próximo mês">
        <ChevronRight className="h-4 w-4" />
      </button>
    </div>
  );
}

export function Layout({
  activeTab,
  onSelectTab,
  selectedMonth,
  onChangeMonth,
  attentionCount,
  username,
  canSwitchUnit,
  onLogout,
  onAccount,
  children,
}: {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  selectedMonth: string;
  onChangeMonth: (month: string) => void;
  attentionCount: number;
  username: string;
  canSwitchUnit: boolean;
  onLogout: () => void;
  onAccount: () => void;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen text-ink pb-[calc(4.75rem+env(safe-area-inset-bottom))] md:pb-0">
      {/* Desktop: barra superior com as abas no lugar da sidebar */}
      <header className="sticky top-0 z-20 hidden h-16 items-center gap-5 border-b border-line bg-canvas/90 px-6 backdrop-blur-md md:flex">
        <div className="flex items-center gap-2.5">
          <span className="flex items-center gap-1.5 text-[17px] font-bold tracking-tight">
            Nexo
            {currentUnit.id === 'apj' && <Heart className="h-4 w-4 fill-accent text-accent" aria-hidden="true" />}
          </span>
          {canSwitchUnit && <UnitSelect compact />}
        </div>
        <nav aria-label="Navegação principal" className="flex min-w-0 flex-1 gap-0.5 overflow-x-auto">
          {NAV_ITEMS.map((item) => {
            const Icon = item.icon;
            const isActive = activeTab === item.id;
            return (
              <button
                key={item.id}
                type="button"
                onClick={() => onSelectTab(item.id)}
                aria-current={isActive ? 'page' : undefined}
                className={`flex h-10 items-center gap-2 whitespace-nowrap rounded-[10px] px-3 text-[13px] font-medium transition-colors cursor-pointer ${
                  isActive ? 'bg-nav-active-bg text-nav-active' : 'text-muted hover:text-ink'
                }`}
              >
                <Icon className="h-4 w-4" />
                {item.label}
                {item.id === 'receipts' && attentionCount > 0 && (
                  <span className="flex h-[18px] min-w-[18px] items-center justify-center rounded-full bg-bad px-1 text-[11px] font-bold text-canvas tabular-nums">
                    {attentionCount}
                  </span>
                )}
              </button>
            );
          })}
        </nav>
        <MonthSwitcher month={selectedMonth} onChange={onChangeMonth} compact />
        <button
          type="button"
          onClick={onAccount}
          title={`Meu login (${username})`}
          aria-label="Meu login"
          className="flex h-10 w-10 items-center justify-center rounded-[10px] text-muted hover:text-ink cursor-pointer"
        >
          <UserRound className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={onLogout}
          title={username}
          className="flex h-10 items-center gap-1.5 rounded-[10px] px-3 text-[13px] text-muted hover:text-ink cursor-pointer"
        >
          <LogOut className="h-4 w-4" />
          Sair
        </button>
      </header>

      {/* Mobile: cabeçalho compacto */}
      <header className="sticky top-0 z-20 flex items-center justify-between gap-2 bg-canvas/90 px-4 pb-3 pt-[max(1rem,env(safe-area-inset-top))] backdrop-blur-md md:hidden">
        {canSwitchUnit && <UnitSelect />}
        <MonthSwitcher month={selectedMonth} onChange={onChangeMonth} />
        <button
          type="button"
          onClick={onAccount}
          className="ml-auto flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-line bg-surface text-muted hover:text-ink cursor-pointer"
          aria-label="Meu login"
        >
          <UserRound className="h-4 w-4" />
        </button>
        <button
          type="button"
          onClick={onLogout}
          className="flex h-11 w-11 shrink-0 items-center justify-center rounded-xl border border-line bg-surface text-muted hover:text-ink cursor-pointer"
          aria-label="Sair"
        >
          <LogOut className="h-4 w-4" />
        </button>
      </header>

      <main className="mx-auto w-full max-w-6xl px-4 pb-6 pt-2 md:px-8 md:py-8">{children}</main>

      {/* Mobile: tab bar inferior (zona do polegar) */}
      <nav
        aria-label="Navegação mobile"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-line bg-canvas/95 px-1 pt-1 pb-[max(0.5rem,env(safe-area-inset-bottom))] backdrop-blur-md md:hidden"
      >
        {NAV_ITEMS.map((item) => {
          const Icon = item.icon;
          const isActive = activeTab === item.id;
          return (
            <button
              key={item.id}
              type="button"
              onClick={() => onSelectTab(item.id)}
              aria-current={isActive ? 'page' : undefined}
              className={`relative flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] cursor-pointer ${
                isActive ? 'font-semibold text-ink' : 'font-medium text-muted'
              }`}
            >
              <Icon className={`h-[22px] w-[22px] ${isActive ? 'text-accent' : ''}`} strokeWidth={1.8} />
              <span className="max-w-full truncate px-0.5">{item.short}</span>
              {item.id === 'receipts' && attentionCount > 0 && (
                <span className="absolute right-[calc(50%-18px)] top-2 h-2 w-2 rounded-full bg-bad" />
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
}
