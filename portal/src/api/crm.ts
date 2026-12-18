import { api } from './http'

/** Studio CRM: types and calls. Money is always whole minor units (paise, cents); `qty_x100` is hundredths of a unit and tax / discount are basis points. */

export type Stage = 'new' | 'contacted' | 'quoted' | 'won' | 'lost'
export type ContactKind = 'person' | 'company' | 'vendor' | 'freelancer'
export type DocKind = 'quote' | 'contract' | 'invoice'
export type DocState = 'draft' | 'issued' | 'void'
export type InvoiceStatus = 'draft' | 'unpaid' | 'part_paid' | 'paid' | 'overdue' | 'void'

export type CrmSettings = {
  currency: string
  currency_locked: boolean
  currencies: { code: string; decimals: number }[]
  default_tax_bp: number
  payment_terms_days: number
  quote_valid_days: number
  quote_prefix: string
  contract_prefix: string
  invoice_prefix: string
  next_quote: number
  next_contract: number
  next_invoice: number
  payment_instructions: string
  invoice_terms: string
}
export type CrmSettingsPatch = Partial<
  Pick<CrmSettings, 'currency' | 'default_tax_bp' | 'payment_terms_days' | 'quote_valid_days' | 'quote_prefix' | 'contract_prefix' | 'invoice_prefix' | 'next_quote' | 'next_contract' | 'next_invoice' | 'payment_instructions' | 'invoice_terms'>
>

export type EnquirySettings = { enabled: boolean; path: string; notice: string; default_notice: string; notice_version: number }

export type Contact = {
  id: string
  kind: ContactKind
  name: string
  company_id: string | null
  company_name: string | null
  email: string | null
  phone: string | null
  address: string | null
  tax_id: string | null
  notes: string | null
  archived: boolean
  erased: boolean
  created_at: string
}
export type ContactInput = {
  kind?: ContactKind
  name: string
  company_id?: string | null
  email?: string | null
  phone?: string | null
  address?: string | null
  tax_id?: string | null
  notes?: string | null
}

export type Note = {
  id: string
  lead_id: string | null
  contact_id: string | null
  job_id: string | null
  kind: 'note' | 'call' | 'meeting' | 'follow_up'
  body: string
  due_at: string | null
  done_at: string | null
  overdue: boolean
  by: string | null
  created_at: string
}
export type FollowUp = Note & { subject_type: 'lead' | 'contact' | 'job'; subject_id: string; subject_name: string }

export type Lead = {
  id: string
  name: string
  email: string | null
  phone: string | null
  source: string
  source_detail: string | null
  stage: Stage
  event_type: string | null
  wanted_date: string | null
  location: string | null
  budget_minor: number | null
  message: string | null
  owner_user_id: string | null
  owner_name: string | null
  contact_id: string | null
  lost_reason: string | null
  next_follow_up: string | null
  follow_up_overdue: boolean
  created_at: string
  updated_at: string
  closed_at: string | null
}
export type LeadInput = {
  name: string
  email?: string | null
  phone?: string | null
  source?: 'manual' | 'referral' | 'other'
  source_detail?: string | null
  event_type?: string | null
  wanted_date?: string | null
  location?: string | null
  budget_minor?: number | null
  message?: string | null
  owner_user_id?: string | null
  contact_id?: string | null
}

export type Assignment = { id: string; kind: 'member' | 'freelancer'; user_id: string | null; contact_id: string | null; name: string; role_label: string; fee_minor: number | null }
export type JobState = 'booked' | 'completed' | 'cancelled'
export type Job = {
  id: string
  name: string
  state: JobState
  contact_id: string
  contact_name: string
  lead_id: string | null
  event_id: string | null
  event_name: string | null
  shoot_start: string | null
  shoot_end: string | null
  venue: string | null
  delivery_due: string | null
  notes: string | null
  assignments: Assignment[]
  created_at: string
}
export type JobInput = { contact_id: string; lead_id?: string | null; name: string; shoot_start?: string | null; shoot_end?: string | null; venue?: string | null; delivery_due?: string | null; notes?: string | null }
export type ProgressStep = { key: string; label: string; state: 'done' | 'current' | 'todo' | 'na'; detail: string }
export type EventJob = { job_id: string; job_name: string; state: string; contact_id: string; contact_name: string }

