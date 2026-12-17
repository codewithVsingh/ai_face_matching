import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { adminApi } from '../../api/billing'
import type { AdminPlan, CycleKey, PlatformSettings } from '../../api/billing'
import { Alert, Badge, Button, Card, Dialog, ErrorState, PageHeader, PageSpinner, SelectField, TextField, useToast } from '../../components/ui'
import { CYCLE_LABEL, invoiceStateText } from '../../features/billing/billingModel'
import { formatDate, formatDateTime } from '../../lib/format'
import { limitText, rupees } from '../../lib/plan'

const CYCLES: CycleKey[] = ['monthly', 'quarterly', 'half_yearly', 'annual']

/** Asks for the reason every platform change needs, then runs it. */
function ReasonDialog({ open, title, children, confirm, busy, error, onClose, onSubmit }: { open: boolean; title: string; children?: React.ReactNode; confirm: string; busy: boolean; error?: string; onClose: () => void; onSubmit: (reason: string) => void }) {
  const [reason, setReason] = useState('')
  useEffect(() => {
    if (open) setReason('')
  }, [open])
  return (
    <Dialog open={open} onClose={onClose} title={title} size="sm" footer={<><Button variant="secondary" onClick={onClose}>Cancel</Button><Button loading={busy} disabled={reason.trim().length < 3} onClick={() => onSubmit(reason.trim())}>{confirm}</Button></>}>
      <div className="space-y-3">
        {children}
        <TextField label="Reason (recorded, and shown to the workspace owner)" value={reason} onChange={(e) => setReason(e.target.value)} maxLength={300} />
        {error && <Alert>{error}</Alert>}
      </div>
    </Dialog>
  )
}

