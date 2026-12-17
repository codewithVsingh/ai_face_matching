import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { crmApi } from '../../api/crm'
import type { CrmDoc, InvoiceStatus, Stage } from '../../api/crm'
import { Badge } from '../../components/ui'
import { useActiveWorkspace } from '../../lib/workspace'
import { formatMoney } from './money'

/** The active workspace's id and what the signed-in person may do in the CRM. */
export function useCrm() {
  const { active, can } = useActiveWorkspace()
  const org = active?.org_id ?? ''
  return { org, canManage: can('crm.manage'), canView: can('crm.view'), financeView: can('finance.view'), financeManage: can('finance.manage') }
}

export function useCrmSettings() {
  const { org, canView } = useCrm()
  return useQuery({ queryKey: ['crm', org, 'settings'], queryFn: () => crmApi.settings(org), enabled: !!org && canView, staleTime: 60_000 })
}

/** The workspace currency, falling back to INR only while the settings load. */
export function useCurrency() {
  return useCrmSettings().data?.currency ?? 'INR'
}

export function Money({ minor, className }: { minor: number | null | undefined; className?: string }) {
  const currency = useCurrency()
  return <span className={className ?? 'tabular-nums'}>{formatMoney(minor, currency)}</span>
}

export function useDebounced<T>(value: T, ms = 300): T {
  const [v, setV] = useState(value)
  useEffect(() => {
    const t = window.setTimeout(() => setV(value), ms)
    return () => window.clearTimeout(t)
  }, [value, ms])
  return v
}

export const STAGES: Stage[] = ['new', 'contacted', 'quoted', 'won', 'lost']
export const STAGE_LABEL: Record<Stage, string> = { new: 'New', contacted: 'Contacted', quoted: 'Quoted', won: 'Won', lost: 'Lost' }
export const SOURCE_LABEL: Record<string, string> = { enquiry_form: 'Enquiry form', manual: 'Added by hand', event_guest: 'Event guest card', referral: 'Referral', other: 'Other', portfolio: 'Portfolio' }

export function StageBadge({ stage }: { stage: Stage }) {
  const tone = stage === 'won' ? 'good' : stage === 'lost' ? 'bad' : stage === 'new' ? 'accent' : 'neutral'
  return <Badge tone={tone}>{STAGE_LABEL[stage]}</Badge>
}

const STATUS_LABEL: Record<InvoiceStatus, string> = { draft: 'Draft', unpaid: 'Unpaid', part_paid: 'Part paid', paid: 'Paid', overdue: 'Overdue', void: 'Void' }
export function InvoiceStatusBadge({ status }: { status: InvoiceStatus }) {
  const tone = status === 'paid' ? 'good' : status === 'overdue' ? 'bad' : status === 'part_paid' || status === 'unpaid' ? 'warn' : 'neutral'
  return <Badge tone={tone}>{STATUS_LABEL[status]}</Badge>
}

export const KIND_LABEL = { quote: 'Quotation', contract: 'Contract', invoice: 'Invoice' } as const
export const KIND_PLURAL = { quote: 'Quotations', contract: 'Contracts', invoice: 'Invoices' } as const

/** One short phrase for where a document stands (text, never colour alone). */
export function docStateLabel(d: Pick<CrmDoc, 'kind' | 'state' | 'status' | 'decision' | 'expired'>): string {
  if (d.state === 'draft') return 'Draft'
  if (d.state === 'void') return 'Void'
  if (d.kind === 'invoice') return STATUS_LABEL[d.status ?? 'unpaid']
  if (d.kind === 'quote') return d.decision === 'accepted' ? 'Accepted' : d.decision === 'declined' ? 'Declined' : d.expired ? 'Expired' : 'Awaiting reply'
  return d.decision === 'agreed' ? 'Agreed' : 'Awaiting agreement'
}

export function DocStateBadge({ d }: { d: Pick<CrmDoc, 'kind' | 'state' | 'status' | 'decision' | 'expired'> }) {
  const label = docStateLabel(d)
  const tone = ['Paid', 'Accepted', 'Agreed'].includes(label) ? 'good' : ['Overdue', 'Declined', 'Expired', 'Void'].includes(label) ? 'bad' : label === 'Draft' ? 'neutral' : 'warn'
  return <Badge tone={tone}>{label}</Badge>
}

/** A calendar day as written in the studio's own calendar (no time-zone shifting of a plain date). */
export function day(iso: string | null | undefined): string {
  if (!iso) return ''
  const d = new Date(iso.length === 10 ? `${iso}T00:00:00` : iso)
  return d.toLocaleDateString(undefined, { weekday: 'short', day: 'numeric', month: 'short' })
}

export const todayIso = () => new Date().toLocaleDateString('en-CA')
export const addDaysIso = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00`)
  d.setDate(d.getDate() + n)
  return d.toLocaleDateString('en-CA')
}

/** The link a copied path becomes in this browser. Shown only to people who may manage the document or form. */
export const absoluteLink = (path: string) => `${window.location.origin}${path}`
