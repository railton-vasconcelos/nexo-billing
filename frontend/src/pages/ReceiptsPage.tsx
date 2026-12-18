import { Check, FileCheck2, X } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, ApiError, formatBRL, formatDateTimeBR } from '../api/client';
import { EmptyState, ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import { StatusBadge } from '../components/StatusBadge';
import type { CycleSummary, PixReceipt } from '../types';
import { currentUnit } from '../units';

export function ReceiptsPage({
  cycle,
  onReviewed,
  onToast,
}: {
  cycle: CycleSummary | null;
  onReviewed: () => Promise<void>;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}) {
  const [receipts, setReceipts] = useState<PixReceipt[]>([]);
  const [filter, setFilter] = useState<string>('');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [selectedChargeByReceipt, setSelectedChargeByReceipt] = useState<Record<number, number>>({});
  const [busyId, setBusyId] = useState<number | null>(null);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setReceipts(await api.listReceipts(filter || undefined));
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao carregar comprovantes.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [filter]);

  const unpaidCharges = (cycle?.charges ?? []).filter((c) => c.status !== 'pago');

  async function handleReview(receipt: PixReceipt, approve: boolean) {
    setBusyId(receipt.id);
    try {
      const chosenChargeId = selectedChargeByReceipt[receipt.id] ?? receipt.charge_id ?? undefined;
      await api.reviewReceipt(receipt.id, {
        approve,
        charge_id: chosenChargeId,
        resident_id: receipt.resident_id ?? receipt.suggested_resident_id ?? undefined,
      });
      await load();
      await onReviewed();
      onToast(
        approve ? 'Comprovante aprovado e parcela marcada como OK.' : 'Comprovante rejeitado.',
      );
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao revisar comprovante.', 'err');
    } finally {
      setBusyId(null);
    }
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Comprovantes Pix</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Recebidos no privado via Evolution API e validados localmente. Divergências nunca recebem
            baixa automática.
          </p>
        </div>

        <div className="-mx-3.5 overflow-x-auto px-3.5 sm:mx-0 sm:px-0">
        <div className="flex w-max gap-1 rounded-xl border border-[#1F2937] bg-[#121821] p-1 text-xs">
          {[
            { value: '', label: 'Todos' },
            { value: 'em_analise', label: 'Em análise' },
            { value: 'divergente', label: 'Divergentes' },
            { value: 'approved', label: 'Aprovados' },
          ].map((opt) => (
            <button
              key={opt.value}
              type="button"
              onClick={() => setFilter(opt.value)}
              className={`min-h-9 whitespace-nowrap rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer ${
                filter === opt.value
                  ? 'bg-[#202C3D] text-white'
                  : 'text-[#8496AD] hover:text-white'
              }`}
            >
              {opt.label}
            </button>
          ))}
        </div>
        </div>
      </div>

      {loading ? (
        <LoadingSkeleton rows={4} />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : receipts.length === 0 ? (
        <EmptyState
          icon={<FileCheck2 className="h-5 w-5" />}
          title="Nenhum comprovante encontrado"
          description="Quando um morador enviar um comprovante Pix (imagem, PDF ou texto) no privado do WhatsApp, ele aparecerá aqui com o resultado da validação."
        />
      ) : (
        <div className="space-y-3">
          {receipts.map((r) => {
            const needsDecision = r.validation_status !== 'approved';
            const effectiveChargeId = selectedChargeByReceipt[r.id] ?? r.charge_id ?? '';
            return (
              <div
                key={r.id}
                className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-3.5 sm:p-5"
              >
                <div className="flex items-start justify-between gap-3">
                  <div className="min-w-0">
                    <div className="flex flex-wrap items-center gap-2">
                      <span className="font-semibold text-white">
                        {r.resident_name ??
                          (r.suggested_resident_name
                            ? `Desconhecido (sugestão: ${r.suggested_resident_name})`
                            : `Remetente ${r.sender_phone}`)}
                      </span>
                      <StatusBadge status={r.validation_status} />
                      <span className="rounded-md bg-[#1B2534] px-2 py-0.5 text-[11px] font-medium text-[#94A3B8]">
                        {r.media_type.toUpperCase()}
                      </span>
                    </div>
                    <div className="mt-1 text-xs text-[#8496AD] tabular-nums">
                      WhatsApp {r.sender_phone || '—'} · Recebido em {formatDateTimeBR(r.created_at)}
                    </div>
                  </div>
                  <div className="shrink-0 text-right">
                    <div className="text-lg font-bold text-white tabular-nums">
                      {formatBRL(r.extracted_amount)}
                    </div>
                    {r.transaction_e2e_id && (
                      <div className="text-[11px] text-[#64748B] font-mono">
                        {r.transaction_e2e_id.slice(0, 20)}...
                      </div>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-2 gap-3 rounded-xl border border-[#1E293B] bg-[#0F141C] p-3.5 text-xs lg:grid-cols-4">
                  <div>
                    <span className="text-[#64748B]">Recebedor lido</span>
                    <div className="mt-0.5 font-medium text-[#E2E8F0]">
                      {r.extracted_recipient || '—'}
                    </div>
                  </div>
                  <div>
                    <span className="text-[#64748B]">Instituição / conta</span>
                    <div className="mt-0.5 font-medium text-[#E2E8F0]">
                      {[r.extracted_institution, r.extracted_account].filter(Boolean).join(' · ') ||
                        '—'}
                    </div>
                  </div>
                  <div>
                    <span className="text-[#64748B]">Chave Pix</span>
                    <div className="mt-0.5 break-all font-medium text-[#E2E8F0]">
                      {r.extracted_key || '—'}
                    </div>
                  </div>
                  <div>
                    <span className="text-[#64748B]">Pagador no comprovante</span>
                    <div className="mt-0.5 font-medium text-[#E2E8F0]">
                      {r.extracted_payer_name || '—'}
                    </div>
                  </div>
                </div>

                {r.divergence_reasons.length > 0 && (
                  <div className="rounded-xl border border-rose-500/30 bg-rose-500/10 px-3.5 py-2.5 text-xs text-rose-200 space-y-1">
                    {r.divergence_reasons.map((reason, idx) => (
                      <div key={idx}>• {reason}</div>
                    ))}
                  </div>
                )}

                {needsDecision && (
                  <div className="flex flex-col gap-2.5 border-t border-[#1F2937] pt-3.5 sm:flex-row sm:items-center sm:justify-between">
                    <select
                      value={effectiveChargeId}
                      onChange={(e) =>
                        setSelectedChargeByReceipt((prev) => ({
                          ...prev,
                          [r.id]: Number(e.target.value),
                        }))
                      }
                      className="min-h-11 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-xs text-white sm:min-h-0 sm:w-auto"
                    >
                      <option value="">Selecionar parcela para dar baixa...</option>
                      {unpaidCharges.map((c) => (
                        <option key={c.id} value={c.id}>
                          {c.resident_name} —{' '}
                          {c.charge_type === 'dia_5' ? `Dia ${currentUnit.dueDay}` : 'Energia Enel'} (
                          {formatBRL(c.total_amount)})
                        </option>
                      ))}
                    </select>

                    <div className="grid grid-cols-[auto_1fr] gap-2 sm:flex sm:items-center">
                      <button
                        type="button"
                        disabled={busyId === r.id}
                        onClick={() => handleReview(r, false)}
                        className="inline-flex min-h-11 items-center justify-center gap-1 rounded-xl sm:min-h-0 border border-[#2A374A] bg-[#161E2A] px-3 py-1.5 text-xs font-medium text-[#CBD5E1] hover:bg-[#1E293B] cursor-pointer"
                      >
                        <X className="h-3.5 w-3.5" />
                        Rejeitar
                      </button>
                      <button
                        type="button"
                        disabled={busyId === r.id}
                        onClick={() => handleReview(r, true)}
                        className="inline-flex min-h-11 items-center justify-center gap-1 rounded-xl bg-emerald-600 px-3.5 py-1.5 text-sm sm:min-h-0 sm:text-xs font-semibold text-white hover:bg-emerald-500 disabled:opacity-50 cursor-pointer"
                      >
                        <Check className="h-3.5 w-3.5" />
                        Aprovar e marcar OK
                      </button>
                    </div>
                  </div>
                )}
              </div>
            );
          })}
        </div>
      )}
    </div>
  );
}