export type CalItem = {
  kind: 'appointment' | 'shoot' | 'delivery' | 'invoice_due' | 'follow_up'
  title: string
  day: string
  end_day: string | null
  start_at: string | null
  end_at: string | null
  all_day: boolean
  ref_type: 'appointment' | 'job' | 'invoice' | 'lead' | 'contact'
  ref_id: string
}
export type Appointment = { id: string; title: string; kind: string; starts_at: string; ends_at: string; tz: string; contact_id: string | null; job_id: string | null; lead_id: string | null; location: string | null; notes: string | null }

export type Equipment = { id: string; name: string; category: string; make_model: string | null; serial: string | null; purchased_on: string | null; cost_minor: number | null; status: 'available' | 'in_repair' | 'retired'; notes: string | null }
export type EquipmentInput = { name: string; category?: string; make_model?: string | null; serial?: string | null; purchased_on?: string | null; cost_minor?: number | null; status?: Equipment['status']; notes?: string | null }
export type Booking = { id: string; equipment_id: string; equipment_name: string; job_id: string; job_name: string; date_from: string; date_to: string }

export type DocLine = { description: string; qty_x100: number; unit_minor: number; discount_bp: number; tax_bp: number; net_minor: number; tax_minor: number }
export type LineInput = { description: string; qty_x100: number; unit_minor: number; discount_bp: number; tax_bp?: number | null }
export type CrmDoc = {
  id: string
  kind: DocKind
  state: DocState
  status: InvoiceStatus | null
  number: string | null
  title: string
  contact_id: string
  contact_name: string
  job_id: string | null
  lead_id: string | null
  source_doc_id: string | null
  currency: string
  lines: DocLine[]
  subtotal_minor: number
  tax_minor: number
  total_minor: number
  paid_minor: number | null
  balance_minor: number | null
  body: string
  payment_instructions: string
  issued_on: string | null
  due_on: string | null
  expired: boolean
  sent_at: string | null
  viewed_at: string | null
  decision: 'accepted' | 'declined' | 'agreed' | null
  decided_at: string | null
  decided_name: string | null
  decision_note: string | null
  voided_at: string | null
  void_reason: string | null
  created_at: string
  /** the client block as issued (null on a draft) */
  client: { name: string | null; address: string | null; tax_id: string | null } | null
}
export type DocInput = { kind: DocKind; contact_id: string; job_id?: string | null; lead_id?: string | null; title: string; lines?: LineInput[]; body?: string | null; package_id?: string | null; template_id?: string | null; due_on?: string | null }
export type DocPatch = { title?: string; contact_id?: string; job_id?: string | null; lead_id?: string | null; lines?: LineInput[]; body?: string; due_on?: string | null }

export type Pkg = { id: string; name: string; description: string | null; lines: DocLine[]; total_minor: number }
export type PkgInput = { name: string; description?: string | null; lines: LineInput[] }
export type Template = { id: string; kind: 'contract' | 'quote_terms' | 'invoice_terms' | 'enquiry_reply'; name: string; body: string; updated_at: string }
export type TemplateInput = { kind: Template['kind']; name: string; body: string }

export type Payment = { id: string; invoice_id: string; invoice_number: string | null; contact_name: string | null; amount_minor: number; method: string; received_on: string; reference: string | null; note: string | null; created_at: string }
export type PaymentInput = { amount_minor: number; method?: string; received_on?: string | null; reference?: string | null; note?: string | null; allow_overpay?: boolean }
export type Expense = { id: string; job_id: string | null; job_name: string | null; vendor_id: string | null; vendor_name: string | null; category: string; description: string; amount_minor: number; incurred_on: string; billable: boolean; receipt_name?: string | null }
export type LinkSettings = { has_password: boolean; expires_at: string | null }
export type CalendarFeed = { enabled: boolean; invoices: boolean; path: string | null }
export type ExpenseInput = { job_id?: string | null; vendor_id?: string | null; category?: string; description: string; amount_minor: number; incurred_on?: string | null; billable?: boolean }

