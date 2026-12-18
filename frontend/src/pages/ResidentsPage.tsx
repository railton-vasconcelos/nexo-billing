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
          <h1 className="text-2xl font-bold tracking-tight text-white">Moradores</h1>
          <p className="mt-1 text-sm text-[#94A3B8]">
            {activeCount} ativo(s) de {residents.length} cadastrado(s). O número do WhatsApp identifica
            os comprovantes Pix enviados no privado.
          </p>
        </div>

        <button
          type="button"
          onClick={openCreate}
          className="inline-flex min-h-11 items-center justify-center gap-1.5 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 transition-colors cursor-pointer sm:min-h-0"
        >
          <Plus className="h-4 w-4" />
          Adicionar morador
        </button>
      </div>

      {showForm && (
        <form
          onSubmit={handleSubmit}
          className="rounded-2xl border border-emerald-500/30 bg-[#121821] p-5 space-y-4"
        >
          <div className="flex items-center justify-between">
            <h2 className="text-sm font-semibold text-white">
              {editing ? `Editar ${editing.name}` : 'Novo morador'}
            </h2>
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="rounded-lg p-2 text-[#94A3B8] hover:bg-[#1B2534] hover:text-white cursor-pointer"
              aria-label="Fechar"
            >
              <X className="h-4 w-4" />
            </button>
          </div>

          <div className="grid grid-cols-1 gap-3.5 sm:grid-cols-2">
            <div>
              <label className="block text-xs font-medium text-[#CBD5E1]">Nome</label>
              <input
                type="text"
                required
                placeholder="Ex.: Lucas Ferreira"
                value={name}
                onChange={(e) => setName(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white outline-none focus:border-emerald-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#CBD5E1]">
                Apelido (opcional, usado nas mensagens)
              </label>
              <input
                type="text"
                maxLength={60}
                placeholder="Ex.: Luquinha"
                value={nickname}
                onChange={(e) => setNickname(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white outline-none focus:border-emerald-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#CBD5E1]">WhatsApp (com DDD)</label>
              <input
                type="text"
                required
                inputMode="tel"
                placeholder="Ex.: 85999998888"
                value={phone}
                onChange={(e) => setPhone(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white tabular-nums outline-none focus:border-emerald-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#CBD5E1]">
                Nomes alternativos no Pix (opcional, separados por vírgula)
              </label>
              <input
                type="text"
                placeholder="Ex.: Maria Ferreira (mãe)"
                value={aliases}
                onChange={(e) => setAliases(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white outline-none focus:border-emerald-500"
              />
            </div>
            <div>
              <label className="block text-xs font-medium text-[#CBD5E1]">
                WhatsApp LID (opcional — Evolution v2)
              </label>
              <input
                type="text"
                placeholder="Ex.: 123456789@lid"
                value={lid}
                onChange={(e) => setLid(e.target.value)}
                className="mt-1.5 w-full rounded-xl border border-[#263244] bg-[#0E131B] px-3 py-2 text-sm text-white outline-none focus:border-emerald-500"
              />
            </div>
          </div>

          <div className="grid grid-cols-2 gap-2 sm:flex sm:justify-end">
            <button
              type="button"
              onClick={() => setShowForm(false)}
              className="min-h-11 rounded-xl border border-[#263244] px-3.5 py-2 text-sm sm:min-h-0 sm:text-xs font-medium text-[#CBD5E1] hover:bg-[#1B2534] cursor-pointer"
            >
              Cancelar
            </button>
            <button
              type="submit"
              disabled={saving}
              className="min-h-11 rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 disabled:opacity-50 cursor-pointer sm:min-h-0 sm:text-xs"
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
              className="rounded-xl bg-emerald-600 px-4 py-2 text-sm font-semibold text-white hover:bg-emerald-500 cursor-pointer"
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
              className="flex flex-col gap-3 rounded-2xl border border-[#1F2937] bg-[#121821] px-4 py-3.5 sm:flex-row sm:items-center sm:justify-between sm:px-5"
            >
              <div className="min-w-0">
                <div className="flex items-center gap-2.5">
                  <span
                    className={`font-semibold ${r.active ? 'text-white' : 'text-[#64748B] line-through'}`}
                  >
                    {r.name}
                  </span>
                  <span
                    className={`rounded-full border px-2 py-0.5 text-[11px] font-medium ${
                      r.active
                        ? 'border-emerald-500/30 bg-emerald-500/15 text-emerald-300'
                        : 'border-slate-700 bg-slate-800 text-slate-400'
                    }`}
                  >
                    {r.active ? 'Ativo' : 'Inativo'}
                  </span>
                </div>
                <div className="mt-1 break-words text-xs text-[#94A3B8] tabular-nums">
                  {r.nickname ? `Apelido: ${r.nickname} · ` : ''}
                  WhatsApp: {r.phone}
                  {r.pix_payer_aliases ? ` · Aliases: ${r.pix_payer_aliases}` : ''}
                </div>
              </div>

              <div className="grid grid-cols-2 gap-2 sm:flex sm:items-center">
                <button
                  type="button"
                  onClick={() => openEdit(r)}
                  className="inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border border-[#263244] bg-[#161E2A] px-3 py-1.5 text-sm sm:min-h-0 sm:text-xs font-medium text-[#CBD5E1] hover:bg-[#1E293B] cursor-pointer"
                >
                  <Pencil className="h-3.5 w-3.5" />
                  Editar
                </button>
                <button
                  type="button"
                  onClick={() => toggleActive(r)}
                  className={`inline-flex min-h-10 items-center justify-center gap-1.5 rounded-xl border px-3 py-1.5 text-sm font-medium cursor-pointer sm:min-h-0 sm:text-xs ${
                    r.active
                      ? 'border-rose-500/30 bg-rose-500/10 text-rose-300 hover:bg-rose-500/20'
                      : 'border-emerald-500/30 bg-emerald-500/10 text-emerald-300 hover:bg-emerald-500/20'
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
