import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { openRazorpay } from '../../lib/razorpay'
import { useActiveWorkspace } from '../../lib/workspace'
import { billingApi } from '../../api/billing'
import type { BillingOverview, BillingProfile, CheckoutBody, CheckoutOut, CycleKey, Invoice, PassOut, PlanOut } from '../../api/billing'
import { events as eventsApi } from '../../api/photographer'
import { Alert, Badge, Button, Card, CheckField, Dialog, Pager, SelectField, TextAreaField, TextField, useClientPagination, useToast } from '../../components/ui'
import { cn, formatDate } from '../../lib/format'
import { limitText, planLimitOf, rupees, NOT_DELIVERED } from '../../lib/plan'
import { CYCLE_LABEL, invoiceStateText, passStateText, paymentMethodSummary, percent, perMonth, saving } from './billingModel'

/** Phase 22 building blocks of the Subscription page. Every price on the page is a DRAFT until the owner settles D19. */

export const billingKey = (org: string) => ['billing', org] as const

export function useBilling(org: string | undefined, enabled = true) {
  return useQuery({ queryKey: billingKey(org ?? ''), queryFn: () => billingApi.overview(org!), enabled: !!org && enabled })
}

// ---- meters ---------------------------------------------------------------------------------------------
export function Meter({ label, used, limit, hint }: { label: string; used: number; limit: number | null; hint?: string }) {
  const pct = percent(used, limit)
  const full = limit != null && used >= limit
  return (
    <div className="stat" data-testid={`meter-${label.toLowerCase().replace(/\s+/g, '-')}`}>
      <small>{label}</small>
      <strong>
        {used.toLocaleString('en-IN')}
        <span className="text-base font-normal text-muted"> / {limitText(limit)}</span>
      </strong>
      {limit != null && (
        <div className="progress-bar mt-2" role="progressbar" aria-label={`${label} used`} aria-valuemin={0} aria-valuemax={100} aria-valuenow={pct}>
          <span style={{ width: `${pct}%`, background: full ? '#b4233a' : undefined }} />
        </div>
      )}
      {hint && <p className="mt-1 text-xs text-muted">{hint}</p>}
    </div>
  )
}

// ---- the banner for the state of the plan -------------------------------------------------------------
export function StateBanner({ o }: { o: BillingOverview }) {
  const c = o.current
  if (c.suspended)
    return (
      <Alert tone="bad" className="mb-4">
        <p className="font-medium">This workspace is suspended</p>
        <p className="mt-1">You can still view and download everything. Uploading, new events and new share links are paused. Contact platform support to have it restored.</p>
      </Alert>
    )
  if (c.state === 'past_due')
    return (
      <Alert tone="warn" className="mb-4">
        <p className="font-medium">Your plan needs renewing</p>
        <p className="mt-1">
          The paid period ended{c.period_end ? ` on ${formatDate(c.period_end)}` : ''}. Everything keeps working until {c.grace_until ? formatDate(c.grace_until) : 'the grace period ends'}; after that the free Pinhole limits apply.
        </p>
      </Alert>
    )
  if (c.state === 'expired')
    return (
      <Alert tone="warn" className="mb-4">
        <p className="font-medium">Your paid plan has ended</p>
        <p className="mt-1">The free Pinhole limits apply. Nothing was removed or hidden: you can view and download all of your photos. Choose a plan to add more again.</p>
      </Alert>
    )
  if (c.cancel_at_period_end && c.period_end)
    return (
      <Alert tone="neutral" className="mb-4">
        Your plan will end on {formatDate(c.period_end)} and will not renew.
      </Alert>
    )
  return null
}

