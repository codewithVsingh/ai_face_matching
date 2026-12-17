import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { crmApi, membersApi } from '../../api/crm'
import type { Job, ProgressStep } from '../../api/crm'
import { events } from '../../api/photographer'
import { Alert, Badge, Button, Card, ConfirmDialog, Dialog, PageHeader, PageSpinner, TextField } from '../../components/ui'
import { day, DocStateBadge, KIND_LABEL, useCrm, useCurrency } from '../../features/crm/bits'
import { formatMoney, parseMajor } from '../../features/crm/money'
import { NewDocDialog } from '../../features/crm/NewDocDialog'
import { NotesPanel } from '../../features/crm/NotesPanel'
import { cn } from '../../lib/format'
import { JOB_STATE_LABEL, JobDialog } from './Jobs'

const STEP_MARK: Record<ProgressStep['state'], string> = { done: 'Done', current: 'In progress', todo: 'To do', na: 'Not needed' }

function Progress({ jobId }: { jobId: string }) {
  const { org } = useCrm()
  const q = useQuery({ queryKey: ['crm', org, 'progress', jobId], queryFn: () => crmApi.progress(org, jobId), enabled: !!org })
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">From enquiry to payment</h2>
      <p className="text-sm text-muted">Read from your real records: nothing here is a status you have to remember to update.</p>
      {q.isPending && <p className="mt-3 text-sm text-muted">Loading…</p>}
      {q.error && <Alert className="mt-3">{q.error.message}</Alert>}
      <ol className="mt-4 space-y-2.5">
        {q.data?.steps.map((s, i) => (
          <li key={s.key} className="flex items-start gap-3" aria-current={q.data.current === s.key ? 'step' : undefined}>
            <span
              aria-hidden="true"
              className={cn('mt-0.5 grid size-6 shrink-0 place-items-center rounded-full border text-xs font-semibold', s.state === 'done' ? 'border-sage-700 bg-sage-50 text-sage-700' : s.state === 'current' ? 'border-brand-600 bg-brand-50 text-brand-700' : 'border-line-strong text-muted')}
            >
              {s.state === 'done' ? '✓' : i + 1}
            </span>
            <div className="min-w-0">
              <p className="text-[15px] font-medium">
                {s.label} <span className="ml-1 text-sm font-normal text-muted">· {STEP_MARK[s.state]}</span>
              </p>
              <p className="text-sm text-muted">{s.detail}</p>
            </div>
          </li>
        ))}
      </ol>
    </Card>
  )
}

