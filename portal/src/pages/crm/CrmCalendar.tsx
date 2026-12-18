import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link } from 'react-router'
import { crmApi } from '../../api/crm'
import type { CalItem } from '../../api/crm'
import { Alert, Badge, Button, Card, CheckField, ConfirmDialog, Dialog, Icon, PageHeader, PageSpinner, TextField, buttonClass } from '../../components/ui'
import { addDaysIso, day, todayIso, useCrm } from '../../features/crm/bits'
import { cn } from '../../lib/format'
import { calLink } from './CrmDashboard'

const KIND_LABEL: Record<CalItem['kind'], string> = { appointment: 'Appointment', shoot: 'Shoot', delivery: 'Delivery due', invoice_due: 'Invoice due', follow_up: 'Follow-up' }
const monthStart = (iso: string) => `${iso.slice(0, 7)}-01`
const addMonths = (iso: string, n: number) => {
  const d = new Date(`${iso}T00:00:00`)
  d.setMonth(d.getMonth() + n, 1)
  return d.toLocaleDateString('en-CA')
}
const monthEnd = (start: string) => addDaysIso(addMonths(start, 1), -1)

function AppointmentDialog({ open, onClose, date }: { open: boolean; onClose: () => void; date: string }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const jobs = useQuery({ queryKey: ['crm', org, 'jobs', '', ''], queryFn: () => crmApi.jobs(org), enabled: !!org && open })
  const [f, setF] = useState({ title: '', kind: 'meeting', date, from: '10:00', to: '11:00', location: '', job_id: '' })
  const bad = f.to <= f.from
  const save = useMutation({
    mutationFn: () =>
      crmApi.addAppointment(org, {
        title: f.title.trim(),
        kind: f.kind,
        starts_at: new Date(`${f.date}T${f.from}`).toISOString(),
        ends_at: new Date(`${f.date}T${f.to}`).toISOString(),
        tz: Intl.DateTimeFormat().resolvedOptions().timeZone || 'UTC',
        location: f.location.trim() || null,
        job_id: f.job_id || null,
      }),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onClose()
    },
  })
  return (
    <Dialog open={open} onClose={onClose} title="New appointment">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (f.title.trim() && !bad) save.mutate()
        }}
      >
        <TextField label="Title" value={f.title} maxLength={160} required autoFocus onChange={(e) => setF({ ...f, title: e.target.value })} />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <TextField label="Date" type="date" value={f.date} required onChange={(e) => setF({ ...f, date: e.target.value })} />
          <TextField label="From" type="time" value={f.from} required onChange={(e) => setF({ ...f, from: e.target.value })} />
          <TextField label="To" type="time" value={f.to} required onChange={(e) => setF({ ...f, to: e.target.value })} error={bad ? 'After the start' : null} />
        </div>
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Type</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.kind} onChange={(e) => setF({ ...f, kind: e.target.value })}>
              <option value="meeting">Meeting</option>
              <option value="consultation">Consultation</option>
              <option value="shoot">Shoot</option>
              <option value="other">Other</option>
            </select>
          </label>
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Job (optional)</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.job_id} onChange={(e) => setF({ ...f, job_id: e.target.value })}>
              <option value="">Not for a job</option>
              {jobs.data?.map((j) => (
                <option key={j.id} value={j.id}>
                  {j.name}
                </option>
              ))}
            </select>
          </label>
        </div>
        <TextField label="Where (optional)" value={f.location} maxLength={200} onChange={(e) => setF({ ...f, location: e.target.value })} />
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!f.title.trim() || bad}>
            Add appointment
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

