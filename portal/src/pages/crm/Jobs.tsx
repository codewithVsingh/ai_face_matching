import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate } from 'react-router'
import { crmApi } from '../../api/crm'
import type { Job, JobState } from '../../api/crm'
import { Alert, Badge, Button, Card, Dialog, EmptyState, Icon, PageHeader, PageSpinner, Pager, TextAreaField, TextField, useClientPagination } from '../../components/ui'
import { day, useCrm, useDebounced } from '../../features/crm/bits'

export const JOB_STATE_LABEL: Record<JobState, string> = { booked: 'Booked', completed: 'Completed', cancelled: 'Cancelled' }

export function JobDialog({ open, job, contactId, onClose }: { open: boolean; job?: Job; contactId?: string; onClose: () => void }) {
  const { org } = useCrm()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const contacts = useQuery({ queryKey: ['crm', org, 'contacts', 'pick'], queryFn: () => crmApi.contacts(org), enabled: !!org && open && !job })
  const [f, setF] = useState(() => ({
    contact_id: job?.contact_id ?? contactId ?? '',
    name: job?.name ?? '',
    shoot_start: job?.shoot_start ?? '',
    shoot_end: job?.shoot_end ?? '',
    venue: job?.venue ?? '',
    delivery_due: job?.delivery_due ?? '',
    notes: job?.notes ?? '',
  }))
  const set = (p: Partial<typeof f>) => setF((x) => ({ ...x, ...p }))
  const bad = !!f.shoot_start && !!f.shoot_end && f.shoot_end < f.shoot_start
  const save = useMutation({
    mutationFn: () => {
      const body = { name: f.name.trim(), shoot_start: f.shoot_start || null, shoot_end: f.shoot_end || f.shoot_start || null, venue: f.venue.trim() || null, delivery_due: f.delivery_due || null, notes: f.notes.trim() || null }
      return job ? crmApi.updateJob(org, job.id, body) : crmApi.createJob(org, { ...body, contact_id: f.contact_id })
    },
    onSuccess: (j) => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      onClose()
      if (!job) navigate(`/app/crm/jobs/${j.id}`)
    },
  })
  return (
    <Dialog open={open} onClose={onClose} title={job ? 'Edit job' : 'New job'} size="lg">
      <form
        className="space-y-4"
        onSubmit={(e) => {
          e.preventDefault()
          if (f.name.trim() && f.contact_id && !bad) save.mutate()
        }}
      >
        {!job && !contactId && (
          <label className="block text-sm">
            <span className="mb-1.5 block font-medium">Client</span>
            <select className="select-control h-11 w-full rounded-lg border border-line-strong bg-surface py-2 pl-3 pr-9" value={f.contact_id} onChange={(e) => set({ contact_id: e.target.value })} required>
              <option value="">Choose a client</option>
              {contacts.data
                ?.filter((c) => c.kind !== 'vendor' && c.kind !== 'freelancer')
                .map((c) => (
                  <option key={c.id} value={c.id}>
                    {c.name}
                  </option>
                ))}
            </select>
          </label>
        )}
        <TextField label="Job name" value={f.name} maxLength={160} required autoFocus onChange={(e) => set({ name: e.target.value })} hint="For example “Rao wedding, Udaipur”. It becomes the event’s name if you create one." />
        <div className="grid grid-cols-1 gap-4 sm:grid-cols-3">
          <TextField label="First shoot day" type="date" value={f.shoot_start} onChange={(e) => set({ shoot_start: e.target.value })} />
          <TextField label="Last shoot day" type="date" value={f.shoot_end} min={f.shoot_start || undefined} onChange={(e) => set({ shoot_end: e.target.value })} error={bad ? 'Cannot be before the first day' : null} />
          <TextField label="Photos due" type="date" value={f.delivery_due} onChange={(e) => set({ delivery_due: e.target.value })} />
        </div>
        <TextField label="Venue" value={f.venue} maxLength={200} onChange={(e) => set({ venue: e.target.value })} />
        <TextAreaField label="Internal notes (optional)" rows={3} value={f.notes} maxLength={2000} onChange={(e) => set({ notes: e.target.value })} hint="Never shown to the client" />
        {save.error && <Alert>{save.error.message}</Alert>}
        <div className="flex justify-end gap-2">
          <Button variant="ghost" onClick={onClose}>
            Cancel
          </Button>
          <Button type="submit" loading={save.isPending} disabled={!f.name.trim() || !f.contact_id || bad}>
            {job ? 'Save' : 'Create job'}
          </Button>
        </div>
      </form>
    </Dialog>
  )
}

