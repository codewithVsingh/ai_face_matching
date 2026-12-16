import { useEffect } from 'react'
import { useState } from 'react'
import { Link, useOutletContext, useSearchParams } from 'react-router'
import type { AnalyticsGrain, EventItem } from '../../api/types'
import { Button } from '../../components/ui'
import { StaffDetails } from '../../features/analytics/Details'
import { Engagement } from '../../features/analytics/Engagement'
import { useEventAnalytics } from '../../features/analytics/hooks'
import { rangeText } from '../../features/analytics/model'
import { PageSpinner } from '../../components/ui'
import { formatDate } from '../../lib/format'

/** A print-friendly page: use the browser's Print > Save as PDF. No file is made or stored by the server. */
export default function EventAnalyticsReport() {
  const { event } = useOutletContext<{ event: EventItem }>()
  const [params] = useSearchParams()
  const [madeOn] = useState(() => new Date().toISOString())
  const g = params.get('grain')
  const q = useEventAnalytics(event.id, {
    first: params.get('first') ?? undefined,
    last: params.get('last') ?? undefined,
    tz: params.get('tz') ?? undefined,
    grain: g === 'hour' || g === 'day' || g === 'month' ? (g as AnalyticsGrain) : undefined,
  })
  useEffect(() => {
    const prev = document.title
    document.title = `${event.name} - engagement report`
    return () => {
      document.title = prev
    }
  }, [event.name])
  return (
    <div className="analytics-report space-y-5">
      <div className="no-print flex flex-wrap items-center justify-between gap-3">
        <Link to=".." relative="path" className="text-sm text-brand-700 underline">
          Back to analytics
        </Link>
        <Button onClick={() => window.print()}>Print or save as PDF</Button>
      </div>
      <header>
        <p className="section-eyebrow">ENGAGEMENT REPORT</p>
        <h1 className="font-display text-3xl font-semibold">{event.name}</h1>
        {event.event_date && <p className="text-muted">{formatDate(event.event_date)}</p>}
        {q.data && (
          <p className="text-sm text-muted">
            {rangeText(q.data.first, q.data.last)} · {q.data.tz} time · made {formatDate(madeOn)}
          </p>
        )}
      </header>
      {q.isPending && <PageSpinner label="Counting" />}
      {q.error && <p role="alert">{q.error.message}</p>}
      {q.data && (
        <>
          <Engagement a={q.data} print />
          <StaffDetails a={q.data} />
          <p className="text-sm text-muted">Totals only. No guest is named, listed or followed, and face data is not used for any number in this report.</p>
        </>
      )}
    </div>
  )
}