// ---- workspaces ------------------------------------------------------------------------------------------------
export function AdminHome() {
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const ov = useQuery({ queryKey: ['admin', 'overview'], queryFn: adminApi.overview })
  const list = useQuery({ queryKey: ['admin', 'workspaces', term], queryFn: () => adminApi.workspaces(term) })
  return (
    <>
      <PageHeader title="Workspaces" subtitle="Every studio workspace on this platform, with its plan and usage." />
      {ov.data && (
        <>
          <div className="stat-row">
            <div className="stat"><small>Workspaces</small><strong>{ov.data.workspaces}</strong></div>
            <div className="stat"><small>Suspended</small><strong>{ov.data.suspended}</strong></div>
            <div className="stat"><small>Paid this month (incl. GST)</small><strong>{rupees(ov.data.paid_this_month_paise)}</strong></div>
            <div className="stat"><small>Monthly estimate</small><strong>{rupees(ov.data.mrr_paise_estimate)}</strong></div>
            <div className="stat"><small>Orders waiting</small><strong>{ov.data.open_orders}</strong></div>
          </div>
          <p className="-mt-4 mb-4 text-xs text-muted">
            {ov.data.note} Payment service: {ov.data.gateway.provider === 'none' ? 'not switched on' : ov.data.gateway.provider === 'fake' ? 'SIMULATED (no money moves)' : ov.data.gateway.provider}.
          </p>
          <p className="mb-4 text-sm text-muted">
            By plan: {Object.entries(ov.data.by_plan).map(([k, n]) => `${k} ${n}`).join(' · ')}
          </p>
        </>
      )}
      <form className="mb-4 flex gap-2" onSubmit={(e) => { e.preventDefault(); setTerm(q.trim()) }}>
        <TextField label="Search by workspace name or owner e-mail" value={q} onChange={(e) => setQ(e.target.value)} className="max-w-md flex-1" />
        <Button type="submit" className="self-end">Search</Button>
      </form>
      {list.isPending && <PageSpinner />}
      {list.error && <ErrorState message={list.error.message} onRetry={() => list.refetch()} />}
      {list.data && (
        <table className="w-full text-sm">
          <caption className="sr-only">Workspaces</caption>
          <thead><tr className="text-left text-muted"><th className="py-1">Workspace</th><th>Owner</th><th>Plan</th><th>Frames</th><th>Events</th><th>Seats</th><th /></tr></thead>
          <tbody>
            {list.data.items.map((w) => (
              <tr key={w.id} className="border-t border-line">
                <td className="py-2"><Link className="text-brand-700 underline" to={`/admin/workspaces/${w.id}`}>{w.name}</Link></td>
                <td>{w.owners[0]?.email ?? '—'}</td>
                <td>{w.plan_name}{w.state !== 'active' && w.state !== 'founders' ? ` (${w.state.replace('_', ' ')})` : ''}</td>
                <td>{w.frames_used.toLocaleString('en-IN')} / {limitText(w.frame_limit)}</td>
                <td>{w.events_used}</td>
                <td>{w.seats_used}</td>
                <td>{w.suspended && <Badge tone="bad">Suspended</Badge>}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      {list.data && list.data.items.length === 0 && <p className="text-sm text-muted">No workspace matches.</p>}
    </>
  )
}

type Action = 'plan' | 'limits' | 'extend' | 'pass' | 'suspend' | 'unsuspend' | 'payment' | null

export function AdminWorkspace() {
  const { orgId = '' } = useParams()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'workspace', orgId], queryFn: () => adminApi.workspace(orgId) })
  const plans = useQuery({ queryKey: ['admin', 'plans'], queryFn: adminApi.plans })
  const [act, setAct] = useState<Action>(null)
  const [plan, setPlan] = useState('lens')
  const [cycle, setCycle] = useState<CycleKey>('monthly')
  const [months, setMonths] = useState(1)
  const [frames, setFrames] = useState('')
  const [events, setEvents] = useState('')
  const [seats, setSeats] = useState('')
  const [days, setDays] = useState(7)
  const [sku, setSku] = useState('single')
  const [ref, setRef] = useState('')
  const [buyPlan, setBuyPlan] = useState('lens')
  const [buyCycle, setBuyCycle] = useState<CycleKey>('annual')
  const done = (msg: string) => {
    toast.show(msg, 'success')
    setAct(null)
    void qc.invalidateQueries({ queryKey: ['admin'] })
  }
  const run = useMutation({
    mutationFn: async (reason: string) => {
      switch (act) {
        case 'plan': return adminApi.changePlan(orgId, { plan, cycle: plans.data?.find((p) => p.key === plan)?.kind === 'paid' ? cycle : null, period_months: months, reason })
        case 'limits': return adminApi.setLimits(orgId, { ...(frames ? { frames: Number(frames) } : {}), ...(events ? { events: Number(events) } : {}), ...(seats ? { seats: Number(seats) } : {}), reason })
        case 'extend': return adminApi.extend(orgId, { days, reason })
        case 'pass': return adminApi.grantPass(orgId, { sku, reason })
        case 'suspend': return adminApi.suspend(orgId, reason)
        case 'unsuspend': return adminApi.unsuspend(orgId, reason)
        case 'payment': return adminApi.recordPayment(orgId, { kind: 'subscription', plan: buyPlan, cycle: buyCycle, reference: ref, reason })
        default: throw new Error('Nothing chosen')
      }
    },
    onSuccess: () => done('Done. The workspace owner was told.'),
  })
  const markPaid = useMutation({ mutationFn: (v: { id: string; reason: string }) => adminApi.markPaid(v.id, { reference: ref || 'manual', reason: v.reason }), onSuccess: () => done('Marked as paid.') })
  const credit = useMutation({ mutationFn: (v: { id: string; reason: string }) => adminApi.creditNote(v.id, v.reason), onSuccess: () => done('Credit note issued.') })
  const [invAct, setInvAct] = useState<{ id: string; kind: 'paid' | 'credit' } | null>(null)

  if (q.isPending) return <PageSpinner />
  if (q.error || !q.data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />
  const w = q.data
  const buyable = (plans.data ?? []).filter((p) => p.kind === 'paid')
  const paidPlan = (plans.data ?? []).find((p) => p.key === plan)?.kind === 'paid'
  return (
    <>
      <PageHeader title={w.name} subtitle={`Created ${formatDate(w.created_at)} · owner ${w.owners[0]?.email ?? '—'}${w.owners[0]?.verified ? '' : ' (e-mail not confirmed)'}`} />
      {w.suspended && <Alert tone="bad" className="mb-4">Suspended {w.suspended_at ? formatDate(w.suspended_at) : ''}: {w.suspended_reason}. The owner can still view and download everything.</Alert>}
      <div className="stat-row">
        <div className="stat"><small>Plan</small><strong>{w.plan_name}</strong><small>{w.state}{w.period_end ? ` · until ${formatDate(w.period_end)}` : ''}{w.subscription?.complimentary ? ' · complimentary' : ''}</small></div>
        <div className="stat"><small>Frames</small><strong>{w.frames_used.toLocaleString('en-IN')} / {limitText(w.frame_limit)}</strong></div>
        <div className="stat"><small>Events · seats</small><strong>{w.event_count} · {w.seats_used}</strong></div>
        <div className="stat"><small>Photos</small><strong>{w.photo_count.toLocaleString('en-IN')}</strong></div>
      </div>
      <p className="mb-4 text-xs text-muted">Counts only: this console never shows a workspace’s photos, faces, guests or clients.</p>
      <div className="mb-6 flex flex-wrap gap-2">
        <Button variant="secondary" onClick={() => setAct('plan')}>Change plan</Button>
        <Button variant="secondary" onClick={() => setAct('limits')}>Set limits</Button>
        <Button variant="secondary" onClick={() => setAct('extend')}>Extend period</Button>
        <Button variant="secondary" onClick={() => setAct('pass')}>Grant passes</Button>
        <Button variant="secondary" onClick={() => setAct('payment')}>Record a payment</Button>
        {w.suspended ? <Button onClick={() => setAct('unsuspend')}>Unsuspend</Button> : <Button variant="danger" onClick={() => setAct('suspend')}>Suspend</Button>}
      </div>
      {w.subscription && Object.keys(w.subscription.overrides).length > 0 && <p className="mb-4 text-sm">Limit overrides: {Object.entries(w.subscription.overrides).map(([k, v]) => `${k} ${v}`).join(', ')}</p>}
      <Card className="mb-6">
        <h2 className="font-medium">Invoices</h2>
        <table className="mt-2 w-full text-sm">
          <thead><tr className="text-left text-muted"><th className="py-1">Number</th><th>Date</th><th className="text-right">Total</th><th>State</th><th /></tr></thead>
          <tbody>
            {w.invoices.map((i) => (
              <tr key={i.id} className="border-t border-line">
                <td className="py-2">{i.number ?? 'Order'}</td>
                <td>{formatDate(i.paid_at ?? i.created_at)}</td>
                <td className="text-right">{rupees(i.total_paise)}</td>
                <td>{invoiceStateText(i)}</td>
                <td className="space-x-2 text-right">
                  {i.state === 'open' && <Button size="sm" variant="secondary" onClick={() => setInvAct({ id: i.id, kind: 'paid' })}>Mark paid</Button>}
                  {i.state === 'paid' && i.series === 'INV' && <Button size="sm" variant="secondary" onClick={() => setInvAct({ id: i.id, kind: 'credit' })}>Credit note</Button>}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
        {w.invoices.length === 0 && <p className="mt-2 text-sm text-muted">None.</p>}
      </Card>
      <Card>
        <h2 className="font-medium">What the platform changed (also shown to the owner as “Platform support”)</h2>
        <ul role="list" className="mt-2 space-y-1 text-sm">
          {w.admin_actions.map((a, n) => (
            <li key={n}>{formatDateTime(a.at)} · {a.action.replace('admin.', '').replace(/_/g, ' ')} · {a.reason}</li>
          ))}
          {w.admin_actions.length === 0 && <li className="text-muted">Nothing yet.</li>}
        </ul>
      </Card>

      <ReasonDialog open={act === 'plan'} title="Change plan without payment" confirm="Change plan" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <SelectField label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
          {(plans.data ?? []).map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
        </SelectField>
        {paidPlan && (
          <>
            <SelectField label="Billing period label" value={cycle} onChange={(e) => setCycle(e.target.value as CycleKey)}>
              {CYCLES.map((c) => <option key={c} value={c}>{CYCLE_LABEL[c]}</option>)}
            </SelectField>
            <TextField label="Given for (months)" type="number" min={1} max={36} value={months} onChange={(e) => setMonths(Number(e.target.value) || 1)} />
          </>
        )}
      </ReasonDialog>
      <ReasonDialog open={act === 'limits'} title="Set limits for this workspace" confirm="Save limits" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <p className="text-sm text-muted">Leave a box empty to keep the plan’s own limit.</p>
        <TextField label="Frames" type="number" min={0} value={frames} onChange={(e) => setFrames(e.target.value)} />
        <TextField label="Live events" type="number" min={0} value={events} onChange={(e) => setEvents(e.target.value)} />
        <TextField label="Team seats" type="number" min={1} value={seats} onChange={(e) => setSeats(e.target.value)} />
      </ReasonDialog>
      <ReasonDialog open={act === 'extend'} title="Extend the paid period" confirm="Extend" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <TextField label="Days to add" type="number" min={1} max={366} value={days} onChange={(e) => setDays(Number(e.target.value) || 1)} />
      </ReasonDialog>
      <ReasonDialog open={act === 'pass'} title="Grant Event Passes" confirm="Grant" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <SelectField label="Pass" value={sku} onChange={(e) => setSku(e.target.value)}>
          <option value="single">Single pass</option>
          <option value="pack5">Pack of 5</option>
          <option value="pack15">Pack of 15</option>
          <option value="pack40">Pack of 40</option>
          <option value="plus">Plus pass</option>
        </SelectField>
      </ReasonDialog>
      <ReasonDialog open={act === 'payment'} title="Record a payment made outside the gateway" confirm="Record payment" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <SelectField label="Plan bought" value={buyPlan} onChange={(e) => setBuyPlan(e.target.value)}>
          {buyable.map((p: AdminPlan) => <option key={p.key} value={p.key}>{p.name}</option>)}
        </SelectField>
        <SelectField label="Billing period" value={buyCycle} onChange={(e) => setBuyCycle(e.target.value as CycleKey)}>
          {CYCLES.map((c) => <option key={c} value={c}>{CYCLE_LABEL[c]}</option>)}
        </SelectField>
        <TextField label="Bank or UPI reference" value={ref} onChange={(e) => setRef(e.target.value)} maxLength={80} />
      </ReasonDialog>
      <ReasonDialog open={act === 'suspend'} title="Suspend this workspace" confirm="Suspend" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <p className="text-sm text-muted">Uploading, new events and new share links stop, and the public portfolio goes offline. Nothing is deleted or hidden from the owner.</p>
      </ReasonDialog>
      <ReasonDialog open={act === 'unsuspend'} title="Unsuspend this workspace" confirm="Unsuspend" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)} />
      <ReasonDialog open={!!invAct} title={invAct?.kind === 'paid' ? 'Mark this order as paid' : 'Issue a credit note'} confirm={invAct?.kind === 'paid' ? 'Mark paid' : 'Issue credit note'} busy={markPaid.isPending || credit.isPending} error={markPaid.error?.message ?? credit.error?.message} onClose={() => setInvAct(null)}
        onSubmit={(r) => { if (!invAct) return; (invAct.kind === 'paid' ? markPaid : credit).mutate({ id: invAct.id, reason: r }, { onSuccess: () => setInvAct(null) }) }}>
        {invAct?.kind === 'paid' && <TextField label="Bank or UPI reference" value={ref} onChange={(e) => setRef(e.target.value)} maxLength={80} />}
      </ReasonDialog>
    </>
  )
}

// ---- catalogue ---------------------------------------------------------------------------------------------------
export function AdminPlans() {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'plans'], queryFn: adminApi.plans })
  const [edit, setEdit] = useState<AdminPlan | null>(null)
  const [f, setF] = useState({ name: '', frames: '', events: '', seats: '', active: true, prices: {} as Record<string, string> })
  const open = (p: AdminPlan) => {
    setEdit(p)
    setF({ name: p.name, frames: p.frame_limit?.toString() ?? '', events: p.event_limit?.toString() ?? '', seats: p.seat_limit?.toString() ?? '', active: p.active, prices: Object.fromEntries(CYCLES.map((c) => [c, p.prices[c] != null ? String(p.prices[c]! / 100) : ''])) })
  }
  const save = useMutation({
    mutationFn: (reason: string) =>
      adminApi.editPlan(edit!.key, {
        name: f.name, frame_limit: f.frames ? Number(f.frames) : null, event_limit: f.events ? Number(f.events) : null, seat_limit: f.seats ? Number(f.seats) : null, active: f.active,
        prices: Object.fromEntries(CYCLES.filter((c) => f.prices[c]).map((c) => [c, Math.round(Number(f.prices[c]) * 100)])), reason,
      }),
    onSuccess: () => {
      toast.show('Plan saved. It applies to new purchases only.', 'success')
      setEdit(null)
      void qc.invalidateQueries({ queryKey: ['admin', 'plans'] })
    },
  })
  return (
    <>
      <PageHeader title="Plans and prices" subtitle="Changes apply to new purchases. An invoice that was issued keeps the price it was made with, and a running plan keeps its period." />
      <Alert tone="warn" className="mb-4">The seeded plans and prices are drafts from the market research, not settled commercial terms (open decision D19). Prices are before GST, in rupees.</Alert>
      {q.isPending && <PageSpinner />}
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      {q.data && (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-muted"><th className="py-1">Plan</th><th>Frames</th><th>Events</th><th>Seats</th>{CYCLES.map((c) => <th key={c}>{CYCLE_LABEL[c]}</th>)}<th /></tr></thead>
          <tbody>
            {q.data.map((p) => (
              <tr key={p.key} className="border-t border-line">
                <td className="py-2">{p.name}{!p.active && <Badge className="ml-2">Off sale</Badge>}<span className="block text-xs text-muted">{p.kind}</span></td>
                <td>{limitText(p.frame_limit)}</td><td>{limitText(p.event_limit)}</td><td>{limitText(p.seat_limit)}</td>
                {CYCLES.map((c) => <td key={c}>{p.prices[c] != null ? rupees(p.prices[c]) : '—'}</td>)}
                <td className="text-right"><Button size="sm" variant="secondary" onClick={() => open(p)}>Edit</Button></td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
      <ReasonDialog open={!!edit} title={`Edit ${edit?.name ?? ''}`} confirm="Save plan" busy={save.isPending} error={save.error?.message} onClose={() => setEdit(null)} onSubmit={(r) => save.mutate(r)}>
        <TextField label="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <div className="grid grid-cols-3 gap-2">
          <TextField label="Frames" type="number" value={f.frames} onChange={(e) => setF({ ...f, frames: e.target.value })} hint="Empty = no limit" />
          <TextField label="Events" type="number" value={f.events} onChange={(e) => setF({ ...f, events: e.target.value })} />
          <TextField label="Seats" type="number" value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} />
        </div>
        {edit?.kind === 'paid' && (
          <div className="grid grid-cols-2 gap-2">
            {CYCLES.map((c) => <TextField key={c} label={`${CYCLE_LABEL[c]} (₹)`} type="number" min={0} value={f.prices[c] ?? ''} onChange={(e) => setF({ ...f, prices: { ...f.prices, [c]: e.target.value } })} />)}
          </div>
        )}
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> For sale</label>
      </ReasonDialog>
    </>
  )
}

// ---- all invoices ----------------------------------------------------------------------------------------------------
export function AdminInvoices() {
  const [state, setState] = useState('')
  const q = useQuery({ queryKey: ['admin', 'invoices', state], queryFn: () => adminApi.invoices(state || undefined) })
  return (
    <>
      <PageHeader title="Invoices" subtitle="Every order and invoice, newest first." />
      <SelectField label="Show" value={state} onChange={(e) => setState(e.target.value)} className="mb-4 max-w-xs">
        <option value="">All</option>
        <option value="open">Waiting for payment</option>
        <option value="paid">Paid</option>
        <option value="void">Cancelled</option>
      </SelectField>
      {q.isPending && <PageSpinner />}
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      {q.data && (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-muted"><th className="py-1">Number</th><th>Workspace</th><th>Date</th><th className="text-right">Total</th><th>State</th></tr></thead>
          <tbody>
            {q.data.items.map((i) => (
              <tr key={i.id} className="border-t border-line">
                <td className="py-2">{i.number ?? 'Order'}{i.simulated && <Badge tone="warn" className="ml-2">Simulated</Badge>}</td>
                <td>{i.org_id ? <Link className="text-brand-700 underline" to={`/admin/workspaces/${i.org_id}`}>{i.org_name}</Link> : '—'}</td>
                <td>{formatDate(i.paid_at ?? i.created_at)}</td>
                <td className="text-right">{rupees(i.total_paise)}</td>
                <td>{invoiceStateText(i)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}

// ---- the platform's own details ----------------------------------------------------------------------------------
export function AdminSettings() {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'settings'], queryFn: adminApi.settings })
  const [f, setF] = useState<PlatformSettings | null>(null)
  const [ask, setAsk] = useState(false)
  useEffect(() => {
    if (q.data && !f) setF(q.data)
  }, [q.data, f])
  const save = useMutation({
    mutationFn: (reason: string) => adminApi.saveSettings({ supplier_name: f?.supplier_name || null, supplier_gstin: f?.supplier_gstin || null, supplier_address: f?.supplier_address || null, sac_code: f?.sac_code || null, invoice_footer: f?.invoice_footer || null, grace_days: f?.grace_days ?? 7, reason }),
    onSuccess: (r) => {
      setF(r)
      setAsk(false)
      toast.show('Saved. New invoices use these details.', 'success')
      void qc.invalidateQueries({ queryKey: ['admin', 'settings'] })
    },
  })
  const set = (k: keyof PlatformSettings, v: string) => setF((p) => ({ ...(p as PlatformSettings), [k]: v }))
  return (
    <>
      <PageHeader title="Platform settings" subtitle="The supplier details printed on every invoice, and how long a lapsed plan keeps working." />
      <Alert tone="warn" className="mb-4">An invoice is a certified tax invoice only when the supplier’s name, GST number and address are set and have been checked by your accountant (open decision D19). Until then every invoice says so.</Alert>
      {q.isPending && <PageSpinner />}
      {f && (
        <Card>
          <div className="grid gap-3 sm:grid-cols-2">
            <TextField label="Supplier legal name" value={f.supplier_name ?? ''} onChange={(e) => set('supplier_name', e.target.value)} maxLength={150} />
            <TextField label="Supplier GST number" value={f.supplier_gstin ?? ''} onChange={(e) => set('supplier_gstin', e.target.value.toUpperCase())} maxLength={15} />
            <TextField label="Service code (SAC)" value={f.sac_code ?? ''} onChange={(e) => set('sac_code', e.target.value)} maxLength={12} />
            <TextField label="Grace days after a plan ends" type="number" min={0} max={60} value={f.grace_days} onChange={(e) => setF({ ...f, grace_days: Number(e.target.value) || 0 })} />
            <TextField className="sm:col-span-2" label="Supplier address" value={f.supplier_address ?? ''} onChange={(e) => set('supplier_address', e.target.value)} maxLength={400} />
            <TextField className="sm:col-span-2" label="Invoice footer" value={f.invoice_footer ?? ''} onChange={(e) => set('invoice_footer', e.target.value)} maxLength={400} />
          </div>
          <Button className="mt-4" onClick={() => setAsk(true)}>Save settings</Button>
        </Card>
      )}
      <ReasonDialog open={ask} title="Save platform settings" confirm="Save" busy={save.isPending} error={save.error?.message} onClose={() => setAsk(false)} onSubmit={(r) => save.mutate(r)} />
    </>
  )
}

// ---- payment events --------------------------------------------------------------------------------------------------
export function AdminWebhooks() {
  const q = useQuery({ queryKey: ['admin', 'webhooks'], queryFn: adminApi.webhooks })
  return (
    <>
      <PageHeader title="Payment events" subtitle="The messages the payment service sent, newest first. Only ids and amounts are kept." />
      {q.isPending && <PageSpinner />}
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      {q.data && q.data.length === 0 && <p className="text-sm text-muted">Nothing has arrived yet.</p>}
      {q.data && q.data.length > 0 && (
        <table className="w-full text-sm">
          <thead><tr className="text-left text-muted"><th className="py-1">Received</th><th>Service</th><th>Event</th><th>Result</th><th className="text-right">Amount</th></tr></thead>
          <tbody>
            {q.data.map((r) => (
              <tr key={r.id} className="border-t border-line">
                <td className="py-2">{formatDateTime(r.received_at)}</td>
                <td>{r.provider === 'fake' ? 'Simulated' : r.provider}</td>
                <td>{r.kind ?? '—'}</td>
                <td>{r.state}{r.note ? `: ${r.note}` : ''}</td>
                <td className="text-right">{r.amount_paise != null ? rupees(r.amount_paise) : '—'}</td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </>
  )
}
