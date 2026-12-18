import {
  Check,
  MessageSquare,
  Send,
  Users,
} from 'lucide-react';
import { useMemo, useState } from 'react';
import { api, ApiError, formatBRL, formatDateBR, formatMonthLabel } from '../api/client';
import { EmptyState, ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import type { Charge, CycleSummary } from '../types';
import { currentUnit } from '../units';

export function DashboardPage({
  cycle,
  loading,
  error,
  onReload,
  onNavigateResidents,
  onNavigateConfig,
  onToast,
}: {
  cycle: CycleSummary | null;
  loading: boolean;
  error: string | null;
  onReload: () => Promise<void>;
  onNavigateResidents: () => void;
  onNavigateConfig: () => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}) {
  const [busyChargeId, setBusyChargeId] = useState<number | null>(null);
  const [dispatching, setDispatching] = useState<'summary' | 'reminders' | null>(null);
  const [filterType, setFilterType] = useState<'all' | 'pending' | 'paid'>('all');

  const residentRows = useMemo(() => {
    if (!cycle) return [];
    const map = new Map<
      number,
      { residentId: number; name: string; phone: string; dia5?: Charge; energia?: Charge }
    >();
    for (const c of cycle.charges) {
      const existing = map.get(c.resident_id) ?? {
        residentId: c.resident_id,
        name: c.resident_name,
        phone: c.resident_phone,
      };
      if (c.charge_type === 'dia_5') existing.dia5 = c;
      else existing.energia = c;
      map.set(c.resident_id, existing);
    }
    const rows = Array.from(map.values()).sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'));
    if (filterType === 'pending') {
      return rows.filter(
        (r) =>
          (r.dia5 && r.dia5.status !== 'pago') || (r.energia && r.energia.status !== 'pago'),
      );
    }
    if (filterType === 'paid') {
      return rows.filter(
        (r) =>
          (!r.dia5 || r.dia5.status === 'pago') && (!r.energia || r.energia.status === 'pago'),
      );
    }
    return rows;
  }, [cycle, filterType]);

  async function toggleChargeOk(charge: Charge) {
    setBusyChargeId(charge.id);
    const nextStatus = charge.status === 'pago' ? 'pendente' : 'pago';
    try {
      await api.updateChargeStatus(charge.id, nextStatus);
      await onReload();
      onToast(
        nextStatus === 'pago'
          ? `${charge.resident_name} marcado como OK.`
          : `${charge.resident_name} voltou para pendente.`,
      );
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao atualizar status.', 'err');
    } finally {
      setBusyChargeId(null);
    }
  }

  async function handleSendSummary() {
    if (!cycle) return;
    if (
      !window.confirm(
        `Enviar o resumo da competência ${cycle.billing_month} no grupo WhatsApp configurado agora?`,
      )
    ) {
      return;
    }
    setDispatching('summary');
    try {
      const res = await api.triggerGroupSummary(cycle.billing_month);
      if (res.status === 'sent') {
        onToast('Resumo enviado no grupo WhatsApp.');
      } else {
        onToast(res.error || res.reason || `Retorno: ${res.status}`, 'err');
      }
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Falha ao disparar resumo.', 'err');
    } finally {
      setDispatching(null);
    }
  }

  async function handleSendReminders() {
    if (
      !window.confirm(
        'Cobrar no privado todas as parcelas pendentes dentro da janela? Quem já recebeu hoje recebe de novo.',
      )
    ) {
      return;
    }
    setDispatching('reminders');
    try {
      const res = await api.triggerPrivateReminders();
      onToast(
        `Disparo concluído: ${res.sent} enviada(s), ${res.skipped} ignorada(s), ${res.failed} falha(s).`,
        res.failed > 0 ? 'err' : 'ok',
      );
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Falha ao disparar cobranças.', 'err');
    } finally {
      setDispatching(null);
    }
  }

  if (loading && !cycle) return <LoadingSkeleton rows={5} />;
  if (error && !cycle) return <ErrorBanner message={error} onRetry={onReload} />;
  if (!cycle) return null;

  const expectedNum = Number(cycle.stats.total_expected) || 0;
  const paidNum = Number(cycle.stats.total_paid) || 0;
  const pct = expectedNum > 0 ? Math.min(100, Math.round((paidNum / expectedNum) * 100)) : 0;

  return (
    <div className="space-y-6 sm:space-y-8">
      {error && <ErrorBanner message={error} onRetry={onReload} />}

      {/* Header & Primary WhatsApp Actions */}
      <div className="flex flex-col gap-4 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">
            {formatMonthLabel(cycle.billing_month)}
          </h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Referente a {formatMonthLabel(cycle.reference_month)} · {cycle.active_residents_count}{' '}
            morador(es) ativo(s)
          </p>
        </div>

        <div className="grid grid-cols-2 gap-2 sm:flex sm:flex-wrap">
          <button
            type="button"
            disabled={dispatching !== null}
            onClick={handleSendSummary}
            className={`${currentUnit.splitOnly ? 'col-span-2 ' : ''}inline-flex min-h-11 items-center justify-center gap-1.5 rounded-xl border border-[#263244] bg-[#141C27] px-3.5 py-2 text-sm font-medium sm:min-h-0 sm:text-xs text-[#E2E8F0] hover:bg-[#1B2635] disabled:opacity-50 transition-colors cursor-pointer`}
          >
            <MessageSquare className="h-3.5 w-3.5 text-emerald-400" />
            {dispatching === 'summary' ? 'Enviando...' : 'Resumo no grupo'}
          </button>
          {!currentUnit.splitOnly && (<button
            type="button"
            disabled={dispatching !== null}
            onClick={handleSendReminders}
            className="inline-flex min-h-11 items-center justify-center gap-1.5 whitespace-nowrap rounded-xl bg-emerald-600 px-2.5 py-2 text-sm font-semibold sm:min-h-0 sm:px-3.5 sm:text-xs text-white hover:bg-emerald-500 disabled:opacity-50 transition-colors cursor-pointer"
          >
            <Send className="h-3.5 w-3.5" />
            {dispatching === 'reminders' ? 'Disparando...' : 'Cobrar pendentes'}
          </button>)}
        </div>
      </div>

      <section className="rounded-2xl border border-[#1F2937] bg-[#121821] p-5 sm:p-6">
        <div className="text-xs text-[#94A3B8]">Recebido neste mês</div>
        <div className="mt-1 flex flex-wrap items-baseline gap-x-3">
          <span className="text-3xl font-bold tracking-tight text-white tabular-nums">
            {formatBRL(cycle.stats.total_paid)}
          </span>
          <span className="text-sm text-[#8496AD] tabular-nums">
            de {formatBRL(cycle.stats.total_expected)} · falta {formatBRL(cycle.stats.total_pending)}
          </span>
        </div>
        <div className="mt-4 h-1.5 w-full overflow-hidden rounded-full bg-[#1C2533]">
          <div className="h-full rounded-full bg-emerald-500" style={{ width: `${pct}%` }} />
        </div>
        <button
          type="button"
          onClick={onNavigateConfig}
          className="mt-4 text-xs font-medium text-emerald-400 hover:text-emerald-300 cursor-pointer"
        >
          Ver detalhes das contas
        </button>
      </section>

      {/* Main Resident Ledger */}
      {cycle.active_residents_count === 0 ? (
        <EmptyState
          icon={<Users className="h-5 w-5" />}
          title="Nenhum morador ativo cadastrado"
          description="Cadastre os moradores do Nexo com o número de WhatsApp para calcular o rateio automaticamente."
          action={
            <button
              type="button"
              onClick={onNavigateResidents}
              className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 cursor-pointer"
            >
              Cadastrar moradores
            </button>
          }
        />
      ) : (
        <section className="space-y-3">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="text-base font-semibold text-white">Situação por morador</h2>
              <p className="text-xs text-[#8496AD]">Toque num valor para marcar ou desfazer o pagamento.</p>
            </div>
            <div className="flex w-full items-center gap-1 rounded-xl border border-[#1F2937] bg-[#121821] p-1 text-xs sm:w-auto">
              {(
                [
                  ['all', `Todos (${cycle.active_residents_count})`],
                  ['pending', 'Pendentes'],
                  ['paid', 'Em dia'],
                ] as const
              ).map(([val, label]) => (
                <button
                  key={val}
                  type="button"
                  onClick={() => setFilterType(val)}
                  className={`min-h-9 flex-1 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer sm:flex-none ${
                    filterType === val
                      ? 'bg-[#202C3D] text-white'
                      : 'text-[#8496AD] hover:text-white'
                  }`}
                >
                  {label}
                </button>
              ))}
            </div>
          </div>

          {residentRows.length === 0 ? (
            <div className="rounded-2xl border border-[#1F2937] bg-[#121821] px-6 py-10 text-center text-sm text-[#94A3B8]">
              Nenhum morador encontrado neste filtro.
            </div>
          ) : (
            <div className="rounded-2xl border border-[#1F2937] bg-[#121821] divide-y divide-[#1F2937]">
              <div className="grid grid-cols-2 gap-3 px-4 py-3 text-xs text-[#8496AD] sm:grid-cols-[1fr_11rem_11rem]">
                <span className="hidden sm:block">Morador</span>
                <span className="tabular-nums">
                  Dia {currentUnit.dueDay} · {cycle.stats.day5_paid_count}/{cycle.stats.day5_total_count} pagos
                </span>
                <span className="tabular-nums">
                  {cycle.energy_amount === null
                    ? 'Energia · aguardando fatura'
                    : `Energia · ${cycle.stats.energy_paid_count}/${cycle.stats.energy_total_count} pagos`}
                </span>
              </div>
              {residentRows.map((row) => (
                <div
                  key={row.residentId}
                  className="grid grid-cols-2 items-center gap-3 px-4 py-3 sm:grid-cols-[1fr_11rem_11rem]"
                >
                  <div className="col-span-2 truncate text-sm font-medium text-white sm:col-span-1" title={row.phone}>
                    {row.name}
                  </div>
                  {[row.dia5, row.energia].map((charge, i) =>
                    charge ? (
                      <ChargeButton
                        key={charge.id}
                        label={i === 0 ? `Dia ${currentUnit.dueDay}` : 'Energia'}
                        charge={charge}
                        busy={busyChargeId === charge.id}
                        onToggle={() => toggleChargeOk(charge)}
                      />
                    ) : (
                      <span key={i} className="text-xs text-[#64748B]">
                        —
                      </span>
                    ),
                  )}
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

function ChargeButton({
  label,
  charge,
  busy,
  onToggle,
}: {
  label: string;
  charge: Charge;
  busy: boolean;
  onToggle: () => void;
}) {
  const isPaid = charge.status === 'pago';
  const note =
    charge.status === 'divergente' ? 'Divergente' : charge.status === 'em_analise' ? 'Em análise' : null;
  const action = isPaid ? 'desfazer pagamento' : 'marcar como pago';
  return (
    <button
      type="button"
      disabled={busy}
      onClick={onToggle}
      title={`${isPaid ? 'Desfazer' : 'Marcar como pago'} · vence ${formatDateBR(charge.due_date)}`}
      aria-label={`${label} de ${charge.resident_name}, ${formatBRL(charge.total_amount)}: ${action}`}
      className={`flex min-h-12 w-full flex-wrap items-center justify-between gap-x-2 rounded-lg border px-2.5 py-2 text-sm sm:min-h-0 tabular-nums sm:px-3 transition-colors disabled:opacity-50 cursor-pointer ${
        isPaid
          ? 'border-transparent bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20'
          : note
            ? 'border-amber-500/40 text-amber-300 hover:bg-amber-500/10'
            : 'border-[#263244] text-[#E2E8F0] hover:border-emerald-500/60'
      }`}
    >
      <span>{formatBRL(charge.total_amount)}</span>
      <span className="flex items-center gap-1 whitespace-nowrap text-xs">
        {isPaid ? (
          <>
            <Check className="h-3.5 w-3.5" /> Pago
          </>
        ) : (
          (note ?? <span className="text-[#8496AD]">Em aberto</span>)
        )}
      </span>
    </button>
  );
}
