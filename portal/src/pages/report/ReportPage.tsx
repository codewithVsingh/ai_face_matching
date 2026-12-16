import { useQuery } from '@tanstack/react-query'
import { useEffect } from 'react'
import { useParams } from 'react-router'
import { analyticsApi } from '../../api/photographer'
import { ApiError } from '../../api/http'
import { Button, PageSpinner } from '../../components/ui'
import { Engagement } from '../../features/analytics/Engagement'
import { rangeText } from '../../features/analytics/model'
import { APP_NAME } from '../../lib/brand'
import { formatDate } from '../../lib/format'

/** `/r/:token` - the read-only report a host shared. No sign-in; engagement totals only; not indexed by search engines. */
export default function ReportPage() {
  const { token = '' } = useParams()
  const q = useQuery({ queryKey: ['report', token], queryFn: () => analyticsApi.report(token), retry: false })
  useEffect(() => {
    const meta = document.createElement('meta')
    meta.name = 'robots'
    meta.content = 'noindex, nofollow'
    document.head.appendChild(meta)
    return () => {
      document.head.removeChild(meta)
    }
  }, [])
  if (q.isPending) return <PageSpinner label="Opening the report" />
  if (q.error || !q.data) {
    const gone = q.error instanceof ApiError && q.error.status === 404
    return (
      <main className="mx-auto max-w-md px-4 py-20 text-center">
        <h1 className="font-display text-2xl font-semibold">{gone ? 'This report link is not working' : 'The report could not be opened'}</h1>
        <p className="mt-2 text-muted">{gone ? 'It may have been replaced or switched off. Ask the sender for the current link.' : 'Check your connection and try again.'}</p>
      </main>
    )
  }
  const r = q.data
  return (
    <main className="analytics-report mx-auto max-w-5xl space-y-5 px-4 py-8">
      <div className="no-print flex items-center justify-between">
        <p className="font-display text-lg font-semibold">{APP_NAME}</p>
        <Button variant="secondary" onClick={() => window.print()}>
          Print or save as PDF
        </Button>
      </div>
      <header>
        <p className="section-eyebrow">ENGAGEMENT REPORT</p>
        <h1 className="font-display text-3xl font-semibold">{r.event_name}</h1>
        {r.event_date && <p className="text-muted">{formatDate(r.event_date)}</p>}
        <p className="text-sm text-muted">
          {rangeText(r.first, r.last)} · {r.tz} time · read-only
        </p>
      </header>
      <Engagement a={r} />
      <p className="text-sm text-muted">Totals only. No guest is named, listed or followed.</p>
    </main>
  )
}