export function GatewayNotice({ o }: { o: BillingOverview }) {
  const g = o.gateway
  if (g.mode === 'simulated')
    return (
      <Alert tone="warn" className="mb-4">
        <strong>Simulated payments.</strong> This server uses a practice payment service: no money moves and no real payment is taken. Invoices made this way are for testing only.
      </Alert>
    )
  if (g.mode === 'off')
    return (
      <Alert tone="neutral" className="mb-4">
        Online payment is not switched on for this platform yet, so plans cannot be bought here. Your platform administrator can record a payment made another way (a bank transfer, for example).
      </Alert>
    )
  return null
}

// ---- plans ------------------------------------------------------------------------------------------------
export function PlanCards({ o, onChoose }: { o: BillingOverview; onChoose: (plan: PlanOut, cycle: CycleKey) => void }) {
  const [cycle, setCycle] = useState<CycleKey>(o.current.cycle ?? 'annual')
  const canBuy = o.can_manage && !o.current.suspended
  return (
    <section aria-labelledby="plans-h" className="mt-8">
      <div className="flex flex-wrap items-end justify-between gap-3">
        <div>
          <h2 id="plans-h" className="font-display text-lg font-semibold">Plans</h2>
          <p className="text-sm text-muted">Priced before GST ({o.gst_percent}% is added at checkout). A Frame is one live photo; archiving an event gives its Frames back.</p>
        </div>
        <div role="radiogroup" aria-label="Billing period" className="inline-flex rounded-lg border border-line-strong bg-surface p-0.5">
          {o.cycles.map((c) => (
            <button
              key={c.key}
              type="button"
              role="radio"
              aria-checked={cycle === c.key}
              onClick={() => setCycle(c.key)}
              className={cn('rounded-md px-3 py-1.5 text-sm font-medium', cycle === c.key ? 'bg-brand-600 text-white' : 'text-ink hover:bg-ink/5')}
            >
              {CYCLE_LABEL[c.key]}
            </button>
          ))}
        </div>
      </div>
      <p className="mt-2 text-xs text-muted">The prices shown are drafts and may change before launch.</p>
      <ul className="mt-4 grid gap-4 sm:grid-cols-2 xl:grid-cols-3" role="list">
        {o.plans.map((p, index) => {
          // each plan lists what it adds to the one before
          const before = o.plans[index - 1]?.features ?? []
          const added = (p.features ?? []).filter((f) => !before.includes(f) && !NOT_DELIVERED.includes(f))
          const current = p.key === o.current.plan_key && o.current.state !== 'expired'
          const price = p.prices[cycle]
          const s = saving(p, cycle)
          return (
            <li key={p.key}>
              <Card className={cn('flex h-full flex-col', current && 'border-brand-600')}>
                <div className="flex items-center justify-between gap-2">
                  <h3 className="font-display text-base font-semibold">{p.name}</h3>
                  {current && <Badge tone="accent">Your plan</Badge>}
                </div>
                <p className="mt-2 text-2xl font-semibold" data-testid={`price-${p.key}`}>
                  {price == null ? 'Free' : rupees(price)}
                  {price != null && <span className="ml-1 text-sm font-normal text-muted">/ {CYCLE_LABEL[cycle].toLowerCase()}</span>}
                </p>
                <p className="h-5 text-xs text-muted">
                  {price != null && cycle !== 'monthly' && <>about {rupees(perMonth(p, cycle))} a month{s > 0 ? `, ${s}% less than monthly` : ''}</>}
                  {price != null && cycle === 'monthly' && <>per month</>}
                </p>
                <ul className="check-list mt-3 flex-1">
                  <li>{limitText(p.frame_limit)} Frames</li>
                  <li>{p.event_limit == null ? 'Any number of live events' : `${p.event_limit} live events`}</li>
                  <li>
                    {p.seat_limit ?? 'Unlimited'} team {p.seat_limit === 1 ? 'seat' : 'seats'}
                  </li>
                  {added.map((f) => (
                    <li key={f}>{o.feature_labels?.[f] ?? f}</li>
                  ))}
                  {p.gallery_days != null && <li>Galleries open to guests for {p.gallery_days} days</li>}
                </ul>
                {index > 0 && p.features && <p className="mt-1 text-xs text-muted">And everything in {o.plans[index - 1]!.name}.</p>}
                {p.kind === 'paid' && (
                  <Button className="mt-4" variant={current ? 'secondary' : 'primary'} disabled={!canBuy || price == null} onClick={() => onChoose(p, cycle)}>
                    {current ? 'Renew' : 'Choose'} {p.name}
                  </Button>
                )}
              </Card>
            </li>
          )
        })}
      </ul>
      <DarkroomAsk canAsk={o.can_manage} />
    </section>
  )
}

