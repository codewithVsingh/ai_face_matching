import { useId } from 'react'
import type { AnalyticsGrain, AnalyticsPoint } from '../../api/types'
import { cn } from '../../lib/format'
import { bucketLabel, fmtInt, fmtPct, type FunnelStep, type SeriesMetric } from './model'

/**
 * Hand-drawn charts, no library. Every chart has a text equivalent: the bars carry a title (read on
 * hover and by screen readers) and the page offers the same numbers as a table. One hue only, so
 * nothing depends on telling colours apart; the numbers are always written out.
 */

export function StatTile({ label, value, note, tone }: { label: string; value: string; note?: string; tone?: 'warn' }) {
  return (
    <div className="analytics-tile rounded-xl border border-line bg-surface p-4">
      <p className="text-sm text-muted">{label}</p>
      <p className={cn('mt-1 font-display text-3xl font-semibold tabular-nums', tone === 'warn' && 'text-amber-800')}>{value}</p>
      {note && <p className="mt-1 text-xs text-muted">{note}</p>}
    </div>
  )
}

const niceMax = (n: number) => {
  if (n <= 4) return Math.max(n, 1)
  const p = 10 ** Math.floor(Math.log10(n))
  return Math.ceil(n / p) * p
}

/** A bar per time bucket. Empty buckets are drawn as zero (a quiet hour is a fact, not a gap). */
export function BarChart({ points, metric, grain, label }: { points: AnalyticsPoint[]; metric: SeriesMetric; grain: AnalyticsGrain; label: string }) {
  const id = useId()
  const W = 720
  const H = 220
  const pad = { l: 40, r: 8, t: 10, b: 28 }
  const values = points.map((p) => p[metric])
  const max = niceMax(Math.max(0, ...values))
  const iw = W - pad.l - pad.r
  const ih = H - pad.t - pad.b
  const slot = points.length ? iw / points.length : iw
  const bw = Math.max(1, Math.min(28, slot - 2))
  const ticks = [0, 0.5, 1].map((f) => Math.round(max * f))
  const every = Math.max(1, Math.ceil(points.length / 8))
  const total = values.reduce((a, b) => a + b, 0)
  return (
    <figure className="analytics-chart">
      <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby={`${id}-t`} className="h-auto w-full">
        <title id={`${id}-t`}>{`${label}: ${fmtInt(total)} in total over ${points.length} ${grain === 'hour' ? 'hours' : grain === 'day' ? 'days' : 'months'}. The same numbers are in the table below.`}</title>
        {ticks.map((t) => {
          const y = pad.t + ih - (t / max) * ih
          return (
            <g key={t}>
              <line x1={pad.l} x2={W - pad.r} y1={y} y2={y} className="stroke-line" strokeWidth={1} />
              <text x={pad.l - 6} y={y + 4} textAnchor="end" className="fill-muted text-[11px]">
                {fmtInt(t)}
              </text>
            </g>
          )
        })}
        {points.map((p, i) => {
          const v = p[metric]
          const h = (v / max) * ih
          const x = pad.l + i * slot + (slot - bw) / 2
          return (
            <g key={p.t}>
              <rect x={pad.l + i * slot} y={pad.t} width={slot} height={ih} fill="transparent">
                <title>{`${bucketLabel(p.t, grain)}: ${fmtInt(v)}`}</title>
              </rect>
              {v > 0 && <rect x={x} y={pad.t + ih - h} width={bw} height={Math.max(h, 1)} rx={Math.min(3, bw / 2)} className="fill-brand-600" pointerEvents="none" />}
              {i % every === 0 && (
                <text x={pad.l + i * slot + slot / 2} y={H - 8} textAnchor="middle" className="fill-muted text-[11px]">
                  {bucketLabel(p.t, grain)}
                </text>
              )}
            </g>
          )
        })}
      </svg>
    </figure>
  )
}

/** The same numbers as the chart, for anyone who prefers or needs a table. */
export function SeriesTable({ points, grain }: { points: AnalyticsPoint[]; grain: AnalyticsGrain }) {
  return (
    <div className="max-h-72 overflow-auto rounded-lg border border-line print:max-h-none print:overflow-visible">
      <table className="w-full text-sm">
        <caption className="sr-only">Activity by {grain}</caption>
        <thead className="sticky top-0 bg-paper text-left">
          <tr>
            <th scope="col" className="px-3 py-2 font-medium">When</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Visits</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Searches</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Downloads</th>
            <th scope="col" className="px-3 py-2 text-right font-medium">Shares</th>
          </tr>
        </thead>
        <tbody>
          {points.map((p) => (
            <tr key={p.t} className="border-t border-line tabular-nums">
              <th scope="row" className="px-3 py-1.5 text-left font-normal">{bucketLabel(p.t, grain)}</th>
              <td className="px-3 py-1.5 text-right">{fmtInt(p.visits)}</td>
              <td className="px-3 py-1.5 text-right">{fmtInt(p.searches)}</td>
              <td className="px-3 py-1.5 text-right">{fmtInt(p.downloads)}</td>
              <td className="px-3 py-1.5 text-right">{fmtInt(p.shares)}</td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

/** The engagement funnel as a list of bars: the number and its share are always written next to the bar. */
export function FunnelChart({ steps }: { steps: FunnelStep[] }) {
  const top = Math.max(1, ...steps.map((s) => s.value))
  return (
    <ol className="space-y-2" aria-label="Engagement funnel">
      {steps.map((s) => (
        <li key={s.id}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span>{s.label}</span>
            <span className="tabular-nums">
              <strong>{fmtInt(s.value)}</strong>
              <span className="ml-2 text-muted">{fmtPct(s.share)} of visits</span>
            </span>
          </div>
          <div className="mt-1 h-2.5 rounded-full bg-brand-50" aria-hidden="true">
            <div className="h-2.5 rounded-full bg-brand-600" style={{ width: `${(s.value / top) * 100}%`, minWidth: s.value > 0 ? 4 : 0 }} />
          </div>
        </li>
      ))}
    </ol>
  )
}

/** A horizontal split (for example visit sources): bars with the numbers written out. */
export function SplitBars({ rows, label }: { rows: { label: string; value: number }[]; label: string }) {
  const total = rows.reduce((a, r) => a + r.value, 0)
  const top = Math.max(1, ...rows.map((r) => r.value))
  return (
    <ul className="space-y-2" aria-label={label}>
      {rows.map((r) => (
        <li key={r.label}>
          <div className="flex items-baseline justify-between gap-3 text-sm">
            <span>{r.label}</span>
            <span className="tabular-nums">
              <strong>{fmtInt(r.value)}</strong>
              <span className="ml-2 text-muted">{total > 0 ? fmtPct(r.value / total) : '-'}</span>
            </span>
          </div>
          <div className="mt-1 h-2 rounded-full bg-brand-50" aria-hidden="true">
            <div className="h-2 rounded-full bg-brand-600" style={{ width: `${(r.value / top) * 100}%`, minWidth: r.value > 0 ? 4 : 0 }} />
          </div>
        </li>
      ))}
    </ul>
  )
}
