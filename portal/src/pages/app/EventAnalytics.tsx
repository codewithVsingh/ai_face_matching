import { useState } from 'react'
import { Link, useOutletContext } from 'react-router'
import { analyticsApi } from '../../api/photographer'
import type { EventItem } from '../../api/types'
import { Alert, Icon, PageSpinner, buttonClass } from '../../components/ui'
import { StaffDetails } from '../../features/analytics/Details'
import { Engagement } from '../../features/analytics/Engagement'
import { useEventAnalytics } from '../../features/analytics/hooks'
import { PhotoInterest } from '../../features/analytics/PhotoInterest'
import { OperationsCard } from '../../features/analytics/Operations'
import { RangeControls } from '../../features/analytics/RangeControls'
import { ReportLinkCard } from '../../features/analytics/ReportLinkCard'
import { initialRange, rangeText, toQuery, type RangeState } from '../../features/analytics/model'
import { can } from '../../lib/events'
import { FeatureNotice } from '../../features/billing/FeatureNotice'
import { planLimitOf } from '../../lib/plan'

/**
 * Event analytics: privacy-conscious aggregates only. Nobody is listed, named or followed here, and
 * face data is never used. A range, a time zone and a grain are all that can be changed.
 */
export default function EventAnalytics() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const [range, setRange] = useState<RangeState>(() => initialRange())
  const query = toQuery(range)
  const q = useEventAnalytics(event.id, query)
  const manage = can(event, 'analytics.manage')
  const printQs = new URLSearchParams({ first: range.first, last: range.last, ...(range.tz ? { tz: range.tz } : {}), ...(range.grain ? { grain: range.grain } : {}) }).toString()
  return (
    <div className="space-y-5">
      <FeatureNotice feature="analytics_basic" />
      <div className="flex flex-wrap items-start justify-between gap-3">
        <p className="max-w-2xl text-[15px] text-muted">
          How guests used this event, as totals. Nothing here names, lists or follows a person, and face data is never used for statistics.
        </p>
        <div className="flex flex-wrap gap-2">
          <a className={buttonClass('secondary', 'md')} href={analyticsApi.csvUrl(event.id, query)} download>
            <Icon name="download" />
            Export CSV
          </a>
          <Link className={buttonClass('secondary', 'md')} to={`report?${printQs}`}>
            <Icon name="list" />
            Printable report
          </Link>
        </div>
      </div>
      <RangeControls value={range} onChange={setRange} workspaceZone={q.data?.tz} />
      {q.isPending && <PageSpinner label="Counting" />}
      {q.error && planLimitOf(q.error)?.kind !== 'plan_feature' && <Alert>{q.error.message}</Alert>} {/* a plan refusal is the notice above */}
      {q.data && (
        <>
          <p className="text-sm text-muted">
            Showing {rangeText(q.data.first, q.data.last)}, grouped by {q.data.grain}, in {q.data.tz} time.
          </p>
          <Engagement a={q.data} />
          <StaffDetails a={q.data} />
        </>
      )}
      {can(event, 'analytics.view') && <PhotoInterest eventId={event.id} />}
      {manage && (
        <>
          <OperationsCard eventId={event.id} canManage />
          <ReportLinkCard eventId={event.id} />
        </>
      )}
      {!manage && can(event, 'analytics.view') && <p className="text-sm text-muted">Pausing guests and the report link are managed by the photographer or workspace admins.</p>}
    </div>
  )
}
