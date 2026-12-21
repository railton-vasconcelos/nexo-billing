import { Pencil, Plus, UserCheck, UserMinus, Users, X } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError, formatMonthLabel } from '../api/client';
import { EmptyState, ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import type { Resident } from '../types';

function thisMonth(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

/** Mês no meio da frase: "dezembro de 2026". */
function monthText(ym: string): string {
  return formatMonthLabel(ym).toLowerCase();
}

function shiftMonth(ym: string, delta: number): string {
  const [y, m] = ym.split('-').map(Number);
  const d = new Date(y, m - 1 + delta, 1);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}`;
}

export function ResidentsPage({
  onChanged,
  onToast,
}: {
  onChanged: () => Promise<void>;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}) {
  const [residents, setResidents] = useState<Resident[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [editing, setEditing] = useState<Resident | null>(null);
  const [showForm, setShowForm] = useState(false);
  const [name, setName] = useState('');
  const [nickname, setNickname] = useState('');
  const [phone, setPhone] = useState('');
  const [aliases, setAliases] = useState('');
  const [lid, setLid] = useState('');
  const [saving, setSaving] = useState(false);
  // Desativação: id do morador e último mês em que ele entra no rateio.
  const [leavingId, setLeavingId] = useState<number | null>(null);
  const [lastMonth, setLastMonth] = useState(thisMonth());

  async function load() {
    setLoading(true);
    setError(null);
    try {
      setResidents(await api.listResidents());
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Erro ao carregar moradores.');
    } finally {
      setLoading(false);
    }
  }

  useEffect(() => {
    void load();
  }, []);

  function openCreate() {
    setEditing(null);
    setName('');
    setNickname('');
    setPhone('');
    setAliases('');
    setLid('');
    setShowForm(true);
  }

  function openEdit(r: Resident) {
    setEditing(r);
    setName(r.name);
    setNickname(r.nickname ?? '');
    setPhone(r.phone);
    setAliases(r.pix_payer_aliases ?? '');
    setLid(r.whatsapp_lid ?? '');
    setShowForm(true);
  }

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setSaving(true);
    try {
      if (editing) {
        await api.updateResident(editing.id, {
          name: name.trim(),
          nickname: nickname.trim(),
          phone: phone.trim(),
          pix_payer_aliases: aliases.trim() || null,
          whatsapp_lid: lid.trim() || null,
        });
        onToast('Morador atualizado.');
      } else {
        await api.createResident({
          name: name.trim(),
          nickname: nickname.trim(),
          phone: phone.trim(),
          pix_payer_aliases: aliases.trim() || null,
          whatsapp_lid: lid.trim() || null,
          active: true,
        });
        onToast('Morador adicionado e rateio atualizado.');
      }
      setShowForm(false);
      await load();
      await onChanged();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao salvar morador.', 'err');
    } finally {
      setSaving(false);
    }
  }

  function openLeave(r: Resident) {
    setLeavingId(r.id);
    setLastMonth(thisMonth());
  }

  async function confirmLeave(r: Resident) {
    if (!/^\d{4}-\d{2}$/.test(lastMonth)) return;
    try {
      await api.updateResident(r.id, { active: false, active_until: lastMonth });
      setLeavingId(null);
      await load();
      await onChanged();
      onToast(
        `${r.name} fica até ${monthText(lastMonth)} e sai do rateio a partir de ${monthText(shiftMonth(lastMonth, 1))}.`,
      );
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao desativar morador.', 'err');
    }
  }

  async function reactivate(r: Resident) {
    try {
      await api.updateResident(r.id, { active: true });
      await load();
      await onChanged();
      onToast(r.active ? `Saída de ${r.name} cancelada.` : `${r.name} reativado no rateio.`);
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Erro ao alterar status do morador.', 'err');
    }
  }

  const activeCount = residents.filter((r) => r.active).length;

  return (
    <div className="space-y-6">
      <div className="flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
        <div>
          <h1 className="text-2xl font-bold tracking-tight text-ink">Moradores</h1>
          <p className="mt-1 text-sm text-muted">
            {activeCount} ativo(s) de {residents.length} cadastrado(s). O número do WhatsApp identifica
            os comprovantes Pix enviados no privado.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreate}
          className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-on-primary hover:opacity-90 transition-colors cursor-pointer sm:min-h-0"
        >
          <Plus className="h-4 w-4" />
          Adicionar morador
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="rounded-2xl border border-ok/30 bg-surface p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-ink">
              {editing ? `Editar ${editing.name}` : 'Novo morador'}
            </h2>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="rounded-lg p-2 text-muted hover:bg-raised hover:text-ink cursor-pointer"
              aria-label="Fechar"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-ink">Nome</label>
              <input
                type="text"
                required
                placeholder="Ex.: Lucas Ferreira"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-line bg-raised px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-ink">
                Apelido (opcional, usado nas mensagens)
              </label>
              <input
                type="text"
                maxLength={60}
                placeholder="Ex.: Luquinha"
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-line bg-raised px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-ink">WhatsApp (com DDD)</label>
              <input
                type="text"
                required
                inputMode="tel"
                placeholder="Ex.: 85999998888"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-line bg-raised px-3 py-2 text-sm text-ink tabular-nums outline-none focus:border-accent"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-ink">
                Nomes alternativos no Pix (opcional, separados por vírgula)
              </label>
              <input
                type="text"
                placeholder="Ex.: Maria Ferreira (mãe)"
                value={aliases}
                onChange={(e) => setAliases(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-line bg-raised px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-ink">
                WhatsApp LID (opcional — Evolution v2)
              </label>
              <input
                type="text"
                placeholder="Ex.: 123456789@lid"
                value={lid}
                onChange={(e) => setLid(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-line bg-raised px-3 py-2 text-sm text-ink outline-none focus:border-accent"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:flex sm:justify-end">
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="min-h-11 rounded-xl border border-line px-3.5 py-2 text-sm sm:min-h-0 sm:text-xs font-medium text-ink hover:bg-raised cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving}
              className="min-h-11 rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-on-primary hover:opacity-90 disabled:opacity-50 cursor-pointer sm:min-h-0 sm:text-xs"
            >
              {saving ? 'Salvando...' : editing ? 'Salvar alterações' : 'Cadastrar morador'}
            </button>
          </div>
        </form>
      )}

      {loading ? (
        <LoadingSkeleton rows={5} />
      ) : error ? (
        <ErrorBanner message={error} onRetry={load} />
      ) : residents.length === 0 ? (
        <EmptyState
          icon={<Users className="h-5 w-5" />}
          title="Lista de moradores vazia"
          description="Adicione os moradores do apartamento para iniciar o cálculo dinâmico mensal."
          action={
            <button
              type="button"
              onClick={openCreate}
              className="rounded-xl bg-primary px-4 py-2 text-sm font-semibold text-on-primary hover:opacity-90 cursor-pointer"
            >
              Adicionar primeiro morador
            </button>
          }
        />
      ) : (
        <div className="space-y-2.5">
          {residents.map((r) => (
            <div
              key={r.id}
              className="flex flex-col gap-3 rounded-2xl border border-line bg-surface px-4 py-3.5 sm:flex-row sm:flex-wrap sm:items-center sm:justify-between sm:px-5"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2.5">
                  <span
                    className={`font-semibold ${r.active ? 'text-ink' : 'text-muted line-through'}`}
                  >
                    {r.name}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                      r.active && r.active_until
                        ? 'border-warn/30 bg-warn/15 text-warn'
                        : r.active
                          ? 'border-ok/30 bg-ok/15 text-ok'
                          : 'border-line bg-raised text-muted'
                    }`}
                  >
                    {r.active && r.active_until
                      ? `Sai após ${monthText(r.active_until)}`
                      : r.active
                        ? 'Ativo'
                        : r.active_until
                          ? `Inativo desde ${monthText(shiftMonth(r.active_until, 1))}`
                          : 'Inativo'}
                  </span>
                </div>
                <div className="mt-1 break-words text-xs text-muted tabular-nums">
                  {r.nickname ? `Apelido: ${r.nickname} · ` : ''}
                  WhatsApp: {r.phone}
                  {r.pix_payer_aliases ? ` · Aliases: ${r.pix_payer_aliases}` : ''}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 sm:flex sm:items-center">
                <button
                  type="button"
                  onClick={() => openEdit(r)}
                  className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-line bg-surface px-3 py-1.5 text-sm sm:min-h-0 sm:text-xs font-medium text-ink hover:bg-raised cursor-pointer"
                >
                  <Pencil className="h-3.5 w-3.5" />
                  Editar
                </button>
                {r.active && !r.active_until ? (
                  <button
                    type="button"
                    onClick={() => openLeave(r)}
                    className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-bad/30 bg-bad/10 px-3 py-1.5 text-sm font-medium text-bad hover:bg-bad/20 cursor-pointer sm:min-h-0 sm:text-xs"
                  >
                    <UserMinus className="h-3.5 w-3.5" />
                    Desativar
                  </button>
                ) : (
                  <button
                    type="button"
                    onClick={() => reactivate(r)}
                    className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-ok/30 bg-ok/10 px-3 py-1.5 text-sm font-medium text-ok hover:bg-ok/20 cursor-pointer sm:min-h-0 sm:text-xs"
                  >
                    <UserCheck className="h-3.5 w-3.5" />
                    {r.active ? 'Cancelar saída' : 'Reativar'}
                  </button>
                )}
              </div>

              {leavingId === r.id && (
                <div className="w-full rounded-xl border border-bad/30 bg-raised p-3.5 sm:basis-full">
                  <label className="block text-xs font-medium text-ink" htmlFor={`last-month-${r.id}`}>
                    Último mês no rateio
                  </label>
                  <div className="mt-1.5 flex flex-col gap-2 sm:flex-row sm:items-center">
                    <input
                      id={`last-month-${r.id}`}
                      type="month"
                      required
                      min={shiftMonth(thisMonth(), -1)}
                      value={lastMonth}
                      onChange={(e) => setLastMonth(e.target.value)}
                      className="rounded-xl border border-line bg-surface px-3 py-2 text-sm text-ink tabular-nums outline-none focus:border-accent"
                    />
                    <div className="grid grid-cols-2 gap-2 sm:ml-auto sm:flex">
                      <button
                        type="button"
                        onClick={() => setLeavingId(null)}
                        className="min-h-10 rounded-xl border border-line px-3 py-1.5 text-sm font-medium text-ink hover:bg-surface cursor-pointer sm:min-h-0 sm:text-xs"
                      >
                        Cancelar
                      </button>
                      <button
                        type="button"
                        onClick={() => confirmLeave(r)}
                        disabled={!lastMonth}
                        className="min-h-10 rounded-xl bg-bad px-3 py-1.5 text-sm font-semibold text-white hover:opacity-90 disabled:opacity-50 cursor-pointer sm:min-h-0 sm:text-xs"
                      >
                        Confirmar saída
                      </button>
                    </div>
                  </div>
                  {lastMonth && (
                    <p className="mt-2 text-xs text-muted">
                      Continua em {monthText(lastMonth)} e nos meses anteriores (cobranças e
                      valores não mudam). Sai do rateio a partir de{' '}
                      {monthText(shiftMonth(lastMonth, 1))}.
                    </p>
                  )}
                </div>
              )}
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
