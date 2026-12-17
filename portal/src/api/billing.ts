import { api } from './http'

/** Phase 22: plans, checkout, invoices, platform administration, e-mail confirmation and password reset, the
 *  approval queue and the saved poster design. Types mirror `backend/app/api/billing.py`, `admin.py`,
 *  `account_mail.py` and `event_review.py`. Money is whole paise; the page turns it into rupees. */

export type CycleKey = 'monthly' | 'quarterly' | 'half_yearly' | 'annual'

export type PlanOut = {
  key: string
  name: string
  kind: 'free' | 'paid' | 'custom' | 'legacy'
  frame_limit: number | null
  event_limit: number | null
  seat_limit: number | null
  prices: Partial<Record<CycleKey, number>>
}

export type PassState = 'unused' | 'active' | 'ended' | 'expired'
export type PassOut = {
  id: string
  kind: string
  frames: number
  valid_days: number
  state: PassState
  activate_by: string
  activated_at: string | null
  expires_at: string | null
  event_id: string | null
  event_name: string | null
  frames_used: number | null
}

export type GatewayState = { provider: 'none' | 'fake' | 'razorpay'; available: boolean; mode: 'off' | 'simulated' | 'live' }

export type BillingOverview = {
  current: {
    plan_key: string
    plan_name: string
    state: 'founders' | 'active' | 'past_due' | 'expired' | 'canceled'
    cycle: CycleKey | null
    period_end: string | null
    grace_until: string | null
    cancel_at_period_end: boolean
    complimentary: boolean
    suspended: boolean
    degraded: boolean
    extra_frames: number
    extra_seats: number
  }
  limits: { frames: number | null; events: number | null; seats: number | null }
  usage: { frames_used: number; events_used: number; seats_used: number; storage_bytes?: number }
  plans: PlanOut[]
  cycles: { key: CycleKey; label: string; months: number }[]
  passes: PassOut[]
  pass_skus: { sku: string; label: string; count: number; frames: number; valid_days: number; price_paise: number }[]
  addons: { frames: { unit: number; month_paise: number }; seats: { unit: number; month_paise: number } }
  gst_percent: number
  gateway: GatewayState
  billing_profile_complete: boolean
  supplier_certified: boolean
  can_manage: boolean
}

export type InvoiceLine = { description: string; quantity: number; unit_paise: number; amount_paise: number }
export type InvoiceParty = { name?: string | null; gstin?: string | null; address?: string | null; state_code?: string | null; email?: string | null }
export type Invoice = {
  id: string
  number: string | null
  series: 'INV' | 'CN'
  kind: string
  state: 'open' | 'paid' | 'void' | 'credited'
  lines: InvoiceLine[]
  subtotal_paise: number
  cgst_paise: number
  sgst_paise: number
  igst_paise: number
  total_paise: number
  customer: InvoiceParty | null
  supplier: InvoiceParty | null
  paid_at: string | null
  paid_method: string | null
  created_at: string
  credit_note_of: string | null
  reason: string | null
  simulated?: boolean
  review_note?: string | null
  gst_percent?: number
}

/** One row of an invoice list: no line items or addresses, only a one-line description. */
export type InvoiceRow = Omit<Invoice, 'lines' | 'customer' | 'supplier'> & { description: string }

export type BillingProfile = { legal_name: string | null; gstin: string | null; address: string | null; state_code: string | null; billing_email: string | null }

export type CheckoutBody =
  | { kind: 'subscription'; plan: string; cycle: CycleKey; extra_frames?: number; extra_seats?: number }
  | { kind: 'addon'; addon: 'frames' | 'seats'; qty: number }
  | { kind: 'pass'; sku: string }

export type CheckoutOut = {
  invoice: Invoice
  checkout: { kind: 'simulated' | 'razorpay'; order_ref: string; key_id?: string }
}

const base = (org: string) => `/api/workspaces/${org}/billing`

