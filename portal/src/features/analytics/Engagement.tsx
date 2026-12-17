import { useState } from 'react'
import type { EventReport } from '../../api/types'
import { Alert, Card } from '../../components/ui'
import { BarChart, FunnelChart, SeriesTable, SplitBars, StatTile } from './charts'
import { fmtInt, fmtPct, funnelSteps, SERIES_METRICS, type SeriesMetric } from './model'

/** Minimum the engagement sections need: the staff view and the public report both supply it. */
export type EngagementData = Omit<EventReport, 'event_name' | 'event_date'> & { unique_note?: string; returning_visits?: number; unclassified_visits?: number }

/**
 * The engagement numbers: visits, the funnel, where visits came from, registrations (kept apart, never
 * blended), discovery and downloads. Aggregates only - there is nothing here to click through to a person.
 */
export function Engagement({ a, print }: { a: EngagementData; print?: boolean }) {
  const [metric, setMetric] = useState<SeriesMetric>('visits')
  const [asTable, setAsTable] = useState(false)
  const d = a.discovery
  const dl = a.downloads
  const reg = a.registrations
  const metricLabel = SERIES_METRICS.find((m) => m.id === metric)?.label ?? ''
  return (
    <div className="space-y-5">
      <div className="grid grid-cols-2 gap-3 md:grid-cols-4" role="list" aria-label="Headline numbers">
        <div role="listitem"><StatTile label="Visits" value={fmtInt(a.visits)} note="Guest sessions started" /></div>
        <div role="listitem"><StatTile label="Unique visitors (estimate)" value={fmtInt(a.unique_visitors)} note="Can only be too high" /></div>
        <div role="listitem"><StatTile label="Searches" value={fmtInt(d.searches)} note={`${fmtInt(d.found)} found photos, ${fmtInt(d.found_nothing)} found none`} /></div>
        <div role="listitem"><StatTile label="Downloads" value={fmtInt(dl.single + dl.zip_downloads)} note={`${fmtInt(dl.single)} single, ${fmtInt(dl.zip_downloads)} ZIP`} /></div>
      </div>
      {a.unclassified_visits ? (
        <Alert tone="neutral">
          {fmtInt(a.unclassified_visits)} visits in this range are from before visitors were told apart, so they are not in the unique-visitor estimate.
        </Alert>
      ) : null}

      <Card>
        <div className="flex flex-wrap items-center justify-between gap-3">
          <h2 className="font-display text-lg font-semibold">Activity over time</h2>
          {!print && (
            <div className="flex flex-wrap items-center gap-2">
              <label className="text-sm">
                <span className="sr-only">Measure</span>
                <select className="select-control rounded-lg border border-line-strong bg-surface py-1.5 pl-3 pr-9 text-sm" value={metric} onChange={(e) => setMetric(e.target.value as SeriesMetric)}>
                  {SERIES_METRICS.map((m) => (
                    <option key={m.id} value={m.id}>
                      {m.label}
                    </option>
                  ))}
                </select>
              </label>
              <button type="button" className="rounded-lg border border-line px-3 py-1.5 text-sm" aria-pressed={asTable} onClick={() => setAsTable((v) => !v)}>
                {asTable ? 'Show chart' : 'Show as table'}
              </button>
            </div>
          )}
        </div>
        <div className="mt-3">
          {asTable || print ? (
            <>
              {print && <BarChart points={a.series} metric="visits" grain={a.grain} label="Visits" />}
              <div className={print ? 'mt-3' : ''}>
                <SeriesTable points={a.series} grain={a.grain} />
              </div>
            </>
          ) : (
            <BarChart points={a.series} metric={metric} grain={a.grain} label={metricLabel} />
          )}
        </div>
      </Card>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <h2 className="font-display text-lg font-semibold">From visit to download</h2>
          <p className="mb-3 mt-1 text-sm text-muted">How many visits reached each step. Counted inside the database; no visit can be looked up.</p>
          <FunnelChart steps={funnelSteps(a.funnel)} />
        </Card>
        <Card>
          <h2 className="font-display text-lg font-semibold">Where visits came from</h2>
          <p className="mb-3 mt-1 text-sm text-muted">A QR code made in QR Studio is told apart from a pasted link. Older printed codes count as links.</p>
          <SplitBars
            label="Visit sources"
            rows={[
              { label: 'QR code', value: a.sources.qr },
              { label: 'Link', value: a.sources.link },
              { label: 'Alert e-mail', value: a.sources.alert_email },
              { label: 'Other', value: a.sources.other },
            ]}
          />
        </Card>
      </div>

      <div className="grid gap-5 lg:grid-cols-2">
        <Card>
          <h2 className="font-display text-lg font-semibold">Registrations</h2>
          <p className="mb-3 mt-1 text-sm text-muted">Different things, so they are never added together.</p>
          <dl className="grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            <dt>Agreed to face matching</dt><dd className="text-right tabular-nums">{fmtInt(reg.face_search_consents)}</dd>
            <dt>New e-mail alert sign-ups</dt><dd className="text-right tabular-nums">{fmtInt(reg.alert_signups)}</dd>
            <dt>Active alert subscribers now</dt><dd className="text-right tabular-nums">{fmtInt(reg.alert_subscribers_now)}</dd>
            <dt>Invitation replies</dt><dd className="text-right tabular-nums">{fmtInt(reg.rsvp_replies)}</dd>
            <dt>Consent-based leads</dt><dd className="text-right tabular-nums">{fmtInt(reg.leads)}</dd>
          </dl>
        </Card>
        <Card>
          <h2 className="font-display text-lg font-semibold">Finding photos and downloads</h2>
          <dl className="mt-3 grid grid-cols-[1fr_auto] gap-y-2 text-sm">
            <dt>Searches</dt><dd className="text-right tabular-nums">{fmtInt(d.searches)}</dd>
            <dt>Found photos</dt><dd className="text-right tabular-nums">{fmtInt(d.found)}</dd>
            <dt>Found nothing</dt>
            <dd className="text-right tabular-nums">
              {fmtInt(d.found_nothing)}
              {d.enough_data ? <span className="ml-2 text-muted">({fmtPct(d.nothing_rate)})</span> : null}
            </dd>
            <dt>Withdrew consent</dt><dd className="text-right tabular-nums">{fmtInt(d.consents_withdrawn)}</dd>
            <dt>Single downloads (web / original)</dt><dd className="text-right tabular-nums">{fmtInt(dl.single_web)} / {fmtInt(dl.single_original)}</dd>
            <dt>ZIP files requested / fetched</dt><dd className="text-right tabular-nums">{fmtInt(dl.zip_requests)} / {fmtInt(dl.zip_downloads)}</dd>
            <dt>Photos inside fetched ZIPs</dt><dd className="text-right tabular-nums">{fmtInt(dl.zip_photos)}</dd>
            <dt>Shares (phone share sheet)</dt><dd className="text-right tabular-nums">{fmtInt(dl.shares)}</dd>
          </dl>
          {!d.enough_data && d.searches > 0 && (
            <p className="mt-3 text-xs text-muted">The share of searches that found nothing appears after 20 searches; fewer would say nothing reliable.</p>
          )}
        </Card>
      </div>

      <details className="rounded-2xl border border-line bg-surface p-4" open={print}>
        <summary className="cursor-pointer font-medium">What these numbers mean</summary>
        <dl className="mt-3 space-y-2 text-sm">
          {Object.entries(a.definitions).map(([k, v]) => (
            <div key={k}>
              <dt className="font-medium capitalize">{k.replaceAll('_', ' ')}</dt>
              <dd className="text-muted">{v}</dd>
            </div>
          ))}
        </dl>
        <p className="mt-3 text-sm text-muted">
          Nothing here follows a person. There is no list of visitors, no network address, no device fingerprint, and face data is never used for statistics.
        </p>
      </details>
    </div>
  )
}