export type Tiles = {
  open_leads: number
  new_leads_30d: number
  follow_ups_due: number
  booked_jobs: number
  upcoming_jobs_30d: number
  revenue_month_minor: number | null
  invoiced_month_minor: number | null
  outstanding_minor: number | null
  overdue_minor: number | null
  overdue_count: number | null
}
export type Dashboard = { currency: string; tiles: Tiles; next_14_days: CalItem[]; follow_ups: FollowUp[]; recent_leads: Lead[] }

export type ReportColumn = { key: string; label: string; kind: 'text' | 'int' | 'money' | 'percent' | 'days' }
export type ReportSection = { key: string; title: string; note: string; columns: ReportColumn[]; rows: Record<string, string | number | null>[] }
export type Report = { currency: string; frm: string; to: string; sections: ReportSection[] }

export type AccountDoc = { id: string; kind: DocKind; number: string | null; title: string; state: DocState; status: InvoiceStatus | null; decision: string | null; total_minor: number | null; paid_minor: number | null; issued_on: string | null }
export type Account = {
  contact: Contact
  people: Contact[]
  leads: Lead[]
  jobs: { id: string; name: string; state: JobState; shoot_start: string | null; event_id: string | null; event_name: string | null }[]
  docs: AccountDoc[]
  billed_minor: number | null
  paid_minor: number | null
  owed_minor: number | null
  currency: string
  timeline: Note[]
}

export type Member = { user_id: string; email: string; display_name: string; role: string }

const b = (org: string) => `/api/workspaces/${org}/crm`
const qs = (p: Record<string, string | number | boolean | null | undefined>) => {
  const u = new URLSearchParams()
  for (const [k, v] of Object.entries(p)) if (v !== undefined && v !== null && v !== '') u.set(k, String(v))
  const s = u.toString()
  return s ? `?${s}` : ''
}

