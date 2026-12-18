import { ClipboardList } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api, ApiError, formatBRL, formatDateTimeBR } from '../api/client';
import { EmptyState, ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import { StatusBadge } from '../components/StatusBadge';
import type { AuditLog, EnelSyncLog, NotificationLog } from '../types';

type SubTab = 'notifications' | 'enel' | 'audit';

export function LogsPage() {
  const [subTab, setSubTab] = useState<SubTab>('notifications');
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [notifications, setNotifications] = useState<NotificationLog[]>([]);
  const [enelLogs, setEnelLogs] = useState<EnelSyncLog[]>([]);
  const [auditLogs, setAuditLogs] = useState<AuditLog[]>([]);

  async function load() {
    setLoading(true);
    setError(null);
    try {
      if (subTab === 'notifications') setNotifications(await api.listNotificationLogs());
      else if (subTab === 'enel') setEnelLogs(await api.listEnelLogs());
      else setAuditLogs(await api.listAuditLogs());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao carregar histórico.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, [subTab]);

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-white">Histórico & Logs</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            Rastreabilidade completa de disparos WhatsApp, importações da Enel Ceará e auditoria de
            baixas.
          </p>
        </div>

        <div className="flex w-full gap-1 rounded-xl border border-[#1F2937] bg-[#121821] p-1 text-xs sm:w-auto">
          {(
            [
              ['notifications', 'WhatsApp'],
              ['enel', 'Enel Ceará'],
              ['audit', 'Auditoria'],
            ] as const
          ).map(([id, label]) => (
            <button
              key={id}
              type="button"
              onClick={() => setSubTab(id)}
              className={`min-h-9 flex-1 rounded-lg px-3 py-1.5 font-medium transition-colors cursor-pointer sm:flex-none ${
                subTab === id ? 'bg-[#202C3D] text-white' : 'text-[#8496AD] hover:text-white'
              }`}
            >
              {label}
            </button>
          ))}
        </div>
      </div>

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : subTab === 'notifications' ? (
        notifications.length === 0 ? (
          <EmptyState
            icon={<ClipboardList className="h-5 w-5" />}
            title="Nenhum disparo registrado"
            description="Os resumos do dia 1º, PDFs da Enel e lembretes diários no privado aparecerão aqui."
          />
        ) : (
          <div className="space-y-2.5">
            {notifications.map((n) => (
              <div
                key={n.id}
                className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex min-w-0 flex-wrap items-center gap-2">
                    <StatusBadge status={n.status} />
                    <span className="font-semibold text-white">{n.notification_type}</span>
                    <span className="break-all text-[#8496AD] tabular-nums">{n.target_jid}</span>
                  </div>
                  <span className="text-[#64748B] tabular-nums">{formatDateTimeBR(n.created_at)}</span>
                </div>
                {n.error_detail && <p className="text-rose-300">{n.error_detail}</p>}
                <p className="line-clamp-2 break-words text-[#94A3B8] whitespace-pre-line">{n.message_preview}</p>
              </div>
            ))}
          </div>
        )
      ) : subTab === 'enel' ? (
        enelLogs.length === 0 ? (
          <EmptyState
            icon={<ClipboardList className="h-5 w-5" />}
            title="Nenhuma leitura da Enel registrada"
            description="Quando o sistema ler a fatura da Enel no Gmail ou receber o PDF, o histórico aparece aqui."
          />
        ) : (
          <div className="space-y-2.5">
            {enelLogs.map((l) => (
              <div
                key={l.id}
                className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-2 text-xs"
              >
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div className="flex items-center gap-2">
                    <StatusBadge status={l.status} />
                    {l.amount_found && (
                      <span className="font-bold text-white tabular-nums">
                        {formatBRL(l.amount_found)}
                      </span>
                    )}
                  </div>
                  <span className="text-[#64748B] tabular-nums">{formatDateTimeBR(l.created_at)}</span>
                </div>
                <p className="break-words text-[#CBD5E1]">{l.reason}</p>
              </div>
            ))}
          </div>
        )
      ) : auditLogs.length === 0 ? (
        <EmptyState
          icon={<ClipboardList className="h-5 w-5" />}
          title="Nenhum registro de auditoria"
          description="Alterações de valores, moradores e baixas manuais ou via Pix são registradas automaticamente."
        />
      ) : (
        <div className="space-y-2.5">
          {auditLogs.map((a) => (
            <div
              key={a.id}
              className="rounded-2xl border border-[#1F2937] bg-[#121821] p-4 space-y-1.5 text-xs"
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex min-w-0 flex-wrap items-center gap-2">
                  <span className="rounded-lg bg-[#1A2433] px-2.5 py-0.5 font-semibold text-emerald-300">
                    {a.action}
                  </span>
                  <span className="text-[#94A3B8]">
                    {a.entity_type} #{a.entity_id} · por <strong className="text-white">{a.actor}</strong>
                  </span>
                </div>
                <span className="text-[#64748B] tabular-nums">{formatDateTimeBR(a.created_at)}</span>
              </div>
              {a.note && <p className="text-[#CBD5E1]">{a.note}</p>}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