function Team({ job }: { job: Job }) {
  const { org, canManage, financeManage, financeView } = useCrm()
  const currency = useCurrency()
  const qc = useQueryClient()
  const members = useQuery({ queryKey: ['crm', org, 'members'], queryFn: () => membersApi.list(org), enabled: !!org && canManage, retry: false })
  const freelancers = useQuery({ queryKey: ['crm', org, 'contacts', 'crew'], queryFn: async () => [...(await crmApi.contacts(org, { kind: 'freelancer' })), ...(await crmApi.contacts(org, { kind: 'vendor' }))], enabled: !!org && canManage })
  const [who, setWho] = useState('')
  const [role, setRole] = useState('Photographer')
  const [fee, setFee] = useState('')
  const [warnings, setWarnings] = useState<string[]>([])
  const feeMinor = fee.trim() ? parseMajor(fee, currency) : 0
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const add = useMutation({
    mutationFn: () => {
      const [kind, id] = who.split(':')
      return crmApi.assign(org, job.id, { ...(kind === 'u' ? { user_id: id } : { contact_id: id }), role_label: role.trim() || 'Photographer', ...(feeMinor ? { fee_minor: feeMinor } : {}) })
    },
    onSuccess: (r) => {
      setWarnings(r.warnings)
      setWho('')
      setFee('')
      refresh()
    },
  })
  const remove = useMutation({ mutationFn: (id: string) => crmApi.unassign(org, job.id, id), onSuccess: refresh })
  const taken = new Set(job.assignments.map((a) => a.user_id ?? a.contact_id))
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Team on this job</h2>
      {job.assignments.length === 0 ? (
        <p className="mt-3 text-[15px] text-muted">Nobody allocated yet.</p>
      ) : (
        <ul role="list" className="mt-3 divide-y divide-line">
          {job.assignments.map((a) => (
            <li key={a.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <div>
                <p className="font-medium">{a.name}</p>
                <p className="text-sm text-muted">
                  {a.role_label} · {a.kind === 'member' ? 'Team member' : 'Freelancer or vendor'}
                  {financeView && a.fee_minor ? ` · fee ${formatMoney(a.fee_minor, currency)}` : ''}
                </p>
              </div>
              {canManage && (
                <Button size="sm" variant="ghost" onClick={() => remove.mutate(a.id)}>
                  Remove
                </Button>
              )}
            </li>
          ))}
        </ul>
      )}
      {warnings.map((w) => (
        <Alert key={w} tone="warn" className="mt-3">
          {w}
        </Alert>
      ))}
      {canManage && (
        <form
          className="mt-4 grid gap-3 sm:grid-cols-[2fr_1.5fr_1fr_auto] sm:items-end"
          onSubmit={(e) => {
            e.preventDefault()
            if (who && feeMinor !== null) add.mutate()
          }}
        >
          <label className="text-sm">
            <span className="mb-1.5 block font-medium">Add</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={who} onChange={(e) => setWho(e.target.value)}>
              <option value="">Choose a person</option>
              {members.data && (
                <optgroup label="Team">
                  {members.data
                    .filter((m) => !taken.has(m.user_id))
                    .map((m) => (
                      <option key={m.user_id} value={`u:${m.user_id}`}>
                        {m.display_name}
                      </option>
                    ))}
                </optgroup>
              )}
              {!!freelancers.data?.length && (
                <optgroup label="Freelancers and vendors">
                  {freelancers.data
                    .filter((c) => !taken.has(c.id))
                    .map((c) => (
                      <option key={c.id} value={`c:${c.id}`}>
                        {c.name}
                      </option>
                    ))}
                </optgroup>
              )}
            </select>
          </label>
          <TextField label="Role" value={role} maxLength={60} onChange={(e) => setRole(e.target.value)} />
          {financeManage ? <TextField label={`Fee (${currency})`} inputMode="decimal" value={fee} onChange={(e) => setFee(e.target.value)} error={feeMinor === null ? 'An amount' : null} /> : <span />}
          <Button type="submit" loading={add.isPending} disabled={!who || feeMinor === null}>
            Add to job
          </Button>
        </form>
      )}
      {(add.error || remove.error) && <Alert className="mt-3">{add.error?.message ?? remove.error?.message}</Alert>}
    </Card>
  )
}

function EventCard({ job }: { job: Job }) {
  const { org, canManage } = useCrm()
  const qc = useQueryClient()
  const [linking, setLinking] = useState(false)
  const [pick, setPick] = useState('')
  const all = useQuery({ queryKey: ['events', 'all'], queryFn: () => events.list(), enabled: linking })
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const create = useMutation({ mutationFn: () => crmApi.createEvent(org, job.id), onSuccess: refresh })
  const link = useMutation({
    mutationFn: () => crmApi.linkEvent(org, job.id, pick),
    onSuccess: () => {
      setLinking(false)
      refresh()
    },
  })
  const unlink = useMutation({ mutationFn: () => crmApi.unlinkEvent(org, job.id), onSuccess: refresh })
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Event</h2>
      {job.event_id ? (
        <div className="mt-3 space-y-3">
          <p className="text-[15px]">
            This job’s photos, guest links and proofing live in{' '}
            <Link to={`/app/events/${job.event_id}`} className="font-medium text-brand-700 hover:underline">
              {job.event_name}
            </Link>
            .
          </p>
          {canManage && (
            <Button size="sm" variant="ghost" loading={unlink.isPending} onClick={() => unlink.mutate()}>
              Unlink this event
            </Button>
          )}
        </div>
      ) : (
        <div className="mt-3 space-y-3">
          <p className="text-[15px] text-muted">No event yet. Creating one fills in the name, dates, venue and client details from this job and gives your team access to it.</p>
          {canManage && (
            <div className="flex flex-wrap gap-2">
              <Button loading={create.isPending} onClick={() => create.mutate()} disabled={job.state === 'cancelled'}>
                Create the event
              </Button>
              <Button variant="secondary" onClick={() => setLinking(true)}>
                Link an existing event
              </Button>
            </div>
          )}
        </div>
      )}
      {(create.error || unlink.error) && <Alert className="mt-3">{create.error?.message ?? unlink.error?.message}</Alert>}
      <Dialog open={linking} onClose={() => setLinking(false)} title="Link an existing event" size="sm">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (pick) link.mutate()
          }}
        >
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Event</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Choose an event</option>
              {all.data?.filter((e) => e.kind !== 'gallery').map((e) => (
                <option key={e.id} value={e.id}>
                  {e.name}
                </option>
              ))}
            </select>
          </label>
          {link.error && <Alert>{link.error.message}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setLinking(false)}>
              Cancel
            </Button>
            <Button type="submit" loading={link.isPending} disabled={!pick}>
              Link event
            </Button>
          </div>
        </form>
      </Dialog>
    </Card>
  )
}