export const crmApi = {
  settings: (o: string) => api<CrmSettings>(`${b(o)}/settings`),
  saveSettings: (o: string, p: CrmSettingsPatch) => api<CrmSettings>(`${b(o)}/settings`, { method: 'PATCH', json: p }),
  enquiry: (o: string) => api<EnquirySettings>(`${b(o)}/enquiry`),
  saveEnquiry: (o: string, j: { enabled: boolean; notice: string }) => api<EnquirySettings>(`${b(o)}/enquiry`, { method: 'PUT', json: j }),
  replaceEnquiry: (o: string) => api<EnquirySettings>(`${b(o)}/enquiry/replace`, { method: 'POST' }),
  dashboard: (o: string) => api<Dashboard>(`${b(o)}/dashboard`),

  contacts: (o: string, p: { q?: string; kind?: string; archived?: boolean } = {}) => api<Contact[]>(`${b(o)}/contacts${qs(p)}`),
  contact: (o: string, id: string) => api<Contact>(`${b(o)}/contacts/${id}`),
  createContact: (o: string, j: ContactInput) => api<Contact>(`${b(o)}/contacts`, { method: 'POST', json: j }),
  updateContact: (o: string, id: string, j: Partial<ContactInput>) => api<Contact>(`${b(o)}/contacts/${id}`, { method: 'PATCH', json: j }),
  archiveContact: (o: string, id: string, on: boolean) => api<Contact>(`${b(o)}/contacts/${id}/${on ? 'archive' : 'unarchive'}`, { method: 'POST' }),
  eraseContact: (o: string, id: string, confirm_text: string) => api<Contact>(`${b(o)}/contacts/${id}/erase`, { method: 'POST', json: { confirm_text } }),
  account: (o: string, id: string) => api<Account>(`${b(o)}/contacts/${id}/account`),

  notes: (o: string, p: { lead_id?: string; contact_id?: string; job_id?: string }) => api<Note[]>(`${b(o)}/notes${qs(p)}`),
  addNote: (o: string, j: { lead_id?: string; contact_id?: string; job_id?: string; kind?: Note['kind']; body: string; due_at?: string | null }) => api<Note>(`${b(o)}/notes`, { method: 'POST', json: j }),
  updateNote: (o: string, id: string, j: { body?: string; due_at?: string | null; done?: boolean }) => api<Note>(`${b(o)}/notes/${id}`, { method: 'PATCH', json: j }),
  deleteNote: (o: string, id: string) => api(`${b(o)}/notes/${id}`, { method: 'DELETE' }),
  followUps: (o: string, within?: number) => api<FollowUp[]>(`${b(o)}/follow-ups${qs({ due_within_days: within })}`),

  leads: (o: string, p: { stage?: string; source?: string; q?: string } = {}) => api<Lead[]>(`${b(o)}/leads${qs(p)}`),
  lead: (o: string, id: string) => api<Lead>(`${b(o)}/leads/${id}`),
  createLead: (o: string, j: LeadInput) => api<Lead>(`${b(o)}/leads`, { method: 'POST', json: j }),
  updateLead: (o: string, id: string, j: Partial<LeadInput>) => api<Lead>(`${b(o)}/leads/${id}`, { method: 'PATCH', json: j }),
  setStage: (o: string, id: string, stage: Stage, lost_reason?: string) => api<Lead>(`${b(o)}/leads/${id}/stage`, { method: 'POST', json: { stage, lost_reason } }),
  convertLead: (o: string, id: string) => api<Contact>(`${b(o)}/leads/${id}/convert`, { method: 'POST' }),
  deleteLead: (o: string, id: string) => api(`${b(o)}/leads/${id}`, { method: 'DELETE' }),

  jobs: (o: string, p: { state?: string; contact_id?: string; q?: string } = {}) => api<Job[]>(`${b(o)}/jobs${qs(p)}`),
  job: (o: string, id: string) => api<Job>(`${b(o)}/jobs/${id}`),
  createJob: (o: string, j: JobInput) => api<Job>(`${b(o)}/jobs`, { method: 'POST', json: j }),
  updateJob: (o: string, id: string, j: Partial<JobInput> & { state?: JobState }) => api<Job>(`${b(o)}/jobs/${id}`, { method: 'PATCH', json: j }),
  deleteJob: (o: string, id: string) => api(`${b(o)}/jobs/${id}`, { method: 'DELETE' }),
  assign: (o: string, id: string, j: { user_id?: string; contact_id?: string; role_label?: string; fee_minor?: number }) => api<{ job: Job; warnings: string[] }>(`${b(o)}/jobs/${id}/assignments`, { method: 'POST', json: j }),
  unassign: (o: string, id: string, aid: string) => api<Job>(`${b(o)}/jobs/${id}/assignments/${aid}`, { method: 'DELETE' }),
  createEvent: (o: string, id: string, name?: string) => api<{ event_id: string; assigned: number }>(`${b(o)}/jobs/${id}/create-event`, { method: 'POST', json: name ? { name } : {} }),
  linkEvent: (o: string, id: string, event_id: string) => api<{ event_id: string; assigned: number }>(`${b(o)}/jobs/${id}/link-event`, { method: 'POST', json: { event_id } }),
  unlinkEvent: (o: string, id: string) => api(`${b(o)}/jobs/${id}/unlink-event`, { method: 'POST' }),
  progress: (o: string, id: string) => api<{ steps: ProgressStep[]; current: string | null }>(`${b(o)}/jobs/${id}/progress`),
  eventJob: (eventId: string) => api<EventJob | null>(`/api/events/${eventId}/crm-job`),
  guestLeadToCrm: (eventId: string, leadId: string) => api<{ lead_id: string }>(`/api/events/${eventId}/leads/${leadId}/to-crm`, { method: 'POST' }),

  calendar: (o: string, from: string, to: string) => api<CalItem[]>(`${b(o)}/calendar${qs({ from, to })}`),
  icsUrl: (o: string, from: string, to: string) => `${b(o)}/calendar.ics${qs({ from, to })}`,
  appointments: (o: string, from: string, to: string) => api<Appointment[]>(`${b(o)}/appointments${qs({ from, to })}`),
  addAppointment: (o: string, j: { title: string; kind?: string; starts_at: string; ends_at: string; tz: string; contact_id?: string | null; job_id?: string | null; location?: string | null; notes?: string | null }) => api<Appointment>(`${b(o)}/appointments`, { method: 'POST', json: j }),
  deleteAppointment: (o: string, id: string) => api(`${b(o)}/appointments/${id}`, { method: 'DELETE' }),

  equipment: (o: string) => api<Equipment[]>(`${b(o)}/equipment`),
  addEquipment: (o: string, j: EquipmentInput) => api<Equipment>(`${b(o)}/equipment`, { method: 'POST', json: j }),
  updateEquipment: (o: string, id: string, j: Partial<EquipmentInput>) => api<Equipment>(`${b(o)}/equipment/${id}`, { method: 'PATCH', json: j }),
  deleteEquipment: (o: string, id: string) => api(`${b(o)}/equipment/${id}`, { method: 'DELETE' }),
  equipmentBookings: (o: string, id: string) => api<Booking[]>(`${b(o)}/equipment/${id}/bookings`),
  jobEquipment: (o: string, jobId: string) => api<Booking[]>(`${b(o)}/jobs/${jobId}/equipment`),
  bookEquipment: (o: string, jobId: string, equipment_id: string) => api<Booking>(`${b(o)}/jobs/${jobId}/equipment`, { method: 'POST', json: { equipment_id } }),
  unbook: (o: string, id: string) => api(`${b(o)}/equipment-bookings/${id}`, { method: 'DELETE' }),

  docs: (o: string, p: { kind?: DocKind; state?: string; contact_id?: string; job_id?: string; q?: string } = {}) => api<CrmDoc[]>(`${b(o)}/docs${qs(p)}`),
  doc: (o: string, id: string) => api<CrmDoc>(`${b(o)}/docs/${id}`),
  createDoc: (o: string, j: DocInput) => api<CrmDoc>(`${b(o)}/docs`, { method: 'POST', json: j }),
  updateDoc: (o: string, id: string, j: DocPatch) => api<CrmDoc>(`${b(o)}/docs/${id}`, { method: 'PATCH', json: j }),
  deleteDoc: (o: string, id: string) => api(`${b(o)}/docs/${id}`, { method: 'DELETE' }),
  issueDoc: (o: string, id: string) => api<CrmDoc>(`${b(o)}/docs/${id}/issue`, { method: 'POST' }),
  voidDoc: (o: string, id: string, reason: string) => api<CrmDoc>(`${b(o)}/docs/${id}/void`, { method: 'POST', json: { reason } }),
  docLink: (o: string, id: string) => api<{ path: string }>(`${b(o)}/docs/${id}/link`),
  replaceDocLink: (o: string, id: string) => api<{ path: string }>(`${b(o)}/docs/${id}/replace-link`, { method: 'POST' }),
  markSent: (o: string, id: string) => api<CrmDoc>(`${b(o)}/docs/${id}/mark-sent`, { method: 'POST' }),
  toInvoice: (o: string, id: string) => api<CrmDoc>(`${b(o)}/docs/${id}/to-invoice`, { method: 'POST' }),
  quoteToJob: (o: string, id: string) => api<{ job_id: string }>(`${b(o)}/docs/${id}/create-job`, { method: 'POST' }),

  packages: (o: string) => api<Pkg[]>(`${b(o)}/packages`),
  savePackage: (o: string, id: string | null, j: PkgInput) => (id ? api<Pkg>(`${b(o)}/packages/${id}`, { method: 'PUT', json: j }) : api<Pkg>(`${b(o)}/packages`, { method: 'POST', json: j })),
  deletePackage: (o: string, id: string) => api(`${b(o)}/packages/${id}`, { method: 'DELETE' }),
  templates: (o: string, kind?: string) => api<Template[]>(`${b(o)}/templates${qs({ kind })}`),
  saveTemplate: (o: string, id: string | null, j: TemplateInput) => (id ? api<Template>(`${b(o)}/templates/${id}`, { method: 'PUT', json: j }) : api<Template>(`${b(o)}/templates`, { method: 'POST', json: j })),
  deleteTemplate: (o: string, id: string) => api(`${b(o)}/templates/${id}`, { method: 'DELETE' }),
  variables: (o: string) => api<Record<string, string>>(`${b(o)}/template-variables`),

  payments: (o: string) => api<Payment[]>(`${b(o)}/payments`),
  invoicePayments: (o: string, id: string) => api<Payment[]>(`${b(o)}/docs/${id}/payments`),
  recordPayment: (o: string, id: string, j: PaymentInput) => api<Payment>(`${b(o)}/docs/${id}/payments`, { method: 'POST', json: j }),
  deletePayment: (o: string, id: string) => api(`${b(o)}/payments/${id}`, { method: 'DELETE' }),
  refundPayment: (o: string, id: string, j: { reason: string; amount_minor?: number }) => api<{ state: 'pending' | 'processed' | 'failed'; amount_minor: number }>(`${b(o)}/payments/${id}/refund`, { method: 'POST', json: j }),
  gateway: (o: string) => api<StudioGatewayInfo>(`${b(o)}/gateway`),
  saveGateway: (o: string, j: StudioGatewayInput) => api<StudioGatewayInfo>(`${b(o)}/gateway`, { method: 'PUT', json: j }),
  removeGateway: (o: string, current_password: string) => api<StudioGatewayInfo>(`${b(o)}/gateway/remove`, { method: 'POST', json: { current_password } }),
  expenses: (o: string) => api<Expense[]>(`${b(o)}/expenses`),
  addExpense: (o: string, j: ExpenseInput) => api<Expense>(`${b(o)}/expenses`, { method: 'POST', json: j }),
  deleteExpense: (o: string, id: string) => api(`${b(o)}/expenses/${id}`, { method: 'DELETE' }),
  /** 22.7: the receipt (JPEG, PNG, WebP or PDF, 3 MB); the server reads a multipart form with one field called `file` */
  setReceipt: (o: string, id: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    return api<Expense>(`${b(o)}/expenses/${id}/receipt`, { method: 'PUT', body: form })
  },
  removeReceipt: (o: string, id: string) => api(`${b(o)}/expenses/${id}/receipt`, { method: 'DELETE' }),
  receiptUrl: (o: string, id: string) => `${b(o)}/expenses/${id}/receipt`,
  accountingUrl: (o: string, what: 'invoices' | 'payments' | 'expenses', from?: string, to?: string) => `${b(o)}/accounting.csv${qs({ what, from, to })}`,
  docPdfUrl: (o: string, id: string) => `${b(o)}/docs/${id}/pdf`,
  linkSettings: (o: string, id: string) => api<LinkSettings>(`${b(o)}/docs/${id}/link-settings`),
  setLinkSettings: (o: string, id: string, j: { password?: string; remove_password?: boolean; expires_on: string | null }) => api<LinkSettings>(`${b(o)}/docs/${id}/link-settings`, { method: 'PUT', json: j }),
  calendarFeed: (o: string) => api<CalendarFeed>(`${b(o)}/calendar-feed`),
  setCalendarFeed: (o: string, j: { enabled: boolean; invoices: boolean }) => api<CalendarFeed>(`${b(o)}/calendar-feed`, { method: 'PUT', json: j }),
  replaceCalendarFeed: (o: string) => api<CalendarFeed>(`${b(o)}/calendar-feed/replace`, { method: 'POST' }),

  report: (o: string, group: string, from?: string, to?: string) => api<Report>(`${b(o)}/reports/${group}${qs({ from, to })}`),
  reportCsvUrl: (o: string, group: string, section: string, from?: string, to?: string) => `${b(o)}/reports/${group}/${section}.csv${qs({ from, to })}`,
}

