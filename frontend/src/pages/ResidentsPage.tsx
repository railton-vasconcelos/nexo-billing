import { Pencil, Plus, UserCheck, UserMinus, Users, X } from 'lucide-react';
import { useEffect, useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import { EmptyState, ErrorBanner, LoadingSkeleton } from '../components/FeedbackStates';
import type { Resident } from '../types';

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

  async function toggleActive(r: Resident) {
    try {
      await api.updateResident(r.id, { active: !r.active });
      await load();
      await onChanged();
      onToast(
        !r.active ? `${r.name} reativado no rateio.` : `${r.name} marcado como inativo.`,
      );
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
              className="flex flex-col gap-3 rounded-2xl border border-line bg-surface px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:px-5"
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
                      r.active
                        ? 'border-ok/30 bg-ok/15 text-ok'
                        : 'border-line bg-raised text-muted'
                    }`}
                  >
                    {r.active ? 'Ativo' : 'Inativo'}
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
                <button
                  type="button"
                  onClick={() => toggleActive(r)}
                  className={`inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border px-3 py-1.5 text-sm font-medium cursor-pointer sm:min-h-0 sm:text-xs ${
                    r.active
                      ? 'border-bad/30 bg-bad/10 text-bad hover:bg-bad/20'
                      : 'border-ok/30 bg-ok/10 text-ok hover:bg-ok/20'
                  }`}
                >
                  {r.active ? (
                    <>
                      <UserMinus className="h-3.5 w-3.5" />
                      Desativar
                    </>
                  ) : (
                    <>
                      <UserCheck className="h-3.5 w-3.5" />
                      Reativar
                    </>
                  )}
                </button>
              </div>
            </div>
          ))}
        </div>
      )}
    </div>
  );
}