/** 22.5: the custom plan is agreed by hand. */
function DarkroomAsk({ canAsk }: { canAsk: boolean }) {
  const { active, me } = useActiveWorkspace()
  const toast = useToast()
  const [open, setOpen] = useState(false)
  const [f, setF] = useState({ contact_name: '', email: '', phone: '', message: '' })
  const send = useMutation({
    mutationFn: () => billingApi.askDarkroom(active!.org_id, { ...f, phone: f.phone || undefined }),
    onSuccess: () => {
      toast.show('Sent. We will write to you about the Darkroom plan.', 'success')
      setOpen(false)
    },
  })
  return (
    <>
      <p className="mt-3 text-sm text-muted">
        Need more than Panorama, or a plan built around a company? The Darkroom plan is arranged individually.{' '}
        {canAsk && (
          <button type="button" className="font-medium text-brand-700 underline" onClick={() => { setF((x) => ({ ...x, contact_name: x.contact_name || (me?.display_name ?? ''), email: x.email || (me?.email ?? '') })); setOpen(true) }}>
            Ask about Darkroom
          </button>
        )}
      </p>
      <Dialog
        open={open}
        onClose={() => setOpen(false)}
        title="Ask about the Darkroom plan"
        size="sm"
        footer={
          <>
            <Button variant="secondary" onClick={() => setOpen(false)}>Cancel</Button>
            <Button loading={send.isPending} disabled={f.contact_name.trim().length < 2 || !f.email.includes('@') || f.message.trim().length < 10} onClick={() => send.mutate()}>Send</Button>
          </>
        }
      >
        <div className="space-y-3">
          <TextField label="Your name" value={f.contact_name} maxLength={120} onChange={(e) => setF({ ...f, contact_name: e.target.value })} />
          <TextField label="E-mail" type="email" value={f.email} onChange={(e) => setF({ ...f, email: e.target.value })} />
          <TextField label="Phone (optional)" value={f.phone} maxLength={20} onChange={(e) => setF({ ...f, phone: e.target.value })} />
          <TextAreaField label="What do you need?" rows={4} maxLength={2000} value={f.message} onChange={(e) => setF({ ...f, message: e.target.value })} />
          {send.error && <Alert>{send.error.message}</Alert>}
        </div>
      </Dialog>
    </>
  )
}

// ---- checkout ---------------------------------------------------------------------------------------------
function InvoiceTotals({ inv }: { inv: Invoice }) {
  return (
    <div className="rounded-lg border border-line bg-paper p-3 text-sm">
      <ul role="list" className="space-y-1">
        {inv.lines.map((l, i) => (
          <li key={i} className="flex justify-between gap-3">
            <span>{l.description}</span>
            <span>{rupees(l.amount_paise)}</span>
          </li>
        ))}
      </ul>
      <dl className="mt-2 space-y-1 border-t border-line pt-2">
        <div className="flex justify-between"><dt>Subtotal</dt><dd>{rupees(inv.subtotal_paise)}</dd></div>
        {inv.igst_paise > 0 && <div className="flex justify-between"><dt>IGST</dt><dd>{rupees(inv.igst_paise)}</dd></div>}
        {inv.cgst_paise > 0 && <div className="flex justify-between"><dt>CGST</dt><dd>{rupees(inv.cgst_paise)}</dd></div>}
        {inv.sgst_paise > 0 && <div className="flex justify-between"><dt>SGST</dt><dd>{rupees(inv.sgst_paise)}</dd></div>}
        <div className="flex justify-between font-semibold"><dt>Total</dt><dd>{rupees(inv.total_paise)}</dd></div>
      </dl>
    </div>
  )
}