/** Shoots, appointments, delivery dates, follow-ups and (with finance access) invoice due dates in one month, as a grid and as a day-by-day list. */
/** 22.7: a subscription address a calendar app (Google, Apple, Outlook) keeps up to date by itself */
function FeedCard({ org, financeView }: { org: string; financeView: boolean }) {
  const qc = useQueryClient()
  const key = ['crm', org, 'calendar-feed']
  const q = useQuery({ queryKey: key, queryFn: () => crmApi.calendarFeed(org) })
  const [invoices, setInvoices] = useState(false)
  const [replacing, setReplacing] = useState(false)
  const [copied, setCopied] = useState(false)
  const set = useMutation({ mutationFn: (j: { enabled: boolean; invoices: boolean }) => crmApi.setCalendarFeed(org, j), onSuccess: (r) => qc.setQueryData(key, r) })
  const replace = useMutation({
    mutationFn: () => crmApi.replaceCalendarFeed(org),
    onSuccess: (r) => {
      qc.setQueryData(key, r)
      setReplacing(false)
    },
  })
  if (!q.data) return q.error ? <Alert>{q.error.message}</Alert> : null
  const url = q.data.path ? `${window.location.origin}${q.data.path}` : ''
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Subscribe in your calendar app</h2>
      <p className="mt-1 text-sm text-muted">
        Your shoots, appointments, deliveries and follow-ups appear in Google Calendar, Apple Calendar or Outlook and stay up to date. Never an amount, never a client’s address. Anyone who has the address can read the calendar, so keep it to yourself.
      </p>
      {set.error && <Alert className="mt-3">{set.error.message}</Alert>}
      {q.data.enabled ? (
        <div className="mt-3 space-y-3">
          <label className="block text-sm">
            <span className="mb-1 block font-medium">Calendar address</span>
            <input readOnly className="h-10 w-full rounded-lg border border-line-strong bg-paper px-3 text-sm" value={url} onFocus={(e) => e.currentTarget.select()} />
          </label>
          <p className="text-sm text-muted">{q.data.invoices ? 'Invoice due dates are included.' : 'Invoice due dates are not included.'} Calendar apps refresh it every few hours.</p>
          <div className="flex flex-wrap gap-2">
            <Button
              size="sm"
              onClick={() => {
                void navigator.clipboard?.writeText(url).then(() => setCopied(true))
              }}
            >
              {copied ? 'Copied' : 'Copy address'}
            </Button>
            <Button size="sm" variant="secondary" onClick={() => setReplacing(true)}>
              Make a new address
            </Button>
            <Button size="sm" variant="ghost" loading={set.isPending} onClick={() => set.mutate({ enabled: false, invoices: false })}>
              Switch off
            </Button>
          </div>
        </div>
      ) : (
        <div className="mt-3 space-y-3">
          {financeView && <CheckField label="Include invoice due dates (no amounts)" checked={invoices} onChange={(e) => setInvoices(e.target.checked)} />}
          <Button size="sm" loading={set.isPending} onClick={() => set.mutate({ enabled: true, invoices: financeView && invoices })}>
            Switch on the calendar address
          </Button>
        </div>
      )}
      <ConfirmDialog open={replacing} title="Make a new calendar address?" confirmLabel="Make a new address" busy={replace.isPending} error={replace.error?.message} onConfirm={() => replace.mutate()} onClose={() => setReplacing(false)}>
        The old address stops working. Apps that use it will show nothing until you subscribe again with the new one.
      </ConfirmDialog>
    </Card>
  )
}