/** What the studio's own team can be picked from (the workspace member list). */
export const membersApi = { list: (o: string) => api<Member[]>(`/api/workspaces/${o}/members`) }

// ---- the public pages (no sign-in; the link is the credential) -----------------------------------------
export type EnquiryPage = { studio_name: string; has_logo: boolean; brand_color: string | null; notice: string; notice_version: number; event_types: string[] }
export type EnquiryBody = { name: string; email: string; phone?: string | null; event_type?: string | null; wanted_date?: string | null; location?: string | null; message?: string | null; consent: boolean; notice_version: number; website: string }
export type PublicDoc = {
  kind: DocKind
  number: string
  title: string
  studio_name: string
  has_logo: boolean
  brand_color: string | null
  client_name: string
  client_address: string | null
  client_tax_id: string | null
  currency: string
  lines: DocLine[]
  subtotal_minor: number
  tax_minor: number
  total_minor: number
  body: string
  issued_on: string | null
  due_on: string | null
  expired: boolean
  decision: 'accepted' | 'declined' | 'agreed' | null
  decided_at: string | null
  decided_name: string | null
  can_decide: boolean
  fingerprint: string | null
  status: InvoiceStatus | null
  paid_minor: number | null
  balance_minor: number | null
  payment_instructions: string | null
  /** 22.4: present when the studio's payment account can take what is still owed */
  online_pay?: { simulated: boolean } | null
}
export type StudioCheckout = { kind: 'simulated' | 'razorpay'; order_ref: string; key_id?: string; amount_paise: number }
export type StudioGatewayInfo = {
  configured: boolean
  provider: 'razorpay' | 'fake' | null
  key_id: string | null
  enabled: boolean
  usable: boolean
  webhook_url: string | null
  events: string[]
  can_edit: boolean
  simulation_allowed: boolean
}
export type StudioGatewayInput = { provider: 'razorpay' | 'fake'; key_id: string; key_secret?: string; webhook_secret?: string; enabled: boolean; current_password: string }
/** 22.7: a studio can put a password on a client's link. The short-lived pass from `unlock` is kept for this tab only. */
const passKey = (token: string) => `afm.docpass.${token}`
export const docPass = {
  get: (token: string): string | null => {
    try {
      return sessionStorage.getItem(passKey(token))
    } catch {
      return null
    }
  },
  set: (token: string, pass: string | null) => {
    try {
      if (pass) sessionStorage.setItem(passKey(token), pass)
      else sessionStorage.removeItem(passKey(token))
    } catch {
      /* private mode: the password is asked again on the next visit */
    }
  },
}
const passHeaders = (token: string): Record<string, string> => {
  const p = docPass.get(token)
  return p ? { 'X-Doc-Pass': p } : {}
}
/** a file the page needs with the pass header (an `<img>` or a link cannot send one) */
async function docBlob(token: string, path: string): Promise<Blob> {
  const res = await fetch(path, { headers: passHeaders(token) })
  if (!res.ok) throw new Error(`Request failed (${res.status})`)
  return res.blob()
}
export const publicCrmApi = {
  unlock: (token: string, password: string) => api<{ pass: string }>(`/api/doc/${token}/unlock`, { method: 'POST', json: { password } }),
  pdf: (token: string) => docBlob(token, `/api/doc/${token}/pdf`),
  logoBlob: (token: string) => docBlob(token, `/api/doc/${token}/logo`),
  pay: (token: string) => api<StudioCheckout>(`/api/doc/${token}/pay`, { method: 'POST', headers: passHeaders(token) }),
  payConfirm: (token: string, j: { order_ref: string; payment_ref: string; signature: string }) => api<{ state: string }>(`/api/doc/${token}/pay/confirm`, { method: 'POST', json: j, headers: passHeaders(token) }),
  paySimulate: (token: string, orderRef: string, outcome: 'paid' | 'failed') => api<{ result: string }>(`/api/doc/${token}/pay/simulate`, { method: 'POST', json: { order_ref: orderRef, outcome }, headers: passHeaders(token) }),
  enquiryPage: (token: string) => api<EnquiryPage>(`/api/enquire/${token}`),
  sendEnquiry: (token: string, j: EnquiryBody) => api<{ ok: boolean }>(`/api/enquire/${token}`, { method: 'POST', json: j }),
  enquiryLogo: (token: string) => `/api/enquire/${token}/logo`,
  doc: (token: string) => api<PublicDoc>(`/api/doc/${token}`, { headers: passHeaders(token) }),
  docLogo: (token: string) => `/api/doc/${token}/logo`,
  decide: (token: string, j: { decision: 'accepted' | 'declined' | 'agreed'; name?: string; note?: string; confirm?: boolean }) => api<PublicDoc>(`/api/doc/${token}/decision`, { method: 'POST', json: j, headers: passHeaders(token) }),
}