export const billingApi = {
  overview: (org: string) => api<BillingOverview>(base(org)),
  profile: (org: string) => api<BillingProfile>(`${base(org)}/profile`),
  saveProfile: (org: string, b: Partial<BillingProfile>) => api<BillingProfile>(`${base(org)}/profile`, { method: 'PUT', json: b }),
  checkout: (org: string, b: CheckoutBody) => api<CheckoutOut>(`${base(org)}/checkout`, { method: 'POST', json: b }),
  simulate: (org: string, invoiceId: string, outcome: 'paid' | 'failed') =>
    api<{ result: string; invoice: Invoice }>(`${base(org)}/simulate/${invoiceId}`, { method: 'POST', json: { outcome } }),
  cancel: (org: string) => api<{ cancel_at_period_end: boolean }>(`${base(org)}/cancel`, { method: 'POST' }),
  resume: (org: string) => api<{ cancel_at_period_end: boolean }>(`${base(org)}/resume`, { method: 'POST' }),
  activatePass: (org: string, passId: string, eventId: string) =>
    api<PassOut>(`${base(org)}/passes/${passId}/activate`, { method: 'POST', json: { event_id: eventId } }),
  invoices: (org: string) => api<InvoiceRow[]>(`${base(org)}/invoices`),
  invoice: (org: string, id: string) => api<Invoice>(`${base(org)}/invoices/${id}`),
}

// ---- platform administration -------------------------------------------------------------------------
export type AdminOverview = {
  workspaces: number
  suspended: number
  by_plan: Record<string, number>
  by_state: Record<string, number>
  mrr_paise_estimate: number
  paid_this_month_paise: number
  open_orders: number
  gateway: { provider: string; available: boolean }
  note: string
}
export type AdminRow = {
  id: string
  name: string
  created_at: string
  owners: { name: string; email: string; verified: boolean }[]
  plan_key: string
  plan_name: string
  state: string
  period_end: string | null
  suspended: boolean
  frames_used: number
  events_used: number
  seats_used: number
  frame_limit: number | null
}
export type AdminDetail = AdminRow & {
  suspended_at: string | null
  suspended_reason: string | null
  storage_quota_bytes: number | null
  subscription: {
    cycle: CycleKey | null
    grace_until: string | null
    complimentary: boolean
    cancel_at_period_end: boolean
    overrides: Record<string, number>
    extra_frames: number
    extra_seats: number
    period_start: string | null
  } | null
  billing_profile: { legal_name: string | null; gstin: string | null; state_code: string | null } | null
  passes: { id: string; kind: string; frames: number; activated_at: string | null; expires_at: string | null; event_id: string | null; active: boolean }[]
  invoices: Omit<Invoice, 'lines' | 'customer' | 'supplier'>[]
  admin_actions: { at: string; action: string; reason: string | null; actor: string }[]
  photo_count: number
  event_count: number
}
export type AdminPlan = PlanOut & { active: boolean; sort?: number }
export type PlatformSettings = {
  supplier_name: string | null
  supplier_gstin: string | null
  supplier_address: string | null
  sac_code: string | null
  invoice_footer: string | null
  grace_days: number
  supplier_state_code?: string | null
}
export type WebhookRow = {
  id: string
  provider: string
  event_id: string
  kind: string | null
  state: string
  note: string | null
  amount_paise: number | null
  received_at: string
  org_id: string | null
}

const A = '/api/admin'
const post = <T,>(path: string, json: unknown) => api<T>(`${A}${path}`, { method: 'POST', json })

