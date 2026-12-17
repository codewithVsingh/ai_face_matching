import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useParams } from 'react-router'
import { crmApi } from '../../api/crm'
import type { DocKind } from '../../api/crm'
import { Alert, Badge, Button, Card, Dialog, PageHeader, PageSpinner, TextField } from '../../components/ui'
import { day, DocStateBadge, KIND_LABEL, StageBadge, useCrm } from '../../features/crm/bits'
import { formatMoney } from '../../features/crm/money'
import { NewDocDialog } from '../../features/crm/NewDocDialog'
import { NotesPanel } from '../../features/crm/NotesPanel'
import { StatTile } from '../../features/analytics/charts'
import { ContactDialog, CONTACT_KIND_LABEL } from './Contacts'
import { JobDialog } from './Jobs'

/** The client account: everything the studio has with one client (a company includes its people) - jobs, events, documents, what is billed, paid and owed, and the notes. */
export default function ContactDetail() {
  const { id = '' } = useParams()
  const { org, canManage } = useCrm()
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['crm', org, 'account', id], queryFn: () => crmApi.account(org, id), enabled: !!org })
  const [editing, setEditing] = useState(false)
  const [newDoc, setNewDoc] = useState<DocKind | null>(null)
  const [newJob, setNewJob] = useState(false)
  const [erasing, setErasing] = useState(false)
  const [word, setWord] = useState('')
  const refresh = () => void qc.invalidateQueries({ queryKey: ['crm', org] })
  const archive = useMutation({ mutationFn: (on: boolean) => crmApi.archiveContact(org, id, on), onSuccess: refresh })
  const erase = useMutation({
    mutationFn: () => crmApi.eraseContact(org, id, word),
    onSuccess: () => {
      setErasing(false)
      setWord('')
      refresh()
    },
  })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  const a = q.data
  const c = a.contact
  const m = (v: number | null) => formatMoney(v, a.currency)
  const row = (label: string, value: React.ReactNode) =>
    value ? (
      <div>
        <dt className="text-sm text-muted">{label}</dt>
        <dd className="mt-0.5 whitespace-pre-wrap text-[15px]">{value}</dd>
      </div>
    ) : null
  return (
    <div className="space-y-5">
      <p className="text-sm">
        <Link to="/app/crm/contacts" className="text-brand-700 hover:underline">
          Contacts
        </Link>
      </p>
      <PageHeader
        title={c.name}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <Badge>{CONTACT_KIND_LABEL[c.kind]}</Badge>
            {c.company_name && (
              <span>
                at{' '}
                {c.company_id ? (
                  <Link className="text-brand-700 hover:underline" to={`/app/crm/contacts/${c.company_id}`}>
                    {c.company_name}
                  </Link>
                ) : (
                  c.company_name
                )}
              </span>
            )}
            {c.archived && <Badge tone="warn">Archived</Badge>}
            {c.erased && <Badge tone="bad">Details erased</Badge>}
          </span>
        }
        actions={
          canManage &&
          !c.erased && (
            <>
              <Button variant="secondary" onClick={() => setEditing(true)}>
                Edit
              </Button>
              {c.kind !== 'vendor' && c.kind !== 'freelancer' && (
                <>
                  <Button variant="secondary" onClick={() => setNewJob(true)}>
                    New job
                  </Button>
                  <Button onClick={() => setNewDoc('quote')}>New quotation</Button>
                </>
              )}
            </>
          )
        }
      />
      {(archive.error || erase.error) && <Alert>{archive.error?.message ?? erase.error?.message}</Alert>}

      {a.billed_minor !== null && (
        <section aria-label="Money with this client" className="grid grid-cols-1 gap-3 sm:grid-cols-3">
          <StatTile label="Billed" value={m(a.billed_minor)} />
          <StatTile label="Paid" value={m(a.paid_minor)} />
          <StatTile label="Still owed" value={m(a.owed_minor)} tone={a.owed_minor ? 'warn' : undefined} />
        </section>
      )}

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_2fr]">
        <div className="space-y-5">
          <Card>
            <h2 className="font-display text-lg font-semibold">Details</h2>
            <dl className="mt-3 space-y-3">
              {row('E-mail', c.email && <a className="text-brand-700 hover:underline" href={`mailto:${c.email}`}>{c.email}</a>)}
              {row('Phone', c.phone)}
              {row('Address', c.address)}
              {row('Tax number', c.tax_id)}
              {row('Private notes', c.notes)}
            </dl>
            {c.erased && <p className="mt-3 text-sm text-muted">This client’s details were erased. Issued documents and payments stay exactly as they were issued, as your accounting record.</p>}
            {canManage && !c.erased && (
              <div className="mt-4 flex flex-wrap gap-2">
                <Button size="sm" variant="secondary" loading={archive.isPending} onClick={() => archive.mutate(!c.archived)}>
                  {c.archived ? 'Unarchive' : 'Archive'}
                </Button>
                <Button size="sm" variant="ghost" onClick={() => setErasing(true)}>
                  Erase details…
                </Button>
              </div>
            )}
          </Card>
          {a.people.length > 0 && (
            <Card>
              <h2 className="font-display text-lg font-semibold">People at {c.name}</h2>
              <ul role="list" className="mt-3 divide-y divide-line">
                {a.people.map((p) => (
                  <li key={p.id} className="py-2">
                    <Link to={`/app/crm/contacts/${p.id}`} className="font-medium hover:underline">
                      {p.name}
                    </Link>
                    <p className="text-sm text-muted">{p.email ?? p.phone ?? ''}</p>
                  </li>
                ))}
              </ul>
            </Card>
          )}
        </div>

        <div className="space-y-5">
          <Card>
            <h2 className="font-display text-lg font-semibold">Jobs and events</h2>
            {a.jobs.length === 0 ? (
              <p className="mt-3 text-[15px] text-muted">No jobs yet.</p>
            ) : (
              <ul role="list" className="mt-3 divide-y divide-line">
                {a.jobs.map((j) => (
                  <li key={j.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <Link to={`/app/crm/jobs/${j.id}`} className="font-medium hover:underline">
                        {j.name}
                      </Link>
                      <p className="text-sm text-muted">{j.shoot_start ? day(j.shoot_start) : 'No date yet'}</p>
                    </div>
                    <div className="flex items-center gap-2">
                      <Badge>{j.state}</Badge>
                      {j.event_id && (
                        <Link to={`/app/events/${j.event_id}`} className="text-sm font-medium text-brand-700 hover:underline">
                          Event: {j.event_name}
                        </Link>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          <Card>
            <h2 className="font-display text-lg font-semibold">Documents</h2>
            {a.docs.length === 0 ? (
              <p className="mt-3 text-[15px] text-muted">Nothing issued yet.</p>
            ) : (
              <ul role="list" className="mt-3 divide-y divide-line">
                {a.docs.map((d) => (
                  <li key={d.id} className="flex flex-wrap items-center justify-between gap-2 py-2.5">
                    <div>
                      <Link to={`/app/crm/docs/${d.id}`} className="font-medium hover:underline">
                        {KIND_LABEL[d.kind]} {d.number}
                      </Link>
                      <p className="text-sm text-muted">{d.title}</p>
                    </div>
                    <div className="flex items-center gap-3">
                      {d.total_minor !== null && <span className="tabular-nums">{m(d.total_minor)}</span>}
                      <DocStateBadge d={{ kind: d.kind, state: d.state, status: d.status, decision: d.decision as never, expired: false }} />
                    </div>
                  </li>
                ))}
              </ul>
            )}
          </Card>
          {a.leads.length > 0 && (
            <Card>
              <h2 className="font-display text-lg font-semibold">Enquiries</h2>
              <ul role="list" className="mt-3 divide-y divide-line">
                {a.leads.map((l) => (
                  <li key={l.id} className="flex items-center justify-between gap-2 py-2.5">
                    <Link to={`/app/crm/leads/${l.id}`} className="font-medium hover:underline">
                      {l.name}
                    </Link>
                    <StageBadge stage={l.stage} />
                  </li>
                ))}
              </ul>
            </Card>
          )}
          {!c.erased && <NotesPanel subject={{ contact_id: id }} title="Notes and follow-ups for this client" />}
        </div>
      </div>

      {editing && <ContactDialog open contact={c} onClose={() => setEditing(false)} />}
      {newDoc && <NewDocDialog open kind={newDoc} contactId={c.id} onClose={() => setNewDoc(null)} />}
      {newJob && <JobDialog open contactId={c.id} onClose={() => setNewJob(false)} />}
      <Dialog open={erasing} onClose={() => setErasing(false)} title="Erase this client’s details?" size="sm">
        <form
          className="space-y-4"
          onSubmit={(e) => {
            e.preventDefault()
            if (word === 'ERASE') erase.mutate()
          }}
        >
          <p className="text-[15px]">
            This removes the e-mail, phone, address, tax number, notes and name, the details on their enquiries, their appointments and draft documents, and the client details copied onto their events. It cannot be undone.
          </p>
          <p className="text-[15px] text-muted">Issued quotations, contracts, invoices and payments are kept exactly as issued, as your accounting record.</p>
          <TextField label="Type ERASE to confirm" value={word} onChange={(e) => setWord(e.target.value)} autoComplete="off" />
          {erase.error && <Alert>{erase.error.message}</Alert>}
          <div className="flex justify-end gap-2">
            <Button variant="ghost" onClick={() => setErasing(false)}>
              Cancel
            </Button>
            <Button type="submit" variant="danger" loading={erase.isPending} disabled={word !== 'ERASE'}>
              Erase details
            </Button>
          </div>
        </form>
      </Dialog>
    </div>
  )
}
