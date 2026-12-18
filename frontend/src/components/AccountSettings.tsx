import { KeyRound } from 'lucide-react';
import { useState, type FormEvent } from 'react';
import { api, ApiError } from '../api/client';
import type { AuthUser } from '../types';

const input =
  'h-12 w-full rounded-xl border border-line bg-surface px-3.5 text-sm outline-none focus:border-accent';

/** Troca do próprio login: o servidor só deixa mexer no usuário da sessão. */
export function AccountSettings({
  user,
  onUpdated,
  onToast,
}: {
  user: AuthUser;
  onUpdated: (user: AuthUser) => void;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}) {
  const [username, setUsername] = useState(user.username);
  const [current, setCurrent] = useState('');
  const [next, setNext] = useState('');
  const [confirm, setConfirm] = useState('');
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState<string | null>(null);

  async function handleSubmit(e: FormEvent) {
    e.preventDefault();
    setError(null);
    if (next !== confirm) {
      setError('A confirmação não bate com a nova senha.');
      return;
    }
    if (next && next.length < 8) {
      setError('A nova senha precisa de pelo menos 8 caracteres.');
      return;
    }
    setSaving(true);
    try {
      const updated = await api.changeCredentials(current, username.trim(), next || null);
      onUpdated(updated);
      setCurrent('');
      setNext('');
      setConfirm('');
      onToast(next ? 'Senha alterada. Outros aparelhos vão pedir login de novo.' : 'Usuário alterado.');
    } catch (err) {
      setError(err instanceof ApiError ? err.message : 'Não foi possível salvar.');
    } finally {
      setSaving(false);
    }
  }

  return (
    <section className="space-y-3.5 rounded-[18px] border border-line bg-surface p-[18px]">
      <div>
        <h2 className="flex items-center gap-2 text-base font-semibold">
          <KeyRound className="h-4 w-4 text-accent" />
          Meu login
        </h2>
        <p className="mt-1 text-xs leading-relaxed text-muted">
          Altera só o seu acesso. Para confirmar, digite a senha atual.
        </p>
      </div>
      <form onSubmit={handleSubmit} className="space-y-2.5">
        <label className="block text-xs font-medium">
          Usuário
          <input
            type="text"
            required
            autoComplete="username"
            autoCapitalize="none"
            value={username}
            onChange={(e) => setUsername(e.target.value)}
            className={`${input} mt-1.5`}
          />
        </label>
        <label className="block text-xs font-medium">
          Senha atual
          <input
            type="password"
            required
            autoComplete="current-password"
            value={current}
            onChange={(e) => setCurrent(e.target.value)}
            className={`${input} mt-1.5`}
          />
        </label>
        <label className="block text-xs font-medium">
          Nova senha <span className="font-normal text-muted">(vazio mantém a atual)</span>
          <input
            type="password"
            autoComplete="new-password"
            minLength={8}
            maxLength={128}
            value={next}
            onChange={(e) => setNext(e.target.value)}
            className={`${input} mt-1.5`}
          />
        </label>
        <label className="block text-xs font-medium">
          Repita a nova senha
          <input
            type="password"
            autoComplete="new-password"
            value={confirm}
            onChange={(e) => setConfirm(e.target.value)}
            className={`${input} mt-1.5`}
          />
        </label>
        {error && (
          <div role="alert" className="rounded-xl border border-bad/30 bg-bad/10 px-3.5 py-2.5 text-xs text-bad">
            {error}
          </div>
        )}
        <button
          type="submit"
          disabled={saving}
          className="flex min-h-12 w-full items-center justify-center gap-2 rounded-[14px] bg-primary px-4 text-sm font-semibold text-on-primary hover:opacity-90 disabled:opacity-60 cursor-pointer"
        >
          {saving ? 'Salvando...' : 'Salvar login'}
        </button>
      </form>
    </section>
  );
}