export const adminApi = {
  overview: () => api<AdminOverview>(`${A}/overview`),
  workspaces: (q: string, offset = 0) =>
    api<{ items: AdminRow[]; total: number }>(`${A}/workspaces?${new URLSearchParams({ ...(q ? { q } : {}), offset: String(offset) })}`),
  workspace: (id: string) => api<AdminDetail>(`${A}/workspaces/${id}`),
  changePlan: (id: string, b: { plan: string; cycle?: CycleKey | null; period_months?: number | null; reason: string }) => post<AdminRow>(`/workspaces/${id}/plan`, b),
  setLimits: (id: string, b: { frames?: number; events?: number; seats?: number; storage_bytes?: number; clear?: string[]; reason: string }) =>
    post<AdminRow>(`/workspaces/${id}/limits`, b),
  extend: (id: string, b: { days: number; reason: string }) => post<AdminRow>(`/workspaces/${id}/extend`, b),
  grantPass: (id: string, b: { sku: string; reason: string }) => post<{ granted: number }>(`/workspaces/${id}/passes`, b),
  suspend: (id: string, reason: string) => post<AdminRow>(`/workspaces/${id}/suspend`, { reason }),
  unsuspend: (id: string, reason: string) => post<AdminRow>(`/workspaces/${id}/unsuspend`, { reason }),
  recordPayment: (id: string, b: CheckoutBody & { reference: string; reason: string }) => post<Invoice>(`/workspaces/${id}/record-payment`, b),
  markPaid: (invoiceId: string, b: { reference: string; reason: string }) => post<Invoice>(`/invoices/${invoiceId}/mark-paid`, b),
  creditNote: (invoiceId: string, reason: string) => post<Invoice>(`/invoices/${invoiceId}/credit-note`, { reason }),
  invoices: (state?: string, offset = 0) =>
    api<{ items: (Invoice & { org_id?: string; org_name?: string })[]; total: number }>(
      `${A}/invoices?${new URLSearchParams({ ...(state ? { state } : {}), offset: String(offset) })}`,
    ),
  plans: () => api<AdminPlan[]>(`${A}/plans`),
  editPlan: (key: string, b: { name: string; frame_limit: number | null; event_limit: number | null; seat_limit: number | null; prices: Record<string, number>; active: boolean; reason: string }) =>
    api<{ key: string }>(`${A}/plans/${key}`, { method: 'PUT', json: b }),
  settings: () => api<PlatformSettings>(`${A}/settings`),
  saveSettings: (b: Partial<PlatformSettings> & { reason: string }) => api<PlatformSettings>(`${A}/settings`, { method: 'PUT', json: b }),
  webhooks: () => api<WebhookRow[]>(`${A}/webhooks`),
}

// ---- e-mail confirmation and password reset ----------------------------------------------------------
export const accountMailApi = {
  sendVerification: () => api<{ status: string; mail_configured?: boolean }>('/api/auth/verify-email/send', { method: 'POST' }),
  verify: (token: string) => api<{ status: string }>('/api/auth/verify-email', { method: 'POST', json: { token } }),
  forgot: (email: string) => api<{ status: string; mail_configured: boolean }>('/api/auth/forgot-password', { method: 'POST', json: { email } }),
  reset: (token: string, new_password: string) => api('/api/auth/reset-password', { method: 'POST', json: { token, new_password } }),
}

// ---- approval queue and poster design ----------------------------------------------------------------
export type ReviewItem = { id: string; filename: string; thumb_url: string; uploaded_by: string | null; uploaded_at: string; status: string }
export type ReviewState = { enabled: boolean; pending: number; items: ReviewItem[] }

export const reviewApi = {
  state: (eventId: string) => api<ReviewState>(`/api/events/${eventId}/review`),
  approve: (eventId: string, b: { ids?: string[]; all?: boolean }) => api<{ approved: number; pending: number }>(`/api/events/${eventId}/review/approve`, { method: 'POST', json: b }),
  reject: (eventId: string, b: { ids?: string[]; all?: boolean }) => api<{ rejected: number; pending: number }>(`/api/events/${eventId}/review/reject`, { method: 'POST', json: b }),
}

export type PosterTemplate = 'photo' | 'focus' | 'color' | 'frame' | 'stripe' | 'minimal'
export type PosterSize = 'a4' | 'a5' | 'a6' | 'sticker' | 'story'
export type PosterFontId = 'system' | 'playfair' | 'cormorant' | 'oswald' | 'source_serif' | 'inter'
export type PosterDesign = {
  template: PosterTemplate
  size: PosterSize
  headline: string
  subline: string
  accent: string | null
  font: PosterFontId
  show_photo: boolean
  show_studio: boolean
  show_date: boolean
  show_place: boolean
  background_asset_id: string | null
}

export const posterApi = {
  get: (eventId: string) => api<{ design: PosterDesign | null }>(`/api/events/${eventId}/poster-design`),
  save: (eventId: string, d: PosterDesign) => api<{ design: PosterDesign }>(`/api/events/${eventId}/poster-design`, { method: 'PUT', json: d }),
}
