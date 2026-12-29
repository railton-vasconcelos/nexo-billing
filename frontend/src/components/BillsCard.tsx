import { Check, Copy, FileText } from 'lucide-react';
import { useState } from 'react';
import { api, ApiError, formatBRL, formatDateBR } from '../api/client';
import type { Bill } from '../types';

const NAMES = { rent: 'Aluguel', energy: 'Energia' };

export function BillsCard({
  month,
  bills,
  onReload,
  onToast,
}: {
  month: string;
  bills: Bill[];
  onReload: () => Promise<void>;
  onToast: (msg: string, tone?: 'ok' | 'err') => void;
}) {
  const [busy, setBusy] = useState<string | null>(null);

  async function run(bill: Bill, action: () => Promise<void>) {
    setBusy(bill.kind);
    try {
      await action();
    } catch (err) {
      onToast(err instanceof ApiError ? err.message : 'Não deu certo, tente de novo.', 'err');
    } finally {
      setBusy(null);
    }
  }

  async function copy(code: string) {
    try {
      await navigator.clipboard.writeText(code);
      onToast('Código copiado.');
    } catch {
      onToast('Não deu pra copiar. Selecione o código e copie na mão.', 'err');
    }
  }

  const togglePaid = (bill: Bill) =>
    run(bill, async () => {
      await api.setBillPaid(month, bill.kind, !bill.paid_at);
      await onReload();
      onToast(bill.paid_at ? `${NAMES[bill.kind]} voltou para em aberto.` : `${NAMES[bill.kind]} marcado como pago.`);
    });

  const download = (bill: Bill) =>
    run(bill, async () => {
      const url = URL.createObjectURL(await api.billPdf(month, bill.kind));
      const link = document.createElement('a');
      link.href = url;
      link.download = `${NAMES[bill.kind]} ${month}.pdf`;
      link.click();
      setTimeout(() => URL.revokeObjectURL(url), 1000);
    });

  const secondary =
    'flex min-h-11 flex-1 items-center justify-center gap-2 rounded-xl bg-raised text-[13px] font-semibold hover:opacity-80 disabled:opacity-50 cursor-pointer';

  if (bills.length === 0) {
    return (
      <p className="rounded-[18px] border border-line bg-surface px-5 py-8 text-center text-sm text-muted">
        O boleto do aluguel e a fatura de energia deste mês aparecem aqui quando chegarem.
      </p>
    );
  }

  return (
    <div className="space-y-4">
      {bills.map((bill) => (
        <section key={bill.kind} className="space-y-4 rounded-[18px] border border-line bg-surface p-5">
          <div>
            <div className="flex items-baseline justify-between gap-3">
              <h2 className="text-base font-semibold">{NAMES[bill.kind]}</h2>
              <span className={`text-[13px] ${bill.paid_at ? 'text-ok' : 'text-pending'}`}>
                {bill.paid_at ? `Pago em ${formatDateBR(bill.paid_at)}` : `Vence em ${formatDateBR(bill.due_date)}`}
              </span>
            </div>
            <div className="mt-1 text-[30px] font-semibold tracking-[-0.03em] tabular-nums">{formatBRL(bill.amount)}</div>
          </div>

          {!bill.paid_at && bill.code && (
            <button
              type="button"
              onClick={() => copy(bill.code!)}
              className="flex min-h-12 w-full items-center justify-center gap-2 rounded-[14px] bg-primary text-sm font-semibold text-on-primary hover:opacity-90 cursor-pointer"
            >
              <Copy className="h-4 w-4" aria-hidden="true" />
              Copiar código
            </button>
          )}

          <div className="flex gap-2">
            {bill.has_pdf && (
              <button type="button" disabled={busy === bill.kind} onClick={() => download(bill)} className={secondary}>
                <FileText className="h-4 w-4" aria-hidden="true" />
                Baixar PDF
              </button>
            )}
            <button type="button" disabled={busy === bill.kind} onClick={() => togglePaid(bill)} className={secondary}>
              {!bill.paid_at && <Check className="h-4 w-4" aria-hidden="true" />}
              {bill.paid_at ? 'Desfazer pago' : 'Marcar como pago'}
            </button>
          </div>
        </section>
      ))}
    </div>
  );
}
