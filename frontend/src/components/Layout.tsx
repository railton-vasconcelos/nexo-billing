import {
  ChevronLeft,
  ChevronRight,
  ClipboardList,
  FileCheck2,
  Home,
  LogOut,
  ReceiptText,
  Users,
  Zap,
} from 'lucide-react';
import type { ReactNode } from 'react';
import { formatMonthLabel, formatMonthShort, shiftMonth } from '../api/client';
import { currentUnit, switchUnit, UNITS } from '../units';

export type NavTab = 'dashboard' | 'config' | 'residents' | 'receipts' | 'logs';

const NAV_ITEMS: { id: NavTab; label: string; short: string; icon: typeof Home }[] = [
  { id: 'dashboard', label: 'Rateio', short: 'Rateio', icon: Home },
  { id: 'config', label: 'Contas & Enel', short: 'Contas', icon: Zap },
  { id: 'residents', label: 'Moradores', short: 'Moradores', icon: Users },
  { id: 'receipts', label: 'Comprovantes', short: 'Pix', icon: FileCheck2 },
  { id: 'logs', label: 'Histórico', short: 'Histórico', icon: ClipboardList },
];

export function Layout({
  activeTab,
  onSelectTab,
  selectedMonth,
  onChangeMonth,
  attentionCount,
  username,
  onLogout,
  children,
}: {
  activeTab: NavTab;
  onSelectTab: (tab: NavTab) => void;
  selectedMonth: string;
  onChangeMonth: (month: string) => void;
  attentionCount: number;
  username: string;
  onLogout: () => void;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-[#0B0F14] text-[#F1F5F9] pb-[calc(4.5rem+env(safe-area-inset-bottom))] md:pb-0">
      <div className="flex min-h-screen">
        {/* Desktop Left Navigation Rail */}
        <aside className="hidden w-64 shrink-0 border-r border-[#1B2432] bg-[#0F141C] md:sticky md:top-0 md:flex md:h-screen md:flex-col">
          <div className="flex items-center gap-3 border-b border-[#1B2432] px-5 py-5">
            <div className="flex h-10 w-10 items-center justify-center rounded-xl bg-emerald-500/15 text-emerald-400 ring-1 ring-emerald-500/30">
              <ReceiptText className="h-5 w-5" />
            </div>
            <div>
              <div className="text-base font-bold tracking-tight text-white">Nexo</div>
              <div className="text-xs text-[#8496AD]">{currentUnit.name}</div>
            </div>
          </div>

          <nav className="flex-1 space-y-1 p-3.5" aria-label="Navegação principal">
            {NAV_ITEMS.map((item) => {
              const Icon = item.icon;
              const isActive = activeTab === item.id;
              return (
                <button
                  key={item.id}
                  type="button"
                  onClick={() => onSelectTab(item.id)}
                  className={`flex w-full items-center justify-between rounded-xl px-3.5 py-2.5 text-sm font-medium transition-colors cursor-pointer ${
                    isActive
                      ? 'bg-[#192331] text-white ring-1 ring-[#2A394E]'
                      : 'text-[#94A3B8] hover:bg-[#151D29] hover:text-white'
                  }`}
                >
                  <span className="flex items-center gap-3">
                    <Icon className={`h-4 w-4 ${isActive ? 'text-emerald-400' : 'text-[#64748B]'}`} />
                    {item.label}
                  </span>
                  {item.id === 'receipts' && attentionCount > 0 && (
                    <span className="rounded-full bg-rose-500 px-2 py-0.5 text-[11px] font-semibold text-white tabular-nums">
                      {attentionCount}
                    </span>
                  )}
                </button>
              );
            })}
          </nav>

          <div className="border-t border-[#1B2432] p-4">
            <div className="flex items-center justify-between rounded-xl bg-[#141C27] px-3 py-2.5 text-xs">
              <div className="flex items-center gap-2 min-w-0">
                <div className="flex h-7 w-7 shrink-0 items-center justify-center rounded-lg bg-[#1F2B3B] font-semibold text-emerald-400 uppercase">
                  {username.slice(0, 2)}
                </div>
                <span className="truncate font-medium text-[#E2E8F0]">{username}</span>
              </div>
              <button
                type="button"
                onClick={onLogout}
                className="inline-flex items-center gap-1 rounded-lg px-2 py-1 text-[#94A3B8] hover:bg-[#1E293B] hover:text-white cursor-pointer"
                title="Sair"
              >
                <LogOut className="h-3.5 w-3.5" />
                Sair
              </button>
            </div>
          </div>
        </aside>

        {/* Main Column */}
        <div className="flex min-w-0 flex-1 flex-col">
          {/* Top Bar */}
          <header className="sticky top-0 z-20 flex items-center justify-between gap-2 border-b border-[#1B2432] bg-[#0B0F14]/90 px-3 py-2.5 pt-[max(0.625rem,env(safe-area-inset-top))] backdrop-blur-md sm:gap-3 sm:px-6 sm:py-3.5">
            <select
              value={currentUnit.id}
              onChange={(e) => switchUnit(e.target.value)}
              aria-label="Unidade"
              className="h-10 shrink-0 rounded-xl border border-[#222E3E] bg-[#121821] px-2.5 text-sm font-semibold text-white outline-none focus:border-emerald-500 cursor-pointer"
            >
              {UNITS.map((u) => (
                <option key={u.id} value={u.id}>
                  {u.short}
                </option>
              ))}
            </select>

            <div className="flex min-w-0 items-center rounded-xl border border-[#222E3E] bg-[#121821] p-0.5 sm:gap-1 sm:p-1">
              <button
                type="button"
                onClick={() => onChangeMonth(shiftMonth(selectedMonth, -1))}
                className="rounded-lg p-2.5 text-[#94A3B8] hover:bg-[#1B2534] hover:text-white cursor-pointer sm:p-1.5"
                aria-label="Mês anterior"
              >
                <ChevronLeft className="h-4 w-4" />
              </button>
              <span className="min-w-[80px] truncate text-center text-sm font-semibold text-white tabular-nums sm:min-w-[144px] sm:px-2">
                <span className="sm:hidden">{formatMonthShort(selectedMonth)}</span>
                <span className="hidden sm:inline">{formatMonthLabel(selectedMonth)}</span>
              </span>
              <button
                type="button"
                onClick={() => onChangeMonth(shiftMonth(selectedMonth, 1))}
                className="rounded-lg p-2.5 text-[#94A3B8] hover:bg-[#1B2534] hover:text-white cursor-pointer sm:p-1.5"
                aria-label="Próximo mês"
              >
                <ChevronRight className="h-4 w-4" />
              </button>
            </div>

            <button
              type="button"
              onClick={onLogout}
              className="inline-flex h-10 w-10 shrink-0 items-center justify-center rounded-xl border border-[#222E3E] bg-[#121821] text-[#CBD5E1] hover:bg-[#1A2433] md:hidden cursor-pointer"
              aria-label="Sair"
            >
              <LogOut className="h-4 w-4" />
            </button>
          </header>

          <main className="mx-auto w-full max-w-5xl flex-1 px-3.5 py-5 sm:px-6 sm:py-6">{children}</main>
        </div>
      </div>

      {/* Mobile Bottom Navigation */}
      <nav
        aria-label="Navegação mobile"
        className="fixed inset-x-0 bottom-0 z-30 grid grid-cols-5 border-t border-[#1B2432] bg-[#0F141C]/95 pb-[env(safe-area-inset-bottom)] backdrop-blur-md md:hidden"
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
              className={`relative flex min-h-14 flex-col items-center justify-center gap-1 text-[11px] font-medium cursor-pointer ${
                isActive ? 'text-emerald-400' : 'text-[#7B8DA4]'
              }`}
            >
              <Icon className="h-5 w-5" />
              <span className="max-w-full truncate px-0.5">{item.short}</span>
              {item.id === 'receipts' && attentionCount > 0 && (
                <span className="absolute top-1.5 right-3 h-2 w-2 rounded-full bg-rose-500" />
              )}
            </button>
          );
        })}
      </nav>
    </div>
  );
}