export default function CrmCalendar() {
  const { org, canManage, financeView } = useCrm()
  const [start, setStart] = useState(() => monthStart(todayIso()))
  const [adding, setAdding] = useState(false)
  const end = monthEnd(start)
  const q = useQuery({ queryKey: ['crm', org, 'calendar', start], queryFn: () => crmApi.calendar(org, start, end), enabled: !!org })
  const first = new Date(`${start}T00:00:00`)
  const lead = (first.getDay() + 6) % 7 // Monday first
  const days = Array.from({ length: new Date(first.getFullYear(), first.getMonth() + 1, 0).getDate() }, (_, i) => addDaysIso(start, i))
  const spans = (i: CalItem, d: string) => d >= i.day && d <= (i.end_day ?? i.day)
  const byDay = (d: string) => (q.data ?? []).filter((i) => spans(i, d))
  const agenda = days.map((d) => ({ d, items: byDay(d) })).filter((x) => x.items.length)
  const label = first.toLocaleDateString(undefined, { month: 'long', year: 'numeric' })
  return (
    <div className="space-y-5">
      <PageHeader
        title="Calendar"
        subtitle="Shoots, appointments, delivery dates and follow-ups in one place."
        actions={
          <>
            <a className={buttonClass('secondary', 'md')} href={crmApi.icsUrl(org, start, end)} download>
              <Icon name="download" />
              Calendar file (.ics)
            </a>
            {canManage && (
              <Button icon={<Icon name="plus" />} onClick={() => setAdding(true)}>
                New appointment
              </Button>
            )}
          </>
        }
      />
      <div className="flex items-center justify-between gap-3">
        <Button variant="secondary" size="sm" onClick={() => setStart(addMonths(start, -1))} aria-label="Previous month">
          <Icon name="chevronLeft" />
        </Button>
        <h2 className="font-display text-xl font-semibold" aria-live="polite">
          {label}
        </h2>
        <Button variant="secondary" size="sm" onClick={() => setStart(addMonths(start, 1))} aria-label="Next month">
          <Icon name="arrow" />
        </Button>
      </div>
      {q.isPending && <PageSpinner />}
      {q.error && <Alert>{q.error.message}</Alert>}
      {q.data && (
        <>
          <div className="hidden md:block" aria-hidden="true">
            <div className="grid grid-cols-7 gap-px overflow-hidden rounded-xl border border-line bg-line text-sm">
              {['Mon', 'Tue', 'Wed', 'Thu', 'Fri', 'Sat', 'Sun'].map((w) => (
                <div key={w} className="bg-paper px-2 py-1.5 font-medium text-muted">
                  {w}
                </div>
              ))}
              {Array.from({ length: lead }, (_, i) => (
                <div key={`b${i}`} className="min-h-24 bg-paper/60" />
              ))}
              {days.map((d) => {
                const items = byDay(d)
                return (
                  <div key={d} className={cn('min-h-24 bg-surface p-1.5', d === todayIso() && 'ring-2 ring-inset ring-brand-600')}>
                    <p className="text-xs font-medium text-muted">{Number(d.slice(8))}</p>
                    <ul role="list" className="mt-1 space-y-0.5">
                      {items.slice(0, 3).map((i, k) => (
                        <li key={k} className="truncate rounded bg-brand-50 px-1.5 py-0.5 text-xs text-brand-700" title={`${KIND_LABEL[i.kind]}: ${i.title}`}>
                          {i.title}
                        </li>
                      ))}
                      {items.length > 3 && <li className="text-xs text-muted">+{items.length - 3} more</li>}
                    </ul>
                  </div>
                )
              })}
            </div>
          </div>
          <Card>
            <h2 className="font-display text-lg font-semibold">Day by day</h2>
            {agenda.length === 0 ? (
              <p className="mt-3 text-[15px] text-muted">Nothing in {label}.</p>
            ) : (
              <ol className="mt-3 divide-y divide-line">
                {agenda.map(({ d, items }) => (
                  <li key={d} className="py-3">
                    <h3 className="text-sm font-semibold">{day(d)}</h3>
                    <ul role="list" className="mt-1.5 space-y-1.5">
                      {items.map((i, k) => (
                        <li key={k} className="flex flex-wrap items-center justify-between gap-2">
                          <Link to={calLink(i)} className="text-[15px] hover:underline">
                            {i.start_at && !i.all_day ? `${new Date(i.start_at).toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })} · ` : ''}
                            {i.title}
                          </Link>
                          <Badge>{KIND_LABEL[i.kind]}</Badge>
                        </li>
                      ))}
                    </ul>
                  </li>
                ))}
              </ol>
            )}
          </Card>
        </>
      )}
      {canManage && <FeedCard org={org} financeView={financeView} />}
      {adding && <AppointmentDialog open onClose={() => setAdding(false)} date={todayIso() >= start && todayIso() <= end ? todayIso() : start} />}
    </div>
  )
}
