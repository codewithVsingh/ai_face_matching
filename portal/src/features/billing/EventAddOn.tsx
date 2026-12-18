import { useState } from 'react'
import { Button } from '../../components/ui'
import { rupees } from '../../lib/plan'
import { useActiveWorkspace } from '../../lib/workspace'
import { CheckoutDialog, useBilling } from './BillingParts'

/** 22.5: buy an add-on for one event, from that event's own screens. */
export function EventAddOn({ eventId, addon }: { eventId: string; addon: 'keepsake' | 'sponsor' }) {
  const { active, can } = useActiveWorkspace()
  const org = active?.org_id
  const q = useBilling(org, can('billing.view'))
  const [open, setOpen] = useState(false)
  const o = q.data
  const info = o?.event_addons?.[addon]
  if (!org || !o || !info || !o.can_manage) return <p className="text-sm text-muted">The workspace owner can buy this under Subscription.</p>
  return (
    <>
      <Button size="sm" disabled={o.current.suspended || !o.gateway.available} onClick={() => setOpen(true)}>
        {addon === 'keepsake' ? 'Keep it open 12 more months' : 'Add the Sponsor Strip'} ({rupees(info.price_paise)} + GST)
      </Button>
      {!o.gateway.available && <p className="mt-1 text-sm text-muted">Online payment is not switched on yet.</p>}
      <CheckoutDialog org={org} o={o} body={open ? BODY[addon](eventId) : null} label={info.label} onClose={() => setOpen(false)} />
    </>
  )
}

const cache = new Map<string, { kind: 'event_addon'; addon: 'keepsake' | 'sponsor'; event_id: string }>()
const make = (addon: 'keepsake' | 'sponsor') => (eventId: string) => {
  const key = `${addon}:${eventId}`
  // the dialog starts over when the object changes, so each event keeps one
  if (!cache.has(key)) cache.set(key, { kind: 'event_addon', addon, event_id: eventId })
  return cache.get(key)!
}
const BODY = { keepsake: make('keepsake'), sponsor: make('sponsor') }