function Gear({ job }: { job: Job }) {
  const { org, canManage } = useCrm()
  const qc = useQueryClient()
  const bookings = useQuery({ queryKey: ['crm', org, 'job-gear', job.id], queryFn: () => crmApi.jobEquipment(org, job.id), enabled: !!org })
  const gear = useQuery({ queryKey: ['crm', org, 'equipment'], queryFn: () => crmApi.equipment(org), enabled: !!org && canManage })
  const [pick, setPick] = useState('')
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const book = useMutation({
    mutationFn: () => crmApi.bookEquipment(org, job.id, pick),
    onSuccess: () => {
      setPick('')
      refresh()
    },
  })
  const unbook = useMutation({ mutationFn: (id: string) => crmApi.unbook(org, id), onSuccess: refresh })
  const booked = new Set(bookings.data?.map((b) => b.equipment_id))
  return (
    <Card>
      <h2 className="font-display text-lg font-semibold">Equipment</h2>
      {bookings.data?.length === 0 && <p className="mt-3 text-[15px] text-muted">No equipment reserved.</p>}
      <ul role="list" className="mt-3 divide-y divide-line">
        {bookings.data?.map((b) => (
          <li key={b.id} className="flex items-center justify-between gap-2 py-2.5">
            <div>
              <p className="font-medium">{b.equipment_name}</p>
              <p className="text-sm text-muted">
                {day(b.date_from)}
                {b.date_to !== b.date_from ? ` to ${day(b.date_to)}` : ''}
              </p>
            </div>
            {canManage && (
              <Button size="sm" variant="ghost" onClick={() => unbook.mutate(b.id)}>
                Release
              </Button>
            )}
          </li>
        ))}
      </ul>
      {canManage && (
        <form
          className="mt-3 flex flex-wrap items-end gap-3"
          onSubmit={(e) => {
            e.preventDefault()
            if (pick) book.mutate()
          }}
        >
          <label className="text-sm">
            <span className="mb-1 block font-medium">Reserve</span>
            <select className="select-control h-10 rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={pick} onChange={(e) => setPick(e.target.value)}>
              <option value="">Choose equipment</option>
              {gear.data?.filter((g) => g.status === 'available' && !booked.has(g.id)).map((g) => (
                <option key={g.id} value={g.id}>
                  {g.name}
                </option>
              ))}
            </select>
          </label>
          <Button type="submit" size="sm" loading={book.isPending} disabled={!pick || !job.shoot_start}>
            Reserve for the shoot dates
          </Button>
        </form>
      )}
      {!job.shoot_start && <p className="mt-2 text-sm text-muted">Set the shoot dates to reserve equipment.</p>}
      {(book.error || unbook.error) && <Alert className="mt-3">{book.error?.message ?? unbook.error?.message}</Alert>}
    </Card>
  )
}

