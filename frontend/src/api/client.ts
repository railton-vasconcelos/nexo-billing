import type {
  AuditLog,
  AuthUser,
  Charge,
  ChargeStatus,
  CycleSummary,
  EnelSyncLog,
  NotificationLog,
  PixReceipt,
  Resident,
} from '../types';
import { currentUnit } from '../units';

export class ApiError extends Error {
  status: number;
  constructor(message: string, status: number) {
    super(message);
    this.status = status;
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(path, {
    credentials: 'include',
    headers: {
      'Content-Type': 'application/json',
      'X-Unit': currentUnit.id,
      ...(init?.headers ?? {}),
    },
    ...init,
  });

  if (!res.ok) {
    let detail = `Erro na requisição (${res.status})`;
    try {
      const body = await res.json();
      if (typeof body?.detail === 'string') {
        detail = body.detail;
      }
    } catch {
      // ignore non-json body
    }
    throw new ApiError(detail, res.status);
  }

  if (res.status === 204) {
    return undefined as T;
  }
  return (await res.json()) as T;
}

export const api = {
  // Auth
  me: () => request<AuthUser>('/api/auth/me'),
  login: (username: string, password: string) =>
    request<AuthUser>('/api/auth/login', {
      method: 'POST',
      body: JSON.stringify({ username, password }),
    }),
  logout: () => request<{ ok: boolean }>('/api/auth/logout', { method: 'POST' }),
  changeCredentials: (currentPassword: string, username: string, newPassword: string | null) =>
    request<AuthUser>('/api/auth/credentials', {
      method: 'POST',
      body: JSON.stringify({
        current_password: currentPassword,
        username,
        new_password: newPassword,
      }),
    }),

  // Cycles
  energyHistory: () =>
    request<{ billing_month: string; amount: string }[]>('/api/cycles/energy-history'),
  listCycles: () => request<string[]>('/api/cycles'),
  getCycle: (month?: string) =>
    request<CycleSummary>(month ? `/api/cycles/${month}` : '/api/cycles/current'),
  updateCycleBase: (
    month: string,
    payload: {
      condo_amount: number;
      internet_amount: number;
      iptu_amount: number;
      water_bill_amount: number;
      bank_fee_amount: number;
      rent_amount: number;
      apartment_fund_fee: number;
      water_fee: number;
    },
  ) =>
    request<CycleSummary>(`/api/cycles/${month}/base`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  updateManualEnergy: (
    month: string,
    payload: { energy_amount: number; energy_due_date?: string | null },
  ) =>
    request<CycleSummary>(`/api/cycles/${month}/energy`, {
      method: 'PUT',
      body: JSON.stringify(payload),
    }),
  addExtraExpense: (month: string, payload: { description: string; amount: number }) =>
    request<CycleSummary>(`/api/cycles/${month}/extras`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  deleteExtraExpense: (month: string, expenseId: number) =>
    request<CycleSummary>(`/api/cycles/${month}/extras/${expenseId}`, {
      method: 'DELETE',
    }),
  triggerEnelSync: (month: string, force = false) =>
    request<EnelSyncLog>(`/api/cycles/${month}/enel-sync?force=${force}`, {
      method: 'POST',
    }),
  uploadEnelPdf: async (month: string, file: File, sendToGroup: boolean): Promise<EnelSyncLog> => {
    const form = new FormData();
    form.append('file', file);
    form.append('send_to_group', String(sendToGroup));
    const res = await fetch(`/api/cycles/${month}/energy-pdf`, {
      method: 'POST',
      credentials: 'include',
      headers: { 'X-Unit': currentUnit.id },
      body: form,
    });
    if (!res.ok) {
      let detail = `Erro ao enviar PDF (${res.status})`;
      try {
        const body = await res.json();
        if (typeof body?.detail === 'string') detail = body.detail;
      } catch {
        // ignore
      }
      throw new ApiError(detail, res.status);
    }
    return (await res.json()) as EnelSyncLog;
  },
  uploadRentBoleto: async (file: File, notify: boolean) => {
    const form = new FormData();
    form.append('file', file);
    form.append('notify', String(notify));
    const res = await fetch('/api/cycles/rent-boleto', {
      method: 'POST',
      credentials: 'include',
      headers: { 'X-Unit': currentUnit.id },
      body: form,
    });
    const body = await res.json().catch(() => ({}));
    if (!res.ok) {
      throw new ApiError(typeof body?.detail === 'string' ? body.detail : `Erro ao enviar boleto (${res.status})`, res.status);
    }
    return body as { status: string; reason: string; billing_month: string; total: string };
  },
  fetchRentBoleto: (notify: boolean) =>
    request<{ status: string; reason: string }>(`/api/cycles/rent-boleto/fetch?notify=${notify}`, { method: 'POST' }),
  setBillPaid: (month: string, kind: string, paid: boolean) =>
    request<{ ok: boolean }>(`/api/cycles/${month}/bills/${kind}`, {
      method: 'PATCH',
      body: JSON.stringify({ paid }),
    }),
  billPdf: async (month: string, kind: string): Promise<Blob> => {
    const res = await fetch(`/api/cycles/${month}/bills/${kind}/pdf`, {
      credentials: 'include',
      headers: { 'X-Unit': currentUnit.id },
    });
    if (!res.ok) throw new ApiError(`Não deu pra abrir o PDF (${res.status})`, res.status);
    return res.blob();
  },
  triggerGroupSummary: (month: string) =>
    request<{ status: string; reason?: string; error?: string }>(
      `/api/cycles/${month}/send-summary?force=true`,
      { method: 'POST' },
    ),
  triggerPrivateReminders: () =>
    request<{ sent: number; skipped: number; failed: number }>(
      '/api/cycles/current/send-reminders',
      { method: 'POST' },
    ),

  // Charges
  updateChargeStatus: (chargeId: number, status: ChargeStatus, note?: string) =>
    request<Charge>(`/api/charges/${chargeId}/status`, {
      method: 'PATCH',
      body: JSON.stringify({ status, note }),
    }),

  // Residents
  listResidents: () => request<Resident[]>('/api/residents'),
  createResident: (payload: {
    name: string;
    nickname?: string;
    phone: string;
    whatsapp_lid?: string | null;
    pix_payer_aliases?: string | null;
    active: boolean;
  }) =>
    request<Resident>('/api/residents', {
      method: 'POST',
      body: JSON.stringify(payload),
    }),
  updateResident: (
    id: number,
    payload: Partial<{
      name: string;
      nickname: string;
      phone: string;
      whatsapp_lid: string | null;
      pix_payer_aliases: string | null;
      active: boolean;
    }>,
  ) =>
    request<Resident>(`/api/residents/${id}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    }),

  // Receipts
  listReceipts: (status?: string) =>
    request<PixReceipt[]>(status ? `/api/receipts?status=${encodeURIComponent(status)}` : '/api/receipts'),
  reviewReceipt: (
    receiptId: number,
    payload: { approve: boolean; resident_id?: number | null; charge_id?: number | null; note?: string },
  ) =>
    request<PixReceipt>(`/api/receipts/${receiptId}/review`, {
      method: 'POST',
      body: JSON.stringify(payload),
    }),

  // Logs
  listNotificationLogs: () => request<NotificationLog[]>('/api/logs/notifications'),
  listEnelLogs: () => request<EnelSyncLog[]>('/api/logs/enel'),
  listAuditLogs: () => request<AuditLog[]>('/api/logs/audit'),
};

export function formatBRL(value: string | number | null | undefined): string {
  if (value === null || value === undefined || value === '') return '—';
  const num = typeof value === 'number' ? value : Number(value);
  if (Number.isNaN(num)) return '—';
  return num.toLocaleString('pt-BR', { style: 'currency', currency: 'BRL' });
}

export function formatDateBR(isoDate: string | null | undefined): string {
  if (!isoDate) return '—';
  const parts = isoDate.slice(0, 10).split('-');
  if (parts.length !== 3) return isoDate;
  return `${parts[2]}/${parts[1]}/${parts[0]}`;
}

export function formatDateTimeBR(iso: string | null | undefined): string {
  if (!iso) return '—';
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleString('pt-BR', {
    day: '2-digit',
    month: '2-digit',
    hour: '2-digit',
    minute: '2-digit',
  });
}

export function formatMonthLabel(ym: string): string {
  const [year, month] = ym.split('-').map(Number);
  if (!year || !month) return ym;
  const d = new Date(year, month - 1, 1);
  const label = d.toLocaleDateString('pt-BR', { month: 'long', year: 'numeric' });
  return label.charAt(0).toUpperCase() + label.slice(1);
}

export function formatMonthShort(ym: string): string {
  const [year, month] = ym.split('-').map(Number);
  if (!year || !month) return ym;
  const label = new Date(year, month - 1, 1).toLocaleDateString('pt-BR', { month: 'short' });
  return `${label.charAt(0).toUpperCase()}${label.slice(1).replace('.', '')}/${String(year).slice(2)}`;
}

export function shiftMonth(ym: string, delta: number): string {
  const [year, month] = ym.split('-').map(Number);
  const d = new Date(year, month - 1 + delta, 1);
  const y = d.getFullYear();
  const m = String(d.getMonth() + 1).padStart(2, '0');
  return `${y}-${m}`;
}
