import { Link } from 'react-router'
import { ApiError } from '../api/http'
import { Alert } from '../components/ui'

/** Phase 22: what the portal does when the server says a plan limit was reached (402) or the workspace is suspended (423). */

export type PlanLimitInfo = { kind: 'plan_limit' | 'plan_feature' | 'suspended'; message: string; what?: string; limit?: number; used?: number }

/** 22.5: what a plan can include (the server sends the same names). */
export const FEATURE_LABELS = {
  logo: 'Your logo on galleries',
  watermark: 'Watermarks',
  no_badge: 'Galleries without the EventLens name',
  proofing: 'Client proofing',
  invitations: 'Digital invitations and RSVP',
  analytics_basic: 'Event analytics',
  analytics_full: 'Full analytics and exports',
  crm: 'Studio CRM',
  desktop: 'The desktop uploader',
  own_domain: 'Your own domain',
} as const
export type FeatureKey = keyof typeof FEATURE_LABELS
/** Named in the catalogue but not delivered yet: never offered to customers (own domains arrive with the deployment work). */
export const NOT_DELIVERED: readonly string[] = ['own_domain']

export function planLimitOf(e: unknown): PlanLimitInfo | null {
  if (!(e instanceof ApiError)) return null
  if (e.status === 402 && e.code === 'plan_limit') {
    const d = (e.detail ?? {}) as { what?: PlanLimitInfo['what']; limit?: number; used?: number }
    return { kind: 'plan_limit', message: e.message, what: d.what, limit: d.limit, used: d.used }
  }
  if (e.status === 402 && e.code === 'plan_feature') return { kind: 'plan_feature', message: e.message, what: (e.detail as { what?: string } | undefined)?.what }
  if (e.status === 423 && e.code === 'workspace_suspended') return { kind: 'suspended', message: e.message }
  return null
}

/** The notice shown where an action was refused. Billing never removes anything, and this says so. */
export function PlanLimitNotice({ error, className }: { error: unknown; className?: string }) {
  const info = planLimitOf(error)
  if (!info) return null
  return (
    <Alert tone="warn" className={className}>
      <p className="font-medium">{info.kind === 'suspended' ? 'This workspace is suspended' : info.kind === 'plan_feature' ? 'Not in your plan' : 'Your plan’s limit is reached'}</p>
      <p className="mt-1">{info.message}</p>
      <p className="mt-1 text-sm">
        Nothing was removed or hidden. You can still view and download everything.{' '}
        {info.kind !== 'suspended' && (
          <Link to="/app/subscription" className="font-medium text-brand-700 underline">
            See plans
          </Link>
        )}
      </p>
    </Alert>
  )
}

/** Paise to a rupee amount, e.g. 124900 -> "₹1,249" and 95226 -> "₹952.26". */
export function rupees(paise: number | null | undefined): string {
  if (paise == null) return '—'
  const neg = paise < 0
  const abs = Math.abs(paise)
  const whole = Math.floor(abs / 100)
  const frac = abs % 100
  const body = whole.toLocaleString('en-IN') + (frac ? `.${String(frac).padStart(2, '0')}` : '')
  return `${neg ? '−' : ''}₹${body}`
}

/** A limit as words: `null` is "no limit". */
export function limitText(n: number | null | undefined): string {
  return n == null ? 'No limit' : n.toLocaleString('en-IN')
}
