import { AlertCircle, CheckCircle2, Clock, HelpCircle } from 'lucide-react';

const STATUS_CONFIG: Record<
  string,
  { label: string; className: string; icon: typeof CheckCircle2 }
> = {
  pago: {
    label: 'OK (pago)',
    className: 'bg-ok/15 text-ok border-ok/30',
    icon: CheckCircle2,
  },
  approved: {
    label: 'Aprovado',
    className: 'bg-ok/15 text-ok border-ok/30',
    icon: CheckCircle2,
  },
  pendente: {
    label: 'Pendente',
    className: 'bg-pending-bg text-pending border-pending-line',
    icon: Clock,
  },
  em_analise: {
    label: 'Em análise',
    className: 'bg-warn/15 text-warn border-warn/30',
    icon: HelpCircle,
  },
  divergente: {
    label: 'Divergente',
    className: 'bg-bad/15 text-bad border-bad/30',
    icon: AlertCircle,
  },
  sent: {
    label: 'Enviado',
    className: 'bg-ok/15 text-ok border-ok/30',
    icon: CheckCircle2,
  },
  success: {
    label: 'Capturada',
    className: 'bg-ok/15 text-ok border-ok/30',
    icon: CheckCircle2,
  },
  failed: {
    label: 'Falhou',
    className: 'bg-bad/15 text-bad border-bad/30',
    icon: AlertCircle,
  },
  not_found: {
    label: 'Sem fatura',
    className: 'bg-raised text-muted border-line',
    icon: Clock,
  },
  auth_error: {
    label: 'Erro credenciais',
    className: 'bg-bad/15 text-bad border-bad/30',
    icon: AlertCircle,
  },
  email_error: {
    label: 'Erro e-mail',
    className: 'bg-bad/15 text-bad border-bad/30',
    icon: AlertCircle,
  },
  pdf_error: {
    label: 'Erro PDF',
    className: 'bg-warn/15 text-warn border-warn/30',
    icon: AlertCircle,
  },
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_CONFIG[status] ?? {
    label: status,
    className: 'bg-raised text-muted border-line',
    icon: Clock,
  };
  const Icon = cfg.icon;
  return (
    <span
      className={`inline-flex items-center gap-1.5 rounded-full border px-2.5 py-0.5 text-[11px] font-medium ${cfg.className}`}
    >
      <Icon className="h-3.5 w-3.5 shrink-0" />
      <span>{cfg.label}</span>
    </span>
  );
}
