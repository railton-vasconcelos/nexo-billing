import { useEffect, useState } from 'react';
import { api, formatBRL, formatMonthLabel } from '../api/client';

export function EnergyChart({ refreshKey }: { refreshKey: unknown }) {
  const [rows, setRows] = useState<{ billing_month: string; amount: string }[]>([]);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    api.energyHistory().then(
      (data) => {
        setRows(data);
        setFailed(false);
      },
      () => setFailed(true),
    );
  }, [refreshKey]);

  const values = rows.map((r) => Number(r.amount));
  const max = Math.max(...values, 1);
  const previous = values.slice(0, -1);
  const average = previous.reduce((a, b) => a + b, 0) / (previous.length || 1);
  const rise = previous.length ? values[values.length - 1] / average - 1 : 0;

  return (
    <section className="rounded-[18px] border border-line bg-surface p-[18px]">
      <h2 className="text-sm font-semibold text-ink">Conta de luz mês a mês</h2>
      {rise > 0.2 && (
        <p role="alert" className="mt-1 text-xs font-medium text-warn">
          ⚠ Última fatura {Math.round(rise * 100)}% acima da média anterior
        </p>
      )}
      {failed ? (
        <p className="mt-3 text-xs text-muted">Não deu pra carregar o histórico.</p>
      ) : rows.length === 0 ? (
        <p className="mt-3 text-xs text-muted">Nenhuma fatura lançada ainda.</p>
      ) : (
        <ul className="mt-4 flex h-36 items-stretch gap-2">
          {rows.map((r, i) => {
            const label = `${formatMonthLabel(r.billing_month)}: ${formatBRL(r.amount)}`;
            return (
              <li
                key={r.billing_month}
                tabIndex={0}
                title={label}
                aria-label={label}
                className="group flex min-w-0 flex-1 flex-col items-center justify-end gap-1"
              >
                <span
                  className={`whitespace-nowrap text-[10px] tabular-nums text-ink ${
                    i === rows.length - 1 ? 'self-end' : 'invisible group-hover:visible group-focus:visible'
                  }`}
                >
                  {formatBRL(r.amount)}
                </span>
                <div
                  className={`w-full max-w-8 rounded-t-md ${
                    i === rows.length - 1 ? 'bg-accent' : 'bg-track group-hover:bg-muted/40'
                  }`}
                  style={{ height: `${(values[i] / max) * 70}%` }}
                />
                <span className="text-[10px] tabular-nums text-muted">
                  {r.billing_month.slice(5)}/{r.billing_month.slice(2, 4)}
                </span>
              </li>
            );
          })}
        </ul>
      )}
    </section>
  );
}