/** Opens when a purchase is chosen. It asks the server to make the order, shows the amounts, and then
 *  (simulated gateway only) offers the practice "pay" buttons. Nothing here ever takes a card. */
export function CheckoutDialog({ org, o, body, label, onClose }: { org: string; o: BillingOverview; body: CheckoutBody | null; label: string; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [order, setOrder] = useState<CheckoutOut | null>(null)
  const [result, setResult] = useState<string | null>(null)
  const [automatic, setAutomatic] = useState(false)
  useEffect(() => {
    setOrder(null)
    setResult(null)
    setAutomatic(false)
  }, [body])
  const addon = body?.kind === 'event_addon' ? body : null
  const refresh = () => void qc.invalidateQueries({ queryKey: billingKey(org) })
  // An add-on changes the event it was bought for. The event is read again on closing, not before:
  // the screen that opened this dialog may disappear with the change, and the receipt with it.
  const close = () => {
    if (addon && result) void qc.invalidateQueries({ queryKey: ['event', addon.event_id] })
    onClose()
  }
  const create = useMutation({ mutationFn: (b: CheckoutBody) => billingApi.checkout(org, b), onSuccess: (r) => setOrder(r) })
  const windowPay = useMutation({
    mutationFn: async () => {
      const w = order!.checkout
      const done = await openRazorpay({
        key: w.key_id!, name: 'EventLens', description: label,
        ...(w.subscription_ref ? { subscription_id: w.subscription_ref } : { order_id: w.order_ref }),
      })
      return done ? billingApi.confirm(org, { invoice_id: order!.invoice.id, ...done }) : null
    },
    onSuccess: (r) => {
      if (!r) return
      setResult(r.state === 'paid' ? 'applied' : 'waiting')
      refresh()
    },
  })
  const sim = useMutation({
    mutationFn: (outcome: 'paid' | 'failed') => billingApi.simulate(org, order!.invoice.id, outcome),
    onSuccess: (r) => {
      setResult(r.result)
      refresh()
      if (r.result === 'applied' || r.result === 'duplicate') toast.show(addon ? 'Payment received.' : 'Payment received. Your plan is updated.', 'success')
    },
  })
  const limit = planLimitOf(create.error)
  return (
    <Dialog open={!!body} onClose={close} title={`Buy ${label}`} size="md" footer={<Button variant="secondary" onClick={close}>{result ? 'Close' : 'Cancel'}</Button>}>
      {!order && (
        <div className="space-y-3">
          <p className="text-sm">
            You are about to buy <strong>{label}</strong>. The amount, with GST, is shown on the next step.
          </p>
          {!o.billing_profile_complete && (
            <Alert tone="neutral">Add your billing details (name, GST number) on this page first if you want them on the invoice. They cannot be added to an invoice afterwards.</Alert>
          )}
          {body?.kind === 'subscription' && (
            <CheckField
              label="Pay automatically from now on"
              hint="Charged again at the end of each period, at the same price, until you turn it off here."
              checked={automatic}
              onChange={(e) => setAutomatic(e.target.checked)}
            />
          )}
          {create.error && <Alert tone={limit ? 'warn' : 'bad'}>{create.error.message}</Alert>}
          <Button loading={create.isPending} disabled={!body} onClick={() => body && create.mutate(automatic && body.kind === 'subscription' ? { ...body, autopay: true } : body)}>
            Continue
          </Button>
        </div>
      )}
      {order && !result && (
        <div className="space-y-3">
          <InvoiceTotals inv={order.invoice} />
          {order.checkout.subscription_ref && order.invoice.total_paise > (o.autopay_ask_above_paise ?? Infinity) && (
            <Alert tone="neutral">For an amount this large your bank asks you to approve every automatic charge, and UPI autopay cannot be used.</Alert>
          )}
          {order.checkout.kind === 'simulated' ? (
            <>
              <Alert tone="warn"><strong>SIMULATED: no money moves.</strong> This is a practice payment service for testing. Choose what the “payment” should do.</Alert>
              {sim.error && <Alert>{sim.error.message}</Alert>}
              <div className="flex flex-wrap gap-2">
                <Button loading={sim.isPending} onClick={() => sim.mutate('paid')}>Simulate a successful payment</Button>
                <Button variant="secondary" disabled={sim.isPending} onClick={() => sim.mutate('failed')}>Simulate a failed payment</Button>
              </div>
            </>
          ) : (
            <>
              <p className="text-sm text-muted">The payment window belongs to Razorpay: your card or bank details go to them, not to this site.</p>
              {windowPay.error && <Alert>{windowPay.error.message}</Alert>}
              <Button loading={windowPay.isPending} onClick={() => windowPay.mutate()}>
                Pay with Razorpay
              </Button>
            </>
          )}
        </div>
      )}
      {order && result && (
        <div className="space-y-3">
          {result === 'applied' || result === 'duplicate' ? (
            <Alert tone="good">
              Paid. Invoice {sim.data?.invoice.number ?? windowPay.data?.invoice?.number ?? ''} was issued{' '}
              {addon ? (
                addon.addon === 'keepsake' ? 'and the gallery now stays open longer.' : 'and sponsors can now be shown on this event.'
              ) : (
                <>
                  and your plan is updated. <Link to="/app/subscription" className="underline" onClick={onClose}>Back to Subscription</Link>
                </>
              )}
            </Alert>
          ) : result === 'waiting' ? (
            <Alert tone="neutral">Your payment is being confirmed. It appears here, with the invoice, in a few minutes; do not pay again.</Alert>
          ) : (
            <Alert tone="warn">The payment did not go through, so nothing was changed. You can try again.</Alert>
          )}
        </div>
      )}
    </Dialog>
  )
}

// ---- passes -----------------------------------------------------------------------------------------------
function ActivateDialog({ org, pass, onClose }: { org: string; pass: PassOut | null; onClose: () => void }) {
  const qc = useQueryClient()
  const toast = useToast()
  const [eventId, setEventId] = useState('')
  const evs = useQuery({ queryKey: ['events', 'event', org], queryFn: () => eventsApi.listKind('event'), enabled: !!pass })
  const act = useMutation({
    mutationFn: () => billingApi.activatePass(org, pass!.id, eventId),
    onSuccess: () => {
      toast.show('The pass is now live for that event.', 'success')
      void qc.invalidateQueries({ queryKey: billingKey(org) })
      onClose()
    },
  })
  const active = (evs.data ?? []).filter((e) => e.state === 'active')
  return (
    <Dialog open={!!pass} onClose={onClose} title="Use this pass for an event" size="sm" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={act.isPending} disabled={!eventId} onClick={() => act.mutate()}>Start the pass</Button></>}>
      <p className="mb-3 text-sm text-muted">
        The pass gives that one event {pass?.frames.toLocaleString('en-IN')} Frames for {pass?.valid_days} days from now. It cannot be moved to another event afterwards.
      </p>
      <SelectField label="Event" value={eventId} onChange={(e) => setEventId(e.target.value)}>
        <option value="">Choose an event</option>
        {active.map((e) => (
          <option key={e.id} value={e.id}>{e.name}</option>
        ))}
      </SelectField>
      {act.error && <Alert className="mt-3">{act.error.message}</Alert>}
    </Dialog>
  )
}

