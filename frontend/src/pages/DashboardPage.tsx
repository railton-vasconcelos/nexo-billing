import { Check, ChevronRight, Heart, MessageSquare, Send, Sparkles, Users } from 'lucide-react';
import { useMemo, useState } from 'react';
import { api, ApiError, formatBRL, formatDateBR, formatMonthLabel } from '../api/client';
import { EmptyState, ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import type { Charge, ChargeStatus, CycleSummary } from '../types';
import { currentUnit } from '../units';

const SPLIT = currentUnit.splitOnly;
/** Toques delicados (corações, brilhos) só no Apartamento J. */
const CUTE = currentUnit.id === 'apj';

/** Um botão de status na lista: no AP132 cada parcela tem o seu; no APJ as parcelas
 * da moradora viram um só (soma dos valores, status do conjunto). */
type Slot = { label: string; charges: Charge[]; amount: number; status: ChargeStatus; dueDate: string };

function combine(label: string, charges: Charge[]): Slot {
  const statuses = charges.map((c) => c.status);
  const status: ChargeStatus = statuses.every((s) => s === 'pago')
    ? 'pago'
    : statuses.includes('divergente')
      ? 'divergente'
      : statuses.includes('em_analise')
        ? 'em_analise'
        : 'pendente';
  return {
    label,
    charges,
    amount: charges.reduce((a, c) => a + (Number(c.total_amount) || 0), 0),
    status,
    dueDate: charges.map((c) => c.due_date).sort().pop() ?? '',
  };
}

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
  const [busyKey, setBusyKey] = useState<string | null>(null);
  const [dispatching, setDispatching] = useState<'summary' | 'reminders' | null>(null);
  const [filterType, setFilterType] = useState<'all' | 'pending' | 'paid'>('all');

  const allRows = useMemo(() => {
    if (!cycle) return [];
    const map = new Map<number, { residentId: number; name: string; phone: string; dia5?: Charge; energia?: Charge }>();
    for (const c of cycle.charges) {
      const row = map.get(c.resident_id) ?? { residentId: c.resident_id, name: c.resident_name, phone: c.resident_phone };
      if (c.charge_type === 'dia_5') row.dia5 = c;
      else row.energia = c;
      map.set(c.resident_id, row);
    }
    return Array.from(map.values())
      .sort((a, b) => a.name.localeCompare(b.name, 'pt-BR'))
      .map((r) => {
        const slots: (Slot | null)[] = SPLIT
          ? [combine(`Dia ${currentUnit.dueDay}`, [r.dia5, r.energia].filter((c): c is Charge => !!c))]
          : [r.dia5 ? combine(`Dia ${currentUnit.dueDay}`, [r.dia5]) : null, r.energia ? combine('Energia', [r.energia]) : null];
        return { ...r, slots, done: slots.every((s) => !s || s.status === 'pago') };
      });
  }, [cycle]);

  const rows = allRows.filter((r) => filterType === 'all' || (filterType === 'paid' ? r.done : !r.done));

  async function toggleSlot(name: string, slot: Slot, key: string) {
    setBusyKey(key);
    const next: ChargeStatus = slot.status === 'pago' ? 'pendente' : 'pago';
    try {
      for (const c of slot.charges) {
        if (c.status !== next) await api.updateChargeStatus(c.id, next);
      }
      await onReload();
      onToast(next === 'pago' ? `${name} marcado como OK.` : `${name} voltou para pendente.`);
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao atualizar status.', 'err');
    } finally {
      setBusyKey(null);
    }
  }

  async function handleSendSummary() {
    if (!cycle) return;
    if (!window.confirm(`Enviar o resumo da competência ${cycle.billing_month} no grupo WhatsApp configurado agora?`)) {
      return;
    }
    setDispatching('summary');
    try {
      const res = await api.triggerGroupSummary(cycle.billing_month);
      if (res.status === 'sent') onToast('Resumo enviado no grupo WhatsApp.');
      else onToast(res.error || res.reason || `Retorno: ${res.status}`, 'err');
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Falha ao disparar resumo.', 'err');
    } finally {
      setDispatching(null);
    }
  }

  async function handleSendReminders() {
    if (!window.confirm('Cobrar no privado todas as parcelas pendentes dentro da janela? Quem já recebeu hoje recebe de novo.')) {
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
  const n = cycle.active_residents_count;
  const paidResidents = allRows.filter((r) => r.done).length;

  const kpis = SPLIT
    ? [
        { label: `Dia ${currentUnit.dueDay}`, value: `${paidResidents}/${allRows.length} pagas` },
        { label: 'Por moradora', value: allRows[0]?.slots[0] ? formatBRL(allRows[0].slots[0].amount) : '—' },
      ]
    : [
        {
          label: `Dia ${currentUnit.dueDay}`,
          value: `${cycle.stats.day5_paid_count}/${cycle.stats.day5_total_count} pagos`,
        },
        {
          label: 'Energia',
          value:
            cycle.energy_amount === null
              ? 'aguardando fatura'
              : `${cycle.stats.energy_paid_count}/${cycle.stats.energy_total_count} pagos`,
        },
      ];

  return (
    <div className="flex flex-col gap-6 md:flex-row md:items-start md:gap-8">
      {/* Coluna de resumo (no desktop fica à esquerda) */}
      <div className="flex flex-col gap-4 md:sticky md:top-24 md:w-[360px] md:shrink-0">
        {error && <ErrorBanner message={error} onRetry={onReload} />}
        <div>
          {CUTE && (
            <p className="mb-1 flex items-center gap-1.5 text-[13px] font-medium text-accent">
              <Sparkles className="h-3.5 w-3.5" aria-hidden="true" />
              Oi, meninas!
            </p>
          )}
          <h1 className="text-[22px] font-semibold tracking-tight">{formatMonthLabel(cycle.billing_month)}</h1>
          <p className="mt-1 text-[13px] text-muted">
            Referente a {formatMonthLabel(cycle.reference_month)} · {n}{' '}
            {SPLIT ? 'moradora(s) ativa(s)' : 'morador(es) ativo(s)'}
          </p>
        </div>

        <section className="rounded-[18px] border border-line bg-surface p-5">
          <div className="text-[13px] text-muted">Recebido neste mês</div>
          <div className="mt-1.5 text-[38px] font-semibold leading-tight tracking-[-0.035em] tabular-nums">
            {formatBRL(cycle.stats.total_paid)}
          </div>
          <div className="mt-1.5 text-sm text-muted tabular-nums">
            de {formatBRL(cycle.stats.total_expected)} · falta{' '}
            <span className="font-semibold text-ink">{formatBRL(cycle.stats.total_pending)}</span>
          </div>
          <div className="mt-4 flex items-center gap-3">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-track">
              <div className="h-full rounded-full transition-[width]" style={{ width: `${pct}%`, background: 'var(--t-progress)' }} />
            </div>
            <span className="text-[13px] font-semibold tabular-nums">{pct}%</span>
          </div>
          {CUTE && pct === 100 && (
            <p className="mt-3 flex items-center gap-1.5 text-[13px] font-semibold text-accent">
              <Heart className="h-4 w-4 fill-accent" aria-hidden="true" />
              Tudo pago este mês. Obrigada, meninas!
            </p>
          )}
          <div className="mt-4 grid grid-cols-2 border-t border-line">
            {kpis.map((k) => (
              <div key={k.label} className="pt-3">
                <div className="text-xs text-muted">{k.label}</div>
                <div className="mt-0.5 text-[15px] font-semibold tabular-nums">{k.value}</div>
              </div>
            ))}
          </div>
          <button
            type="button"
            onClick={onNavigateConfig}
            className="mt-3 inline-flex min-h-11 items-center gap-1 text-[13px] font-semibold text-accent hover:opacity-80 cursor-pointer"
          >
            Ver detalhes das contas
            <ChevronRight className="h-3.5 w-3.5" />
          </button>
        </section>

        <div className="grid grid-cols-2 gap-2.5">
          <button
            type="button"
            disabled={dispatching !== null}
            onClick={handleSendSummary}
            className={`${SPLIT ? 'col-span-2 ' : ''}flex min-h-12 items-center justify-center gap-2 rounded-[14px] border border-line bg-surface text-sm font-semibold hover:bg-raised disabled:opacity-50 cursor-pointer`}
          >
            <MessageSquare className="h-4 w-4" />
            {dispatching === 'summary' ? 'Enviando...' : 'Resumo no grupo'}
          </button>
          {!SPLIT && (
            <button
              type="button"
              disabled={dispatching !== null}
              onClick={handleSendReminders}
              className="flex min-h-12 items-center justify-center gap-2 whitespace-nowrap rounded-[14px] bg-primary text-sm font-semibold text-on-primary hover:opacity-90 disabled:opacity-50 cursor-pointer"
            >
              <Send className="h-4 w-4" />
              {dispatching === 'reminders' ? 'Disparando...' : 'Cobrar pendentes'}
            </button>
          )}
        </div>
      </div>

      {/* Lista de moradores */}
      {n === 0 ? (
        <div className="min-w-0 flex-1">
          <EmptyState
            icon={<Users className="h-5 w-5" />}
            title="Nenhum morador ativo cadastrado"
            description="Cadastre os moradores do Nexo com o número de WhatsApp para calcular o rateio automaticamente."
            action={
              <button
                type="button"
                onClick={onNavigateResidents}
                className="rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-on-primary hover:opacity-90 cursor-pointer"
              >
                Cadastrar moradores
              </button>
            }
          />
        </div>
      ) : (
        <section className="flex min-w-0 flex-1 flex-col gap-3">
          <div>
            <h2 className="text-base font-semibold">{SPLIT ? 'Situação por moradora' : 'Situação por morador'}</h2>
            <p className="mt-0.5 text-[13px] text-muted">Toque num valor para marcar ou desfazer o pagamento.</p>
          </div>

          <div role="group" aria-label="Filtro" className="grid grid-cols-3 gap-1 rounded-[14px] bg-raised p-1">
            {(
              [
                ['all', `Todos (${n})`],
                ['pending', 'Pendentes'],
                ['paid', 'Em dia'],
              ] as const
            ).map(([val, label]) => (
              <button
                key={val}
                type="button"
                onClick={() => setFilterType(val)}
                aria-pressed={filterType === val}
                className={`min-h-11 rounded-[10px] text-[13px] font-semibold transition-colors cursor-pointer ${
                  filterType === val ? 'bg-surface text-ink shadow-sm shadow-black/30' : 'text-muted hover:text-ink'
                }`}
              >
                {label}
              </button>
            ))}
          </div>

          {rows.length === 0 ? (
            <div className="rounded-[18px] border border-line bg-surface px-6 py-10 text-center text-sm text-muted">
              Nenhum morador encontrado neste filtro.
            </div>
          ) : (
            <div className="overflow-hidden rounded-[18px] border border-line bg-surface">
              {!SPLIT && (
                <div className="hidden gap-4 px-4 py-2.5 text-xs text-muted tabular-nums md:flex">
                  <span className="flex-1">Morador</span>
                  <span className="grid w-[380px] grid-cols-2 gap-2">
                    <span>
                      Dia {currentUnit.dueDay} · {cycle.stats.day5_paid_count}/{cycle.stats.day5_total_count} pagos
                    </span>
                    <span>
                      {cycle.energy_amount === null
                        ? 'Energia · aguardando fatura'
                        : `Energia · ${cycle.stats.energy_paid_count}/${cycle.stats.energy_total_count} pagos`}
                    </span>
                  </span>
                </div>
              )}
              {rows.map((row, i) => (
                <div
                  key={row.residentId}
                  className={`flex flex-wrap items-center gap-x-4 gap-y-2.5 px-4 py-3 ${
                    i > 0 || !SPLIT ? 'border-t border-line' : ''
                  } ${!SPLIT && i === 0 ? 'max-md:border-t-0' : ''}`}
                >
                  <div className="min-w-0 flex-[1_1_100px] truncate text-[15px] font-medium" title={row.phone}>
                    {row.name}
                  </div>
                  <div
                    className={`grid min-w-0 gap-2 ${
                      SPLIT ? 'flex-[1_1_190px] grid-cols-1 md:flex-[0_0_220px]' : 'flex-[1_1_300px] grid-cols-2 md:flex-[0_0_380px]'
                    }`}
                  >
                    {row.slots.map((slot, k) =>
                      slot ? (
                        <SlotButton
                          key={k}
                          name={row.name}
                          slot={slot}
                          busy={busyKey === `${row.residentId}-${k}`}
                          onToggle={() => toggleSlot(row.name, slot, `${row.residentId}-${k}`)}
                        />
                      ) : (
                        <span
                          key={k}
                          className="flex min-h-[52px] items-center rounded-xl border border-dashed border-line px-3 text-xs text-muted"
                        >
                          {k === 1 ? 'Energia · aguardando fatura' : '—'}
                        </span>
                      ),
                    )}
                  </div>
                </div>
              ))}
            </div>
          )}
        </section>
      )}
    </div>
  );
}

const TONE: Record<ChargeStatus, { cls: string; text: string }> = {
  pago: { cls: 'border-transparent bg-ok/12 text-ok', text: 'Pago' },
  pendente: { cls: 'border-line bg-surface text-ink hover:border-accent/60', text: 'Em aberto' },
  em_analise: { cls: 'border-transparent bg-warn/12 text-warn', text: 'Em análise' },
  divergente: { cls: 'border-transparent bg-bad/13 text-bad', text: 'Divergente' },
};

function SlotButton({ name, slot, busy, onToggle }: { name: string; slot: Slot; busy: boolean; onToggle: () => void }) {
  const isPaid = slot.status === 'pago';
  const tone = TONE[slot.status];
  return (
    <button
      type="button"
      disabled={busy}
      onClick={onToggle}
      title={`${isPaid ? 'Desfazer' : 'Marcar como pago'}${slot.dueDate ? ` · vence ${formatDateBR(slot.dueDate)}` : ''}`}
      aria-label={`${slot.label} de ${name}, ${formatBRL(slot.amount)}: ${isPaid ? 'desfazer pagamento' : 'marcar como pago'}`}
      className={`flex min-h-[52px] w-full flex-col justify-center gap-0.5 rounded-xl border px-3 py-1.5 text-left tabular-nums transition-colors disabled:opacity-50 cursor-pointer ${tone.cls}`}
    >
      <span className="text-[11px] font-medium opacity-80">{slot.label}</span>
      <span className="flex w-full items-center justify-between gap-1.5 text-sm font-semibold">
        {formatBRL(slot.amount)}
        <span className={`flex items-center gap-1 whitespace-nowrap text-xs font-medium ${slot.status === 'pendente' ? 'text-pending' : ''}`}>
          {isPaid &&
            (CUTE ? (
              <Heart className="h-3.5 w-3.5 fill-current" aria-hidden="true" />
            ) : (
              <Check className="h-3.5 w-3.5" strokeWidth={2.4} />
            ))}
          {busy ? '...' : tone.text}
        </span>
      </span>
    </button>
  );
}