export default function Jobs() {
  const { org, canManage } = useCrm()
  const [state, setState] = useState('')
  const [q, setQ] = useState('')
  const term = useDebounced(q.trim())
  const [adding, setAdding] = useState(false)
  const list = useQuery({ queryKey: ['crm', org, 'jobs', state, term], queryFn: () => crmApi.jobs(org, { state, q: term }), enabled: !!org })
  const page = useClientPagination(list.data ?? [], 25)
  return (
    <div className="space-y-5">
      <PageHeader
        title="Jobs"
        subtitle="Booked work: who it is for, when, who is on it, and the event made for it."
        actions={
          canManage && (
            <Button icon={<Icon name="plus" />} onClick={() => setAdding(true)}>
              New job
            </Button>
          )
        }
      />
      <div className="flex flex-wrap items-end gap-3">
        <label className="text-sm">
          <span className="mb-1 block font-medium">Search</span>
          <input className="h-10 rounded-lg border border-line-strong bg-surface px-3" placeholder="Job name" value={q} onChange={(e) => setQ(e.target.value)} />
        </label>
        <label className="text-sm">
          <span className="mb-1 block font-medium">State</span>
          <select className="select-control h-10 rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={state} onChange={(e) => setState(e.target.value)}>
            <option value="">All</option>
            {(Object.keys(JOB_STATE_LABEL) as JobState[]).map((s) => (
              <option key={s} value={s}>
                {JOB_STATE_LABEL[s]}
              </option>
            ))}
          </select>
        </label>
      </div>
      {list.isPending && <PageSpinner />}
      {list.error && <Alert>{list.error.message}</Alert>}
      {list.data && list.data.length === 0 && (
        <EmptyState title={term || state ? 'No jobs match' : 'No jobs yet'} action={canManage && !term && !state ? <Button onClick={() => setAdding(true)}>Create the first job</Button> : undefined}>
          {term || state ? 'Try a different search.' : 'A job is work you have booked. Accepting a quotation can create one for you.'}
        </EmptyState>
      )}
      {list.data && list.data.length > 0 && (
        <Card className="overflow-x-auto p-0">
          <table className="w-full min-w-[640px] text-left text-[15px]">
            <thead className="border-b border-line text-sm text-muted">
              <tr>
                <th className="px-4 py-3 font-medium">Job</th>
                <th className="px-4 py-3 font-medium">Client</th>
                <th className="px-4 py-3 font-medium">Shoot</th>
                <th className="px-4 py-3 font-medium">Team</th>
                <th className="px-4 py-3 font-medium">Event</th>
                <th className="px-4 py-3 font-medium">State</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {page.items.map((j) => (
                <tr key={j.id}>
                  <td className="px-4 py-3">
                    <Link to={`/app/crm/jobs/${j.id}`} className="font-medium hover:underline">
                      {j.name}
                    </Link>
                  </td>
                  <td className="px-4 py-3">
                    <Link to={`/app/crm/contacts/${j.contact_id}`} className="hover:underline">
                      {j.contact_name}
                    </Link>
                  </td>
                  <td className="px-4 py-3">{j.shoot_start ? `${day(j.shoot_start)}${j.shoot_end && j.shoot_end !== j.shoot_start ? ` to ${day(j.shoot_end)}` : ''}` : '—'}</td>
                  <td className="px-4 py-3">{j.assignments.length || '—'}</td>
                  <td className="px-4 py-3">{j.event_id ? <Link to={`/app/events/${j.event_id}`} className="text-brand-700 hover:underline">{j.event_name}</Link> : 'None yet'}</td>
                  <td className="px-4 py-3">
                    <Badge tone={j.state === 'booked' ? 'accent' : j.state === 'completed' ? 'good' : 'neutral'}>{JOB_STATE_LABEL[j.state]}</Badge>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
          <Pager offset={page.offset} limit={page.limit} total={page.total} onPage={page.setOffset} />
        </Card>
      )}
      {adding && <JobDialog open onClose={() => setAdding(false)} />}
    </div>
  )
}
