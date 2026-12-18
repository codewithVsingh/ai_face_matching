import type { BillingOverview, CycleKey, Invoice, PassOut, PlanOut } from '../../api/billing'
import { limitText } from '../../lib/plan'

export const CYCLE_LABEL: Record<CycleKey, string> = {
  monthly: 'Monthly',
  quarterly: 'Quarterly',
  half_yearly: 'Half-yearly',
  annual: 'Annual',
}

export const CYCLE_MONTHS: Record<CycleKey, number> = { monthly: 1, quarterly: 3, half_yearly: 6, annual: 12 }

/** What the plan costs per month in the chosen cycle, in paise (shown as "about"). */
export function perMonth(plan: PlanOut, cycle: CycleKey): number | null {
  const p = plan.prices[cycle]
  return p == null ? null : Math.round(p / CYCLE_MONTHS[cycle])
}

/** How much cheaper the cycle is than paying monthly, as a whole percentage (0 when there is no saving). */
export function saving(plan: PlanOut, cycle: CycleKey): number {
  const m = plan.prices.monthly
  const p = plan.prices[cycle]
  if (!m || !p || cycle === 'monthly') return 0
  return Math.max(0, Math.round((1 - p / CYCLE_MONTHS[cycle] / m) * 100))
}

export function planLimits(plan: PlanOut): string {
  const parts = [
    `${limitText(plan.frame_limit)} Frames`,
    plan.event_limit == null ? 'any number of live events' : `${plan.event_limit} live events`,
    `${plan.seat_limit ?? 'unlimited'} team ${plan.seat_limit === 1 ? 'seat' : 'seats'}`,
  ]
  return parts.join(' · ')
}

export const STATE_TEXT: Record<BillingOverview['current']['state'], string> = {
  founders: 'Founding workspace',
  active: 'Active',
  past_due: 'Payment due',
  expired: 'Expired',
  canceled: 'Cancelled',
}

export function passStateText(p: PassOut): string {
  if (p.state === 'unused') return 'Not used yet'
  if (p.state === 'active') return 'Live'
  if (p.state === 'ended') return 'Ended'
  return 'Not used in time'
}

export function invoiceStateText(i: Pick<Invoice, 'state' | 'series'>): string {
  if (i.series === 'CN') return 'Credit note'
  return { open: 'Waiting for payment', paid: 'Paid', void: 'Cancelled', credited: 'Credited' }[i.state]
}

export const PAYMENT_CHANNEL_LABELS: Record<string, string> = {
  gateway: 'Online gateway',
  bank: 'Bank transfer',
  upi: 'UPI',
  cash: 'Cash',
  cheque: 'Cheque',
  card: 'Card / POS',
  other: 'Offline / other',
}

export function paymentMethodSummary(
  i: Pick<Invoice, 'paid_method' | 'payment_channel' | 'payment_details' | 'payment_ref'>,
): string {
  if (i.paid_method === 'credit_note') return 'Credit note'
  const ch = i.payment_channel
  if (ch === 'bank' && i.payment_details?.transfer_mode) {
    return `Bank (${i.payment_details.transfer_mode})`
  }
  if (ch === 'upi' && i.payment_details?.upi_app) {
    return `UPI (${i.payment_details.upi_app})`
  }
  if (ch && PAYMENT_CHANNEL_LABELS[ch]) return PAYMENT_CHANNEL_LABELS[ch]
  if (i.paid_method === 'offline') return 'Offline'
  if (i.paid_method === 'gateway') return 'Online gateway'
  return '—'
}

export function percent(used: number, limit: number | null): number {
  if (!limit) return 0
  return Math.min(100, Math.round((used / limit) * 100))
}
