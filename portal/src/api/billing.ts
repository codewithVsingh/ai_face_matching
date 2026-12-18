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
  features?: string[]
  cull_allowance?: number | null
  message_allowance?: number | null
  gallery_days?: number | null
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
  /** 22.5 */
  features?: string[]
  feature_labels?: Record<string, string>
  event_addons?: Record<'keepsake' | 'sponsor', { label: string; price_paise: number }>
  gateway: GatewayState
  /** 22.4: automatic payment of the plan */
  autopay?: AutopayState
  autopay_ask_above_paise?: number
  billing_profile_complete: boolean
  supplier_certified: boolean
  can_manage: boolean
}

export type PaymentChannel = 'gateway' | 'bank' | 'upi' | 'cash' | 'cheque' | 'card' | 'other'
export type OfflinePaymentChannel = Exclude<PaymentChannel, 'gateway'>

export type PaymentDetails = {
  channel?: PaymentChannel
  reference?: string
  received_on?: string
  payer_name?: string
  payer_contact?: string
  bank_name?: string
  transfer_mode?: 'IMPS' | 'NEFT' | 'RTGS' | 'SWIFT' | 'Wire'
  account_last4?: string
  upi_id?: string
  upi_app?: string
  cheque_number?: string
  cheque_date?: string
  branch?: string
  card_network?: string
  card_last4?: string
  custom_method?: string
  notes?: string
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
  payment_channel?: PaymentChannel | null
  payment_ref?: string | null
  payment_details?: PaymentDetails | null
  collected_by?: string | null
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
  | { kind: 'subscription'; plan: string; cycle: CycleKey; extra_frames?: number; extra_seats?: number; autopay?: boolean }
  | { kind: 'addon'; addon: 'frames' | 'seats'; qty: number }
  | { kind: 'pass'; sku: string }
  | { kind: 'event_addon'; addon: 'keepsake' | 'sponsor'; event_id: string }

export type ManualLineInput = { description: string; quantity: number; unit_paise: number }

export type OfflinePaymentMetaInput = {
  channel: OfflinePaymentChannel
  reference?: string
  received_on?: string
  payer_name?: string
  payer_contact?: string
  bank_name?: string
  transfer_mode?: 'IMPS' | 'NEFT' | 'RTGS' | 'SWIFT' | 'Wire'
  account_last4?: string
  upi_id?: string
  upi_app?: string
  cheque_number?: string
  cheque_date?: string
  branch?: string
  card_network?: string
  card_last4?: string
  custom_method?: string
  notes?: string
}

export type RecordPaymentBody = (
  | CheckoutBody
  | { kind: 'manual'; lines: ManualLineInput[] }
) &
  OfflinePaymentMetaInput & {
    collect_now?: boolean
    reason: string
  }

export type MarkPaidBody = OfflinePaymentMetaInput & {
  reference: string
  reason: string
}

export type AdminInvoiceSummary = {
  total_collected_paise: number
  paid_this_month_paise: number
  offline_count: number
  offline_collected_paise: number
  paid_count: number
  open_count: number
  open_paise: number
}

export type AdminInvoiceRow = Omit<Invoice, 'lines' | 'customer' | 'supplier'> & {
  org_id?: string
  org_name?: string
  description?: string
  payer_name?: string | null
}

export type AdminInvoiceDetail = Invoice & {
  org_id: string
  org_name: string | null
  collected_by_email?: string | null
  collected_by_name?: string | null
  /** 22.4 */
  credited_paise?: number
  refundable_paise?: number
  refunds?: { amount_paise: number; state: 'pending' | 'processed' | 'failed'; created_at: string }[]
}

export type CheckoutOut = {
  invoice: Invoice
  checkout: CheckoutWindow
}

export type CheckoutWindow = {
  kind: 'simulated' | 'razorpay'
  /** a one-off payment has an order; automatic payment has a subscription */
  order_ref?: string
  subscription_ref?: string
  key_id?: string
  amount_paise?: number
}

export type AutopayState = {
  state: 'off' | 'active' | 'retrying' | 'halted'
  amount_paise: number | null
  cycle: CycleKey | null
  plan_key: string | null
  next_charge_at: string | null
  simulated: boolean
}

const base = (org: string) => `/api/workspaces/${org}/billing`

export const billingApi = {
  overview: (org: string) => api<BillingOverview>(base(org)),
  profile: (org: string) => api<BillingProfile>(`${base(org)}/profile`),
  saveProfile: (org: string, b: Partial<BillingProfile>) => api<BillingProfile>(`${base(org)}/profile`, { method: 'PUT', json: b }),
  checkout: (org: string, b: CheckoutBody) => api<CheckoutOut>(`${base(org)}/checkout`, { method: 'POST', json: b }),
  simulate: (org: string, invoiceId: string, outcome: 'paid' | 'failed') =>
    api<{ result: string; invoice: Invoice }>(`${base(org)}/simulate/${invoiceId}`, { method: 'POST', json: { outcome } }),
  confirm: (org: string, b: { invoice_id?: string; subscription_ref?: string; payment_ref: string; signature: string }) =>
    api<{ state: 'paid' | 'waiting' | 'authorised'; invoice?: Invoice }>(`${base(org)}/checkout/confirm`, { method: 'POST', json: b }),
  autopayOn: (org: string) => api<{ checkout: CheckoutWindow; first_charge_at: string }>(`${base(org)}/autopay/on`, { method: 'POST' }),
  autopayOff: (org: string) => api<AutopayState>(`${base(org)}/autopay/off`, { method: 'POST' }),
  autopaySimulate: (org: string, event: 'authenticated' | 'charged' | 'halted', subscriptionRef?: string) =>
    api<{ result: string }>(`${base(org)}/autopay/simulate`, { method: 'POST', json: { event, subscription_ref: subscriptionRef } }),
  cancel: (org: string) => api<{ cancel_at_period_end: boolean }>(`${base(org)}/cancel`, { method: 'POST' }),
  resume: (org: string) => api<{ cancel_at_period_end: boolean }>(`${base(org)}/resume`, { method: 'POST' }),
  activatePass: (org: string, passId: string, eventId: string) =>
    api<PassOut>(`${base(org)}/passes/${passId}/activate`, { method: 'POST', json: { event_id: eventId } }),
  askDarkroom: (org: string, b: { contact_name: string; email: string; phone?: string; message: string }) => api<{ status: string }>(`${base(org)}/darkroom`, { method: 'POST', json: b }),
  invoices: (org: string) => api<InvoiceRow[]>(`${base(org)}/invoices`),
  invoicesPaged: async (org: string, offset = 0, limit = 15): Promise<{ total: number; items: InvoiceRow[] }> => {
    const res = await api<InvoiceRow[] | { total: number; items: InvoiceRow[] }>(
      `${base(org)}/invoices?paginated=true&offset=${offset}&limit=${limit}`,
    )
    return Array.isArray(res) ? { total: res.length, items: res.slice(offset, offset + limit) } : res
  },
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
  users_total?: number
  users_active?: number
  users_verified?: number
  users_by_account_type?: Record<string, number>
  storage_original_bytes?: number
  storage_total_bytes?: number
  storage_provider?: string
  storage_cap_bytes?: number | null
  storage_free_bytes?: number | null
  storage_used_pct?: number | null
  workers_online?: number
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
  storage_original_bytes?: number
  storage_total_bytes?: number
  storage_quota_bytes?: number | null
}
export type AdminWorkspaceMember = {
  user_id: string
  name: string
  email: string
  account_type: string | null
  is_active: boolean
  email_verified: boolean
  role: string
  role_label: string
  granted_permissions: string[]
  effective_permissions_count: number
  event_assignments_count: number
  joined_at: string
}
export type AdminDetail = AdminRow & {
  suspended_at: string | null
  suspended_reason: string | null
  storage_quota_bytes: number | null
  storage?: {
    original_bytes: number
    preview_bytes: number
    small_bytes: number
    export_bytes: number
    reserved_bytes: number
    total_bytes: number
    charged_bytes: number
    available_bytes: number | null
    quota_bytes: number | null
    pending_uploads: number
  }
  events_breakdown?: { active: number; archived: number; galleries: number }
  processing?: { queued: number; leased: number; failed: number; quarantined_assets: number; faces_indexed: number }
  ai_30d?: { calls: number; prompt_tokens: number; completion_tokens: number }
  invitations_pending?: number
  members?: AdminWorkspaceMember[]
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
export type AdminUserRow = {
  id: string
  email: string
  display_name: string
  account_type: string | null
  can_create_workspace: boolean
  is_active: boolean
  email_verified: boolean
  is_platform_admin: boolean
  created_at: string
  workspaces_count: number
  roles: string[]
  active_sessions_count: number
}
export type AdminUserSummary = {
  total: number
  active: number
  disabled: number
  verified: number
  admins: number
  by_account_type: Record<string, number>
}
export type AdminUserMembership = {
  org_id: string
  org_name: string
  plan_key: string
  plan_name: string
  suspended: boolean
  role: string
  role_label: string
  granted_permissions: string[]
  effective_permissions: string[]
  event_assignments_count: number
  joined_at: string
}
export type AdminUserStorage = {
  files_count: number
  trashed_files_count: number
  original_bytes: number
  preview_bytes: number
  small_bytes: number
  export_bytes: number
  reserved_bytes: number
  trashed_bytes: number
  total_bytes: number
  by_backend: Record<string, number>
}
export type AdminUserDetail = {
  id: string
  email: string
  display_name: string
  account_type: string | null
  can_create_workspace: boolean
  is_active: boolean
  email_verified: boolean
  email_verified_at: string | null
  is_platform_admin: boolean
  created_at: string
  active_sessions_count: number
  memberships: AdminUserMembership[]
  storage?: AdminUserStorage
  admin_actions: { at: string; action: string; reason: string | null; actor: string }[]
}
export type AdminOperations = {
  workers: { worker_id: string; started_at: string; seen_at: string; online: boolean }[]
  queue: {
    states?: Record<string, Record<string, number>>
    oldest_queued_at?: string | null
    durations_p50_s?: number | null
    durations_p95_s?: number | null
    succeeded_timed?: number
    retried_jobs?: number
    failures?: Record<string, number>
    quarantined_assets: number
  }
  mail: {
    configured: boolean
    problem: string | null
    by_state: Record<string, number>
    failures: Record<string, number>
  }
  storage: {
    by_backend_kind: { backend: string; kind: string; objects: number; bytes: number }[]
    pending_tombstones: number
    active_exports: number
  }
  desktop_devices: { active: number; revoked: number }
}
export type AdminAuditRow = {
  id: number
  at: string
  action: string
  object_type: string | null
  object_id: string | null
  org_id: string | null
  org_name: string | null
  actor_email: string | null
  reason: string | null
}
export type AdminStorageProvider = {
  id: string
  label: string
  is_default: boolean
  configured: boolean
  disabled: boolean
  bucket: string | null
  region: string | null
  cap_bytes: number | null
  cap_is_default: boolean
  free_bytes: number | null
  used_pct: number | null
  /** How full the machine's disk is (local storage only): other files count too. */
  disk_used_pct?: number | null
  alert_level: 'ok' | 'warn' | 'critical' | null
  disk: { total_bytes: number; used_bytes: number; free_bytes: number } | null
  original_bytes: number
  preview_bytes: number
  small_bytes: number
  export_bytes: number
  reserved_bytes: number
  trashed_bytes: number
  live_objects: number
  trashed_objects: number
  total_bytes: number
}
export type AdminStoragePoint = {
  period: string
  bytes_added: number
  files_added: number
}
export type AdminStorageOverview = {
  summary: {
    total_used_bytes: number
    total_original_bytes: number
    total_derivative_bytes: number
    total_export_bytes: number
    total_reserved_bytes: number
    total_trashed_bytes: number
    total_objects: number
    host_disk_free_bytes: number | null
    downloads_30d: number
    exports_30d_bytes: number
    default_provider: string
  }
  providers: AdminStorageProvider[]
  series: {
    daily_30d: AdminStoragePoint[]
    monthly_12m: AdminStoragePoint[]
  }
}
export type AdminStorageUserRow = AdminUserStorage & {
  user_id: string | null
  display_name: string
  email: string
  account_type: string | null
  is_platform_admin: boolean
  is_active: boolean
  share_pct: number
}
export type AdminPlan = PlanOut & { active: boolean; sort?: number; message_allowance?: number | null }
export type DarkroomRow = { id: string; org_id: string; org_name: string; contact_name: string; email: string; phone: string | null; message: string; created_at: string; handled_at: string | null }
export type PlatformSettings = {
  supplier_name: string | null
  supplier_gstin: string | null
  supplier_address: string | null
  sac_code: string | null
  invoice_footer: string | null
  grace_days: number
  free_workspace_limit?: number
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
  org_name?: string | null
}

const A = '/api/admin'
const post = <T,>(path: string, json: unknown) => api<T>(`${A}${path}`, { method: 'POST', json })

function qs(params: Record<string, string | number | boolean | undefined>): string {
  const sp = new URLSearchParams()
  for (const [k, v] of Object.entries(params)) {
    if (v !== undefined && v !== '') sp.set(k, String(v))
  }
  return sp.toString()
}

export const adminApi = {
  overview: () => api<AdminOverview>(`${A}/overview`),
  workspaces: (q: string, offset = 0, opts?: { plan?: string; suspended?: string; sort?: string; limit?: number }) =>
    api<{ items: AdminRow[]; total: number }>(
      `${A}/workspaces?${qs({
        q: q || undefined,
        plan: opts?.plan || undefined,
        suspended: opts?.suspended || undefined,
        sort: opts?.sort || undefined,
        offset,
        limit: opts?.limit,
      })}`,
    ),
  workspace: (id: string) => api<AdminDetail>(`${A}/workspaces/${id}`),
  changePlan: (id: string, b: { plan: string; cycle?: CycleKey | null; period_months?: number | null; reason: string }) => post<AdminRow>(`/workspaces/${id}/plan`, b),
  setLimits: (id: string, b: { frames?: number; events?: number; seats?: number; storage_bytes?: number; clear?: string[]; reason: string }) =>
    post<AdminRow>(`/workspaces/${id}/limits`, b),
  extend: (id: string, b: { days: number; reason: string }) => post<AdminRow>(`/workspaces/${id}/extend`, b),
  grantPass: (id: string, b: { sku: string; reason: string }) => post<{ granted: number }>(`/workspaces/${id}/passes`, b),
  suspend: (id: string, reason: string) => post<AdminRow>(`/workspaces/${id}/suspend`, { reason }),
  unsuspend: (id: string, reason: string) => post<AdminRow>(`/workspaces/${id}/unsuspend`, { reason }),
  recordPayment: (id: string, b: RecordPaymentBody) => post<AdminInvoiceDetail>(`/workspaces/${id}/record-payment`, b),
  markPaid: (invoiceId: string, b: MarkPaidBody) => post<AdminInvoiceDetail>(`/invoices/${invoiceId}/mark-paid`, b),
  voidInvoice: (invoiceId: string, reason: string) => post<AdminInvoiceDetail>(`/invoices/${invoiceId}/void`, { reason }),
  creditNote: (invoiceId: string, reason: string, amountPaise?: number) =>
    post<AdminInvoiceDetail>(`/invoices/${invoiceId}/credit-note`, { reason, ...(amountPaise ? { amount_paise: amountPaise } : {}) }),
  refundInvoice: (invoiceId: string, reason: string, amountPaise?: number) =>
    post<{ state: 'pending' | 'processed' | 'failed'; amount_paise: number }>(`/invoices/${invoiceId}/refund`, { reason, ...(amountPaise ? { amount_paise: amountPaise } : {}) }),
  invoice: (invoiceId: string) => api<AdminInvoiceDetail>(`${A}/invoices/${invoiceId}`),
  invoices: (params?: string | { org_id?: string; q?: string; state?: string; channel?: string; kind?: string; offset?: number; limit?: number }, offsetArg = 0) => {
    const p =
      typeof params === 'string' || params === undefined
        ? { state: params || undefined, offset: offsetArg }
        : params
    return api<{ items: AdminInvoiceRow[]; total: number; summary?: AdminInvoiceSummary }>(`${A}/invoices?${qs(p)}`)
  },
  plans: () => api<AdminPlan[]>(`${A}/plans`),
  darkroom: () => api<DarkroomRow[]>(`${A}/darkroom`),
  darkroomHandled: (id: string) => post<{ status: string }>(`/darkroom/${id}/handled`, {}),
  editPlan: (key: string, b: { name: string; frame_limit: number | null; event_limit: number | null; seat_limit: number | null; message_allowance: number | null; features?: string[] | null; cull_allowance?: number | null; gallery_days?: number | null; prices: Record<string, number>; active: boolean; reason: string }) =>
    api<{ key: string }>(`${A}/plans/${key}`, { method: 'PUT', json: b }),
  settings: () => api<PlatformSettings>(`${A}/settings`),
  saveSettings: (b: Partial<PlatformSettings> & { reason: string }) => api<PlatformSettings>(`${A}/settings`, { method: 'PUT', json: b }),
  webhooks: () => api<WebhookRow[]>(`${A}/webhooks`),
  webhooksPaged: async (params: { q?: string; provider?: string; state?: string; offset?: number; limit?: number }) => {
    const res = await api<WebhookRow[] | { total: number; items: WebhookRow[] }>(
      `${A}/webhooks?${qs({ paginated: true, ...params })}`,
    )
    const offset = params.offset ?? 0
    const limit = params.limit ?? 25
    return Array.isArray(res) ? { total: res.length, items: res.slice(offset, offset + limit) } : res
  },
  users: (params: { q?: string; account_type?: string; status?: string; verified?: string; role?: string; offset?: number; limit?: number }) =>
    api<{ total: number; summary: AdminUserSummary; items: AdminUserRow[] }>(`${A}/users?${qs(params)}`),
  user: (id: string) => api<AdminUserDetail>(`${A}/users/${id}`),
  setUserAccountType: (id: string, b: { account_type: 'photographer' | 'studio' | 'organizer'; reason: string }) =>
    post<{ id: string; account_type: string; can_create_workspace: boolean }>(`/users/${id}/account-type`, b),
  setUserStatus: (id: string, b: { is_active: boolean; reason: string }) =>
    post<{ id: string; is_active: boolean }>(`/users/${id}/status`, b),
  operations: () => api<AdminOperations>(`${A}/operations`),
  audit: (params: { q?: string; offset?: number; limit?: number }) =>
    api<{ total: number; items: AdminAuditRow[] }>(`${A}/audit?${qs(params)}`),
  storage: () => api<AdminStorageOverview>(`${A}/storage`),
  saveStorageCaps: (b: { caps: Record<string, number | null>; reason: string }) =>
    api<{ storage_caps: Record<string, number | null> }>(`${A}/storage/caps`, { method: 'PUT', json: b }),
  storageUsers: (params: { q?: string; sort?: string; offset?: number; limit?: number }) =>
    api<{ total: number; platform_total_bytes: number; items: AdminStorageUserRow[] }>(`${A}/storage/users?${qs(params)}`),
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
