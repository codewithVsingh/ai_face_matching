import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { crmApi } from '../../api/crm'
import type { CalItem, FollowUp } from '../../api/crm'
import { Alert, Badge, Card, EmptyState, PageHeader, PageSpinner } from '../../components/ui'
import { StatTile } from '../../features/analytics/charts'
import { day, STAGE_LABEL, useCrm } from '../../features/crm/bits'
import { formatMoney } from '../../features/crm/money'
import { formatDateTime } from '../../lib/format'

const KIND_LABEL: Record<CalItem['kind'], string> = { appointment: 'Appointment', shoot: 'Shoot', delivery: 'Delivery due', invoice_due: 'Invoice due', follow_up: 'Follow-up' }

export function calLink(i: CalItem): string {
  switch (i.ref_type) {
    case 'job':
      return `/app/crm/jobs/${i.ref_id}`
    case 'lead':
      return `/app/crm/leads/${i.ref_id}`
    case 'contact':
      return `/app/crm/contacts/${i.ref_id}`
    case 'invoice':
      return `/app/crm/docs/${i.ref_id}`
    default:
      return '/app/crm/calendar'
  }
}

export function followUpLink(f: FollowUp): string {
  return f.subject_type === 'lead' ? `/app/crm/leads/${f.subject_id}` : f.subject_type === 'job' ? `/app/crm/jobs/${f.subject_id}` : `/app/crm/contacts/${f.subject_id}`
}

/** Today at a glance: enquiries, bookings, follow-ups, what is coming up and (with finance access) what is owed. */
export default function CrmDashboard() {
  const { org, financeView } = useCrm()
  const q = useQuery({ queryKey: ['crm', org, 'dashboard'], queryFn: () => crmApi.dashboard(org), enabled: !!org })
  if (q.isPending) return <PageSpinner />
  if (q.error) return <Alert>{q.error.message}</Alert>
  const d = q.data
  const t = d.tiles
  const m = (v: number | null) => formatMoney(v, d.currency)
  return (
    <div className="space-y-6">
      <PageHeader title="Studio dashboard" subtitle="Enquiries, bookings and money in one place. Everything here comes from your own records." />
      <section aria-label="Key numbers" className="grid grid-cols-2 gap-3 lg:grid-cols-4">
        <StatTile label="Open enquiries" value={String(t.open_leads)} note={`${t.new_leads_30d} new in 30 days`} />
        <StatTile label="Follow-ups due" value={String(t.follow_ups_due)} tone={t.follow_ups_due ? 'warn' : undefined} />
        <StatTile label="Booked jobs" value={String(t.booked_jobs)} note={`${t.upcoming_jobs_30d} in the next 30 days`} />
        {financeView && t.revenue_month_minor !== null ? <StatTile label="Received this month" value={m(t.revenue_month_minor)} note={`${m(t.invoiced_month_minor)} invoiced`} /> : <StatTile label="Money" value="—" note="Needs finance access" />}
        {financeView && t.outstanding_minor !== null && (
          <>
            <StatTile label="Still to be paid" value={m(t.outstanding_minor)} />
            <StatTile label="Overdue" value={m(t.overdue_minor)} note={`${t.overdue_count ?? 0} invoice${t.overdue_count === 1 ? '' : 's'}`} tone={t.overdue_count ? 'warn' : undefined} />
          </>
        )}
      </section>

      <div className="grid grid-cols-1 gap-5 lg:grid-cols-2">
        <Card>
          <h2 className="font-display text-lg font-semibold">Next 14 days</h2>
          {d.next_14_days.length === 0 ? (
            <p className="mt-3 text-[15px] text-muted">Nothing booked or due. Add a job or an appointment to see it here.</p>
          ) : (
            <ul role="list" className="mt-3 divide-y divide-line">
              {d.next_14_days.map((i) => (
                <li key={`${i.kind}-${i.ref_id}-${i.day}`} className="flex items-center justify-between gap-3 py-2.5">
                  <div className="min-w-0">
                    <Link to={calLink(i)} className="block truncate font-medium hover:underline">
                      {i.title}
                    </Link>
                    <p className="text-sm text-muted">{day(i.day)}{i.end_day && i.end_day !== i.day ? ` to ${day(i.end_day)}` : ''}</p>
                  </div>
                  <Badge>{KIND_LABEL[i.kind]}</Badge>
                </li>
              ))}
            </ul>
          )}
        </Card>

        <Card>
          <h2 className="font-display text-lg font-semibold">Follow-ups</h2>
          {d.follow_ups.length === 0 ? (
            <p className="mt-3 text-[15px] text-muted">No follow-ups due in the next week.</p>
          ) : (
            <ul role="list" className="mt-3 divide-y divide-line">
              {d.follow_ups.map((f) => (
                <li key={f.id} className="py-2.5">
                  <div className="flex items-center justify-between gap-3">
                    <Link to={followUpLink(f)} className="truncate font-medium hover:underline">
                      {f.subject_name || 'Untitled'}
                    </Link>
                    {f.overdue ? <Badge tone="bad">Overdue</Badge> : <Badge>Due</Badge>}
                  </div>
                  <p className="text-sm text-muted">
                    {f.body} · {formatDateTime(f.due_at)}
                  </p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>

      <Card>
        <div className="flex items-center justify-between gap-3">
          <h2 className="font-display text-lg font-semibold">Latest enquiries</h2>
          <Link to="/app/crm/leads" className="text-sm font-medium text-brand-700 hover:underline">
            All leads
          </Link>
        </div>
        {d.recent_leads.length === 0 ? (
          <EmptyState title="No enquiries yet">Share your enquiry form link from Settings, or add a lead by hand.</EmptyState>
        ) : (
          <ul role="list" className="mt-3 divide-y divide-line">
            {d.recent_leads.map((l) => (
              <li key={l.id} className="flex items-center justify-between gap-3 py-2.5">
                <div className="min-w-0">
                  <Link to={`/app/crm/leads/${l.id}`} className="block truncate font-medium hover:underline">
                    {l.name}
                  </Link>
                  <p className="text-sm text-muted">{[l.event_type, l.wanted_date ? day(l.wanted_date) : null].filter(Boolean).join(' · ') || 'No details yet'}</p>
                </div>
                <Badge>{STAGE_LABEL[l.stage]}</Badge>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  )
}
