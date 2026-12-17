import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { crmApi } from '../../api/crm'
import { Alert, Button, Card, ConfirmDialog, PageHeader, PageSpinner } from '../../components/ui'
import { day, SOURCE_LABEL, STAGE_LABEL, STAGES, StageBadge, useCrm } from '../../features/crm/bits'
import { formatMoney } from '../../features/crm/money'
import { NewDocDialog } from '../../features/crm/NewDocDialog'
import { NotesPanel } from '../../features/crm/NotesPanel'
import { formatDateTime } from '../../lib/format'
import { LeadDialog, useStageChange } from './Leads'

export default function LeadDetail() {
  const { id = '' } = useParams()
  const { org, canManage } = useCrm()
  const qc = useQueryClient()
  const navigate = useNavigate()
  const q = useQuery({ queryKey: ['crm', org, 'lead', id], queryFn: () => crmApi.lead(org, id), enabled: !!org })
  const settings = useQuery({ queryKey: ['crm', org, 'settings'], queryFn: () => crmApi.settings(org), enabled: !!org })
  const stage = useStageChange()
  const [editing, setEditing] = useState(false)
  const [quoting, setQuoting] = useState(false)
  const [deleting, setDeleting] = useState(false)
  const convert = useMutation({
    mutationFn: () => crmApi.convertLead(org, id),
    onSuccess: () => void qc.invalidateQueries({ queryKey: ['crm', org] }),
  })
  const remove = useMutation({
    mutationFn: () => crmApi.deleteLead(org, id),
    onSuccess: () => {
      void qc.invalidateQueries({ queryKey: ['crm', org] })
      navigate('/app/crm/leads', { replace: true })
    },
  })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  const l = q.data
  const currency = settings.data?.currency ?? 'INR'
  const row = (label: string, value: React.ReactNode) =>
    value ? (
      <div>
        <dt className="text-sm text-muted">{label}</dt>
        <dd className="mt-0.5 text-[15px]">{value}</dd>
      </div>
    ) : null
  return (
    <div className="space-y-5">
      <p className="text-sm">
        <Link to="/app/crm/leads" className="text-brand-700 hover:underline">
          Leads
        </Link>
      </p>
      <PageHeader
        title={l.name}
        subtitle={
          <span className="inline-flex flex-wrap items-center gap-2">
            <StageBadge stage={l.stage} />
            <span>Came in as {SOURCE_LABEL[l.source] ?? l.source}</span>
            <span>· {formatDateTime(l.created_at)}</span>
          </span>
        }
        actions={
          canManage && (
            <>
              <Button variant="secondary" onClick={() => setEditing(true)}>
                Edit
              </Button>
              <Button onClick={() => setQuoting(true)}>New quotation</Button>
            </>
          )
        }
      />
      {(stage.error || convert.error || remove.error) && <Alert>{stage.error ?? convert.error?.message ?? remove.error?.message}</Alert>}
      <div className="grid grid-cols-1 gap-5 lg:grid-cols-[1fr_2fr]">
        <div className="space-y-5">
          <Card>
            <h2 className="font-display text-lg font-semibold">Details</h2>
            <dl className="mt-3 space-y-3">
              {row('E-mail', l.email && <a className="text-brand-700 hover:underline" href={`mailto:${l.email}`}>{l.email}</a>)}
              {row('Phone', l.phone)}
              {row('Type of event', l.event_type)}
              {row('Date wanted', l.wanted_date && day(l.wanted_date))}
              {row('Where', l.location)}
              {row('Budget', l.budget_minor != null && formatMoney(l.budget_minor, currency))}
              {row('Where from', l.source_detail)}
              {row('Looked after by', l.owner_name)}
              {row('What they asked for', l.message && <span className="whitespace-pre-wrap">{l.message}</span>)}
              {l.lost_reason && row('Why it was lost', l.lost_reason)}
            </dl>
          </Card>
          {canManage && (
            <Card>
              <h2 className="font-display text-lg font-semibold">Stage</h2>
              <label className="mt-3 block text-sm">
                <span className="mb-1 block font-medium">Where this enquiry stands</span>
                <select className="select-control h-10 w-full rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9" value={l.stage} onChange={(e) => stage.change(l, e.target.value as typeof l.stage)}>
                  {STAGES.map((s) => (
                    <option key={s} value={s}>
                      {STAGE_LABEL[s]}
                    </option>
                  ))}
                </select>
              </label>
              <div className="mt-4 space-y-2">
                {l.contact_id ? (
                  <Link className="block text-sm font-medium text-brand-700 hover:underline" to={`/app/crm/contacts/${l.contact_id}`}>
                    Open the client
                  </Link>
                ) : (
                  <Button variant="secondary" loading={convert.isPending} onClick={() => convert.mutate()}>
                    Make this a client
                  </Button>
                )}
                <p className="text-sm text-muted">A client is a contact you can quote, book and invoice. Their details are copied from this enquiry, once.</p>
                <Button variant="ghost" onClick={() => setDeleting(true)}>
                  Delete this lead
                </Button>
              </div>
            </Card>
          )}
        </div>
        <NotesPanel subject={{ lead_id: id }} />
      </div>
      {editing && <LeadDialog open lead={l} onClose={() => setEditing(false)} />}
      {quoting && <NewDocDialog open kind="quote" lead={l} onClose={() => setQuoting(false)} />}
      {stage.dialog}
      <ConfirmDialog open={deleting} title="Delete this lead?" confirmLabel="Delete lead" danger busy={remove.isPending} onConfirm={() => remove.mutate()} onClose={() => setDeleting(false)}>
        The lead and its notes are deleted. A client made from it, and any quotation, stay.
      </ConfirmDialog>
    </div>
  )
}
