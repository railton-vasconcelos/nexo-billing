import { AlertCircle, CheckCircle2, Clock, HelpCircle } from 'lucide-react';

const STATUS_CONFIG: Record<
  string,
  { label: string; className: string; icon: typeof CheckCircle2 }
> = {
  pago: {
    label: 'OK (pago)',
    className: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    icon: CheckCircle2,
  },
  approved: {
    label: 'Aprovado',
    className: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    icon: CheckCircle2,
  },
  pendente: {
    label: 'Pendente',
    className: 'bg-slate-800/90 text-slate-300 border-slate-700',
    icon: Clock,
  },
  em_analise: {
    label: 'Em análise',
    className: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    icon: HelpCircle,
  },
  divergente: {
    label: 'Divergente',
    className: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    icon: AlertCircle,
  },
  sent: {
    label: 'Enviado',
    className: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    icon: CheckCircle2,
  },
  success: {
    label: 'Capturada',
    className: 'bg-emerald-500/15 text-emerald-300 border-emerald-500/30',
    icon: CheckCircle2,
  },
  failed: {
    label: 'Falhou',
    className: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    icon: AlertCircle,
  },
  not_found: {
    label: 'Sem fatura',
    className: 'bg-slate-800/90 text-slate-300 border-slate-700',
    icon: Clock,
  },
  auth_error: {
    label: 'Erro credenciais',
    className: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    icon: AlertCircle,
  },
  email_error: {
    label: 'Erro e-mail',
    className: 'bg-rose-500/15 text-rose-300 border-rose-500/30',
    icon: AlertCircle,
  },
  pdf_error: {
    label: 'Erro PDF',
    className: 'bg-amber-500/15 text-amber-300 border-amber-500/30',
    icon: AlertCircle,
  },
};

export function StatusBadge({ status }: { status: string }) {
  const cfg = STATUS_CONFIG[status] ?? {
    label: status,
    className: 'bg-slate-800/90 text-slate-300 border-slate-700',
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
