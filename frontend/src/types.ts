export interface AuthUser {
  username: string;
  authenticated: boolean;
  token?: string | null;
  unit: string;
  locked: boolean;
}

export interface Resident {
  id: number;
  name: string;
  nickname: string | null;
  phone: string;
  whatsapp_lid: string | null;
  pix_payer_aliases: string | null;
  active: boolean;
  created_at: string;
  updated_at: string;
}

export type ChargeStatus = 'pendente' | 'em_analise' | 'divergente' | 'pago';

export interface Charge {
  id: number;
  cycle_id: number;
  resident_id: number;
  resident_name: string;
  resident_phone: string;
  resident_active: boolean;
  charge_type: 'dia_5' | 'energia_dia_10';
  base_share_amount: string;
  extra_fees_amount: string;
  total_amount: string;
  due_date: string;
  status: ChargeStatus;
  paid_at: string | null;
  paid_via: string | null;
  notes: string | null;
  updated_at: string;
}

export interface EnelSyncLog {
  id: number;
  cycle_id: number | null;
  status: string;
  amount_found: string | null;
  due_date_found: string | null;
  reason: string;
  diagnostic_path: string | null;
  created_at: string;
}

export interface ExtraExpense {
  id: number;
  cycle_id: number;
  description: string;
  amount: string;
  created_at: string;
}

export interface Bill {
  kind: 'rent' | 'energy';
  amount: string;
  due_date: string | null;
  code: string | null;
  has_pdf: boolean;
  paid_at: string | null;
}

export interface CycleSummary {
  id: number;
  billing_month: string;
  reference_month: string;
  condo_amount: string;
  internet_amount: string;
  iptu_amount: string;
  water_bill_amount: string;
  bank_fee_amount: string;
  rent_amount: string;
  extra_expenses_total: string;
  extra_expenses: ExtraExpense[];
  base_total: string;
  apartment_fund_fee: string;
  water_fee: string;
  day5_base_share: string | null;
  day5_total_per_resident: string | null;
  energy_amount: string | null;
  energy_source: 'none' | 'enel_email' | 'manual_pdf' | 'manual';
  energy_due_date: string | null;
  energy_manual_override: boolean;
  energy_per_resident: string | null;
  active_residents_count: number;
  pix_display_key: string;
  pix_display_recipient: string;
  stats: {
    total_expected: string;
    total_paid: string;
    total_pending: string;
    day5_paid_count: number;
    day5_total_count: number;
    energy_paid_count: number;
    energy_total_count: number;
    attention_count: number;
  };
  charges: Charge[];
  latest_enel_log: EnelSyncLog | null;
  bills: Bill[];
}

export interface PixReceipt {
  id: number;
  cycle_id: number | null;
  resident_id: number | null;
  resident_name: string | null;
  suggested_resident_id: number | null;
  suggested_resident_name: string | null;
  charge_id: number | null;
  evolution_message_id: string | null;
  sender_phone: string;
  media_type: string;
  is_valid_pix: boolean;
  extracted_amount: string | null;
  extracted_payer_name: string | null;
  extracted_recipient: string | null;
  extracted_recipient_doc: string | null;
  extracted_key: string | null;
  extracted_institution: string | null;
  extracted_account: string | null;
  transaction_e2e_id: string | null;
  validation_status: 'approved' | 'em_analise' | 'divergente' | 'ignored';
  divergence_reasons: string[];
  raw_text_preview: string;
  reviewed_by: string | null;
  reviewed_at: string | null;
  created_at: string;
}

export interface NotificationLog {
  id: number;
  cycle_id: number | null;
  charge_id: number | null;
  resident_id: number | null;
  notification_type: string;
  target_jid: string;
  sent_date: string;
  message_preview: string;
  status: string;
  error_detail: string | null;
  created_at: string;
}

export interface AuditLog {
  id: number;
  entity_type: string;
  entity_id: number;
  action: string;
  actor: string;
  before_json: string | null;
  after_json: string | null;
  note: string | null;
  created_at: string;
}