export default function JobDetail() {
  const { id = '' } = useParams()
  const { org, canManage, financeView } = useCrm()
  const navigate = useNavigate()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['crm', org, 'job', id], queryFn: () => crmApi.job(org, id), enabled: !!org })
  const docs = useQuery({ queryKey: ['crm', org, 'job-docs', id], queryFn: () => crmApi.docs(org, { job_id: id }), enabled: !!org })
  const [editing, setEditing] = useState(false)
  const [newDoc, setNewDoc] = useState<'quote' | 'contract' | 'invoice' | null>(null)
  const [deleting, setDeleting] = useState(false)
  const setState = useMutation({ mutationFn: (s: Job['state']) => crmApi.updateJob(org, id, { state: s }), onSuccess: () => void qc.invalidateQueries({ queryKey: ['crm', org] }) })
  const remove = useMutation({
    mutationFn: () => crmApi.deleteJob(org, id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      navigate('/app/crm/jobs', { replace: true })
    },
  })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  const j = q.data
  return (
    <div className="space-y-5">
      <p className="text-sm">
        <Link to="/app/crm/jobs" className="text-brand-700 hover:underline">
          Jobs
        </Link>
      </p>
      <PageHeader
        title={j.name}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <Badge tone={j.state === 'booked' ? 'accent' : j.state === 'completed' ? 'good' : 'neutral'}>{JOB_STATE_LABEL[j.state]}</Badge>
            <Link to={`/app/crm/contacts/${j.contact_id}`} className="text-brand-700 hover:underline">
              {j.contact_name}
            </Link>
            {j.shoot_start && <span>· {day(j.shoot_start)}{j.shoot_end && j.shoot_end !== j.shoot_start ? ` to ${day(j.shoot_end)}` : ''}</span>}
            {j.venue && <span>· {j.venue}</span>}
          </span>
        }
        actions={
          canManage && (
            <>
              <Button variant="secondary" onClick={() => setEditing(true)}>
                Edit
              </Button>
              <label className="text-sm">
                <span className="sr-only">Job state</span>
                <select className="select-control h-11 rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={j.state} onChange={(e) => setState.mutate(e.target.value as Job['state'])}>
                  {(Object.keys(JOB_STATE_LABEL) as Job['state'][]).map((s) => (
                    <option key={s} value={s}>
                      {JOB_STATE_LABEL[s]}
                    </option>
                  ))}
                </select>
              </label>
            </>
          )
        }
      />
      {(setState.error || remove.error) && <Alert>{setState.error?.message ?? remove.error?.message}</Alert>}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <div className="space-y-5">
          <Progress jobId={id} />
          <EventCard job={j} />
        </div>
        <div className="space-y-5">
          <Team job={j} />
          <Gear job={j} />
        </div>
      </div>
      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-display text-lg font-semibold">Documents for this job</h2>
          {canManage && (
            <div className="flex flex-wrap gap-2">
              <Button size="sm" variant="secondary" onClick={() => setNewDoc('quote')}>
                New quotation
              </Button>
              <Button size="sm" variant="secondary" onClick={() => setNewDoc('contract')}>
                New contract
              </Button>
              {financeView && (
                <Button size="sm" variant="secondary" onClick={() => setNewDoc('invoice')}>
                  New invoice
                </Button>
              )}
            </div>
          )}
        </div>
        {docs.data?.length === 0 && <p className="mt-3 text-[15px] text-muted">Nothing yet.</p>}
        <ul role="list" className="mt-3 divide-y divide-line">
          {docs.data?.map((d) => (
            <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
              <Link to={`/app/crm/docs/${d.id}`} className="font-medium hover:underline">
                {KIND_LABEL[d.kind]} {d.number ?? '(draft)'}: {d.title}
              </Link>
              <DocStateBadge d={d} />
            </li>
          ))}
        </ul>
      </Card>
      <NotesPanel subject={{ job_id: id }} title="Notes for this job" />
      {canManage && (
        <div>
          <Button variant="ghost" onClick={() => setDeleting(true)}>
            Delete this job
          </Button>
        </div>
      )}
      {editing && <JobDialog open job={j} onClose={() => setEditing(false)} />}
      {newDoc && <NewDocDialog open kind={newDoc} contactId={j.contact_id} jobId={j.id} onClose={() => setNewDoc(null)} />}
      <ConfirmDialog open={deleting} title="Delete this job?" confirmLabel="Delete job" danger busy={remove.isPending} error={remove.error?.message} onConfirm={() => remove.mutate()} onClose={() => setDeleting(false)}>
        A job with issued documents cannot be deleted: cancel it instead. The linked event, if any, is not touched.
      </ConfirmDialog>
    </div>
  )
}