export function PassesPanel({ org, o, onBuy }: { org: string; o: BillingOverview; onBuy: (sku: string, label: string) => void }) {
  const [pass, setPass] = useState<PassOut | null>(null)
  const canBuy = o.can_manage && !o.current.suspended
  const passPage = useClientPagination(o.passes, 10)
  return (
    <section aria-labelledby="pass-h" className="mt-8">
      <h2 id="pass-h" className="font-display text-lg font-semibold">Event Passes</h2>
      <p className="text-sm text-muted">A pass gives one event its own Frames for {o.pass_skus[0]?.valid_days ?? 90} days, without using your plan’s Frames. Buy one, then start it on an event.</p>
      <ul className="mt-3 grid gap-3 sm:grid-cols-2 xl:grid-cols-4" role="list">
        {o.pass_skus.map((s) => (
          <li key={s.sku}>
            <Card className="flex h-full flex-col">
              <h3 className="font-medium">{s.label}</h3>
              <p className="mt-1 text-xl font-semibold">{rupees(s.price_paise)}</p>
              <p className="flex-1 text-xs text-muted">
                {s.count > 1 ? `${s.count} passes, ` : ''}{s.frames.toLocaleString('en-IN')} Frames each, live {s.valid_days} days
              </p>
              <Button className="mt-3" size="sm" variant="secondary" disabled={!canBuy} onClick={() => onBuy(s.sku, s.label)}>
                Buy
              </Button>
            </Card>
          </li>
        ))}
      </ul>
      {o.passes.length > 0 && (
        <>
          <table className="mt-4 w-full text-sm">
            <caption className="sr-only">Your Event Passes</caption>
            <thead>
              <tr className="text-left text-muted"><th className="py-1">Pass</th><th>State</th><th>Event</th><th>Frames</th><th /></tr>
            </thead>
            <tbody>
              {passPage.items.map((p) => (
                <tr key={p.id} className="border-t border-line">
                  <td className="py-2">{p.frames.toLocaleString('en-IN')} Frames</td>
                  <td>{passStateText(p)}{p.state === 'active' && p.expires_at ? `, until ${formatDate(p.expires_at)}` : ''}{p.state === 'unused' ? `, start by ${formatDate(p.activate_by)}` : ''}</td>
                  <td>{p.event_name ?? '—'}</td>
                  <td>{p.frames_used != null ? `${p.frames_used.toLocaleString('en-IN')} used` : '—'}</td>
                  <td className="text-right">
                    {p.state === 'unused' && o.can_manage && !o.current.suspended && <Button size="sm" onClick={() => setPass(p)}>Use for an event</Button>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager
            className="mt-2 border-t border-line pt-2 px-0"
            offset={passPage.offset}
            limit={passPage.limit}
            total={passPage.total}
            onPage={passPage.setOffset}
          />
        </>
      )}
      <ActivateDialog org={org} pass={pass} onClose={() => setPass(null)} />
    </section>
  )
}

// ---- add-ons ----------------------------------------------------------------------------------------------
export function AddOnsPanel({ o, onBuy }: { o: BillingOverview; onBuy: (b: CheckoutBody, label: string) => void }) {
  const paid = o.current.state === 'active' && !o.current.complimentary && o.current.cycle != null
  const [fr, setFr] = useState(1)
  const [se, setSe] = useState(1)
  return (
    <section aria-labelledby="addon-h" className="mt-8">
      <h2 id="addon-h" className="font-display text-lg font-semibold">Add-ons</h2>
      <p className="text-sm text-muted">Add-ons run until the end of your current period and are charged for the days left. They are available on a paid plan.</p>
      <div className="mt-3 grid gap-3 sm:grid-cols-2">
        <Card>
          <h3 className="font-medium">Extra Frames</h3>
          <p className="text-sm text-muted">{o.addons.frames.unit.toLocaleString('en-IN')} Frames for {rupees(o.addons.frames.month_paise)} a month</p>
          <div className="mt-3 flex items-end gap-2">
            <TextField label="Packs of 10,000" type="number" min={1} max={50} value={fr} onChange={(e) => setFr(Math.max(1, Math.min(50, Number(e.target.value) || 1)))} className="w-32" />
            <Button disabled={!paid || !o.can_manage || o.current.suspended} onClick={() => onBuy({ kind: 'addon', addon: 'frames', qty: fr }, `${fr} × extra Frames`)}>Add</Button>
          </div>
        </Card>
        <Card>
          <h3 className="font-medium">Studio seat</h3>
          <p className="text-sm text-muted">One more team member for {rupees(o.addons.seats.month_paise)} a month</p>
          <div className="mt-3 flex items-end gap-2">
            <TextField label="Seats" type="number" min={1} max={50} value={se} onChange={(e) => setSe(Math.max(1, Math.min(50, Number(e.target.value) || 1)))} className="w-32" />
            <Button disabled={!paid || !o.can_manage || o.current.suspended} onClick={() => onBuy({ kind: 'addon', addon: 'seats', qty: se }, `${se} × Studio seat`)}>Add</Button>
          </div>
        </Card>
      </div>
      {!paid && <p className="mt-2 text-sm text-muted">Choose a paid plan above to add Frames or seats.</p>}
    </section>
  )
}

// ---- invoices ---------------------------------------------------------------------------------------------
export function InvoicesPanel({ org }: { org: string }) {
  const [offset, setOffset] = useState(0)
  const limit = 15
  const q = useQuery({
    queryKey: [...billingKey(org), 'invoices', offset, limit],
    queryFn: () => billingApi.invoicesPaged(org, offset, limit),
  })
  const items = q.data?.items ?? []
  const total = q.data?.total ?? 0
  return (
    <section aria-labelledby="inv-h" className="mt-8">
      <h2 id="inv-h" className="font-display text-lg font-semibold">Invoices</h2>
      {q.isPending && <p className="mt-2 text-sm text-muted">Loading…</p>}
      {q.error && <Alert className="mt-2">{q.error.message}</Alert>}
      {q.data && total === 0 && <p className="mt-2 text-sm text-muted">No invoices yet. An invoice is made when a payment is received.</p>}
      {items.length > 0 && (
        <>
          <table className="mt-2 w-full text-sm">
            <caption className="sr-only">Invoices</caption>
            <thead>
              <tr className="text-left text-muted"><th className="py-1">Number</th><th>Date</th><th>For</th><th>Method</th><th className="text-right">Total</th><th>State</th></tr>
            </thead>
            <tbody>
              {items.map((i) => (
                <tr key={i.id} className="border-t border-line">
                  <td className="py-2"><Link className="text-brand-700 underline" to={`/app/subscription/invoices/${i.id}`}>{i.number ?? 'Order (not numbered)'}</Link></td>
                  <td>{formatDate(i.paid_at ?? i.created_at)}</td>
                  <td>{i.description}</td>
                  <td className="text-xs text-muted">
                    {paymentMethodSummary(i)}
                    {i.payment_ref ? ` · ${i.payment_ref}` : ''}
                  </td>
                  <td className="text-right">{rupees(i.total_paise)}</td>
                  <td>{invoiceStateText(i)}</td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager
            className="mt-2 border-t border-line pt-2 px-0"
            offset={offset}
            limit={limit}
            total={total}
            onPage={setOffset}
          />
        </>
      )}
    </section>
  )
}

// ---- billing details ----------------------------------------------------------------------------------------
const STATES: [string, string][] = [
  ['01', 'Jammu and Kashmir'], ['02', 'Himachal Pradesh'], ['03', 'Punjab'], ['04', 'Chandigarh'], ['05', 'Uttarakhand'], ['06', 'Haryana'],
  ['07', 'Delhi'], ['08', 'Rajasthan'], ['09', 'Uttar Pradesh'], ['10', 'Bihar'], ['11', 'Sikkim'], ['12', 'Arunachal Pradesh'], ['13', 'Nagaland'],
  ['14', 'Manipur'], ['15', 'Mizoram'], ['16', 'Tripura'], ['17', 'Meghalaya'], ['18', 'Assam'], ['19', 'West Bengal'], ['20', 'Jharkhand'],
  ['21', 'Odisha'], ['22', 'Chhattisgarh'], ['23', 'Madhya Pradesh'], ['24', 'Gujarat'], ['26', 'Dadra and Nagar Haveli and Daman and Diu'],
  ['27', 'Maharashtra'], ['29', 'Karnataka'], ['30', 'Goa'], ['31', 'Lakshadweep'], ['32', 'Kerala'], ['33', 'Tamil Nadu'], ['34', 'Puducherry'],
  ['35', 'Andaman and Nicobar Islands'], ['36', 'Telangana'], ['37', 'Andhra Pradesh'], ['38', 'Ladakh'],
]

export function DetailsPanel({ org, canManage }: { org: string; canManage: boolean }) {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: [...billingKey(org), 'profile'], queryFn: () => billingApi.profile(org) })
  const [f, setF] = useState<BillingProfile | null>(null)
  useEffect(() => {
    if (q.data && !f) setF(q.data)
  }, [q.data, f])
  const save = useMutation({
    mutationFn: () => billingApi.saveProfile(org, { legal_name: f?.legal_name || null, gstin: f?.gstin || null, address: f?.address || null, state_code: f?.state_code || null, billing_email: f?.billing_email || null }),
    onSuccess: (r) => {
      setF(r)
      toast.show('Billing details saved. They appear on invoices made from now on.', 'success')
      void qc.invalidateQueries({ queryKey: billingKey(org) })
    },
  })
  const set = (k: keyof BillingProfile, v: string) => setF((p) => ({ ...(p as BillingProfile), [k]: v }))
  return (
    <section aria-labelledby="det-h" className="mt-8">
      <h2 id="det-h" className="font-display text-lg font-semibold">Billing details</h2>
      <p className="text-sm text-muted">Printed on invoices made from now on. An invoice that was already issued never changes.</p>
      {f && (
        <Card className="mt-3">
          <form
            className="grid gap-3 sm:grid-cols-2"
            onSubmit={(e) => {
              e.preventDefault()
              save.mutate()
            }}
          >
            <TextField label="Name on invoices" value={f.legal_name ?? ''} onChange={(e) => set('legal_name', e.target.value)} disabled={!canManage} maxLength={150} />
            <TextField label="GST number (optional)" value={f.gstin ?? ''} onChange={(e) => set('gstin', e.target.value.toUpperCase())} disabled={!canManage} maxLength={15} hint="15 characters. The state is taken from it." />
            <SelectField label="State" value={f.state_code ?? ''} onChange={(e) => set('state_code', e.target.value)} disabled={!canManage || !!f.gstin}>
              <option value="">Not set</option>
              {STATES.map(([c, n]) => (
                <option key={c} value={c}>{n}</option>
              ))}
            </SelectField>
            <TextField label="Billing e-mail (optional)" type="email" value={f.billing_email ?? ''} onChange={(e) => set('billing_email', e.target.value)} disabled={!canManage} />
            <TextAreaField className="sm:col-span-2" label="Address" value={f.address ?? ''} onChange={(e) => set('address', e.target.value)} disabled={!canManage} maxLength={400} rows={3} />
            {save.error && <Alert className="sm:col-span-2">{save.error.message}</Alert>}
            {canManage && (
              <div className="sm:col-span-2">
                <Button type="submit" loading={save.isPending}>Save billing details</Button>
              </div>
            )}
          </form>
        </Card>
      )}
    </section>
  )
}
