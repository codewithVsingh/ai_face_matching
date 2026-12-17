import { useMutation, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { billingApi } from '../../api/billing'
import type { CheckoutBody, CycleKey, PlanOut } from '../../api/billing'
import { Alert, Badge, Button, Card, ErrorState, PageHeader, PageSpinner, SectionHeading, Skeleton, useToast } from '../../components/ui'
import { AddOnsPanel, CheckoutDialog, DetailsPanel, GatewayNotice, InvoicesPanel, Meter, PassesPanel, PlanCards, StateBanner, billingKey, useBilling } from '../../features/billing/BillingParts'
import { CYCLE_LABEL, STATE_TEXT } from '../../features/billing/billingModel'
import { useAccountUsage } from '../../lib/account'
import { formatBytes, formatDate } from '../../lib/format'
import { limitText } from '../../lib/plan'
import { useActiveWorkspace } from '../../lib/workspace'

/** Phase 22: the workspace's plan, what it uses, and how to change it. Prices are DRAFTS (open decision D19).
 *  Without `billing.view` the page shows only usage, and says who can change the plan. */
export default function Subscription() {
  const { active, can } = useActiveWorkspace()
  const org = active?.org_id
  const canView = can('billing.view')
  const q = useBilling(org, canView)
  const qc = useQueryClient()
  const toast = useToast()
  const [buy, setBuy] = useState<{ body: CheckoutBody; label: string } | null>(null)
  const cancel = useMutation({
    mutationFn: (stop: boolean) => (stop ? billingApi.cancel(org!) : billingApi.resume(org!)),
    onSuccess: (_r, stop) => {
      toast.show(stop ? 'Your plan will not renew.' : 'Your plan will renew as usual.', 'success')
      void qc.invalidateQueries({ queryKey: billingKey(org!) })
    },
    onError: (e) => toast.show(e.message, 'error'),
  })

  if (!canView) return <UsageOnly name={active?.org_name} />
  if (q.isPending) return <PageSpinner label="Loading your plan" />
  if (q.error || !q.data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />
  const o = q.data
  const c = o.current
  const choose = (p: PlanOut, cycle: CycleKey) => setBuy({ body: { kind: 'subscription', plan: p.key, cycle }, label: `${p.name}, ${CYCLE_LABEL[cycle].toLowerCase()}` })

  return (
    <>
      <PageHeader title="Subscription" subtitle={`Plan, usage and invoices of ${active?.org_name ?? 'this workspace'}.`} />
      <StateBanner o={o} />
      <GatewayNotice o={o} />
      {!o.can_manage && <Alert tone="neutral" className="mb-4">You can see the plan and invoices. Only the workspace owner, or someone they allow, can change them.</Alert>}

      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-sm text-muted">Current plan</p>
            <h2 className="font-display text-2xl font-semibold" data-testid="current-plan">
              {c.plan_name}
              {c.complimentary && <Badge tone="accent" className="ml-2 align-middle">Complimentary</Badge>}
            </h2>
            <p className="mt-1 text-sm text-muted">
              {STATE_TEXT[c.state]}
              {c.cycle ? `, billed ${CYCLE_LABEL[c.cycle].toLowerCase()}` : ''}
              {c.period_end ? `, ${c.cancel_at_period_end ? 'ends' : 'renews'} ${formatDate(c.period_end)}` : ''}
            </p>
            {c.state === 'founders' && <p className="mt-1 text-sm text-muted">Your workspace was here before plans existed, so it has no Frame, event or seat limits.</p>}
          </div>
          {o.can_manage && c.state === 'active' && c.cycle && !c.complimentary && (
            <Button variant="secondary" size="sm" loading={cancel.isPending} onClick={() => cancel.mutate(!c.cancel_at_period_end)}>
              {c.cancel_at_period_end ? 'Keep my plan' : 'Do not renew'}
            </Button>
          )}
        </div>
        <div className="stat-row mt-4" style={{ marginBottom: 0 }}>
          <Meter label="Frames" used={o.usage.frames_used} limit={o.limits.frames} hint="Live photos in active events. Archiving an event gives its Frames back." />
          <Meter label="Live events" used={o.usage.events_used} limit={o.limits.events} />
          <Meter label="Team seats" used={o.usage.seats_used} limit={o.limits.seats} hint="Members and open invitations." />
        </div>
        {(c.extra_frames > 0 || c.extra_seats > 0) && (
          <p className="mt-3 text-sm text-muted">
            Includes {c.extra_frames > 0 ? `${c.extra_frames.toLocaleString('en-IN')} extra Frames` : ''}
            {c.extra_frames > 0 && c.extra_seats > 0 ? ' and ' : ''}
            {c.extra_seats > 0 ? `${c.extra_seats} extra ${c.extra_seats === 1 ? 'seat' : 'seats'}` : ''} from add-ons.
          </p>
        )}
      </Card>

      <PlanCards o={o} onChoose={choose} />
      <PassesPanel org={org!} o={o} onBuy={(sku, label) => setBuy({ body: { kind: 'pass', sku }, label })} />
      <AddOnsPanel o={o} onBuy={(body, label) => setBuy({ body, label })} />
      <InvoicesPanel org={org!} />
      <DetailsPanel org={org!} canManage={o.can_manage} />

      {!o.supplier_certified && (
        <Alert tone="neutral" className="mt-8">
          Invoices from this platform are a layout draft: they are not reviewed by a chartered accountant and are not certified tax invoices until the supplier’s registration details are set.
        </Alert>
      )}
      <p className="mt-4 text-sm text-muted">
        See <Link to="/app/storage" className="text-brand-700 underline">Storage</Link> for the breakdown of space. Every price here is before GST and is a draft that may change before launch.
      </p>
      <CheckoutDialog org={org!} o={o} body={buy?.body ?? null} label={buy?.label ?? ''} onClose={() => setBuy(null)} />
    </>
  )
}

/** What a member without `billing.view` sees: the workspace's usage, and where the plan is managed. */
function UsageOnly({ name }: { name?: string }) {
  const usage = useAccountUsage()
  const w = usage.data?.organizations[0]
  return (
    <>
      <PageHeader title="Subscription" subtitle={`Usage of ${name ?? 'this workspace'}.`} />
      <Alert tone="neutral" className="mb-6">The plan and invoices are managed by the workspace owner. Ask them if you need to know what the plan includes.</Alert>
      {usage.error && <ErrorState message={usage.error.message} onRetry={() => usage.refetch()} />}
      {usage.isPending && <Skeleton lines={3} />}
      {w && (
        <>
          <div className="stat-row">
            <div className="stat"><small>Storage used</small><strong>{formatBytes(w.total_bytes)}</strong></div>
            <div className="stat"><small>Storage limit</small><strong>{w.quota_bytes != null ? formatBytes(w.quota_bytes) : 'No limit set'}</strong></div>
            <div className="stat"><small>Events</small><strong>{w.event_count}</strong></div>
            <div className="stat"><small>Photos</small><strong>{limitText(w.photo_count)}</strong></div>
          </div>
          <Card>
            <SectionHeading icon="card" title="Storage" />
            <p className="mt-2 text-sm text-muted">
              See <Link to="/app/storage" className="text-brand-700 underline">Storage</Link> for the breakdown.
            </p>
          </Card>
        </>
      )}
    </>
  )
}
