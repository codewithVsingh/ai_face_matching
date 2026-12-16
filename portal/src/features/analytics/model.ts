import type { AnalyticsFunnel, AnalyticsGrain, AnalyticsPoint, AnalyticsQuery } from '../../api/types'

export type Preset = '7' | '30' | '90' | 'custom'
export const PRESETS: { id: Preset; label: string }[] = [
  { id: '7', label: 'Last 7 days' },
  { id: '30', label: 'Last 30 days' },
  { id: '90', label: 'Last 90 days' },
  { id: 'custom', label: 'Custom dates' },
]
export const GRAINS: { id: AnalyticsGrain; label: string }[] = [
  { id: 'hour', label: 'Hourly' },
  { id: 'day', label: 'Daily' },
  { id: 'month', label: 'Monthly' },
]

/** today's date (YYYY-MM-DD) in a time zone, so "last 7 days" means the days people on site lived */
export function todayIn(tz: string, now = new Date()): string {
  try {
    return new Intl.DateTimeFormat('en-CA', { timeZone: tz, year: 'numeric', month: '2-digit', day: '2-digit' }).format(now)
  } catch {
    return now.toISOString().slice(0, 10)
  }
}

export function addDays(iso: string, n: number): string {
  const d = new Date(`${iso}T00:00:00Z`)
  d.setUTCDate(d.getUTCDate() + n)
  return d.toISOString().slice(0, 10)
}

export function rangeFor(preset: Exclude<Preset, 'custom'>, tz: string, now = new Date()): { first: string; last: string } {
  const last = todayIn(tz, now)
  return { first: addDays(last, -(Number(preset) - 1)), last }
}

export const daysBetween = (first: string, last: string) => Math.round((Date.parse(last) - Date.parse(first)) / 86_400_000) + 1

/** a grain the server will accept for this many days (hourly stops at 31 days) */
export function allowedGrain(g: AnalyticsGrain, days: number): AnalyticsGrain {
  return g === 'hour' && days > 31 ? 'day' : g
}

export const queryKey = (q: AnalyticsQuery) => [q.first ?? '', q.last ?? '', q.tz ?? '', q.grain ?? '']

export const fmtInt = (n: number) => new Intl.NumberFormat('en').format(n)
export const fmtPct = (n: number | null | undefined, digits = 0) => (n == null ? '-' : `${(n * 100).toFixed(digits)}%`)
export function fmtBytes(n: number): string {
  if (n < 1024) return `${n} B`
  const u = ['KB', 'MB', 'GB', 'TB']
  let v = n / 1024
  let i = 0
  while (v >= 1024 && i < u.length - 1) {
    v /= 1024
    i++
  }
  return `${v.toFixed(v >= 100 ? 0 : 1)} ${u[i]}`
}
export function fmtSeconds(s: number | null): string {
  if (s == null) return '-'
  if (s < 90) return `${Math.round(s)} s`
  return `${(s / 60).toFixed(1)} min`
}

/** "3 Jan", "3 Jan 14:00" or "Jan 2026" for a bucket start (a local time without a zone) */
export function bucketLabel(t: string, grain: AnalyticsGrain): string {
  const d = new Date(`${t.length === 10 ? `${t}T00:00:00` : t}Z`)
  const opt: Intl.DateTimeFormatOptions =
    grain === 'month' ? { month: 'short', year: 'numeric' } : grain === 'day' ? { day: 'numeric', month: 'short' } : { day: 'numeric', month: 'short', hour: '2-digit', minute: '2-digit', hour12: false }
  return new Intl.DateTimeFormat('en-GB', { ...opt, timeZone: 'UTC' }).format(d)
}

export type SeriesMetric = keyof Omit<AnalyticsPoint, 't'>
export const SERIES_METRICS: { id: SeriesMetric; label: string }[] = [
  { id: 'visits', label: 'Visits' },
  { id: 'searches', label: 'Find-my-photos searches' },
  { id: 'downloads', label: 'Downloads' },
  { id: 'shares', label: 'Shares' },
]

export type FunnelStep = { id: keyof AnalyticsFunnel; label: string; value: number; share: number | null }
const FUNNEL_LABELS: [keyof AnalyticsFunnel, string][] = [
  ['visits', 'Visited'],
  ['consented', 'Agreed to face matching'],
  ['searched', 'Searched for their photos'],
  ['found', 'Found at least one photo'],
  ['downloaded', 'Downloaded'],
]
export function funnelSteps(f: AnalyticsFunnel): FunnelStep[] {
  return FUNNEL_LABELS.map(([id, label]) => ({ id, label, value: f[id], share: f.visits > 0 ? f[id] / f.visits : null }))
}

/** a short readable sentence for a window, used in the printable report */
export const rangeText = (first: string, last: string) => (first === last ? first : `${first} to ${last}`)

export type RangeState = { preset: Preset; first: string; last: string; grain: AnalyticsGrain | null; tz: string | null }

export const deviceZone = () => {
  try {
    return Intl.DateTimeFormat().resolvedOptions().timeZone
  } catch {
    return 'UTC'
  }
}

/** the query to send: the grain is left to the server when the person has not chosen one */
export function toQuery(r: RangeState): AnalyticsQuery {
  const days = daysBetween(r.first, r.last)
  return { first: r.first, last: r.last, ...(r.tz ? { tz: r.tz } : {}), ...(r.grain ? { grain: allowedGrain(r.grain, days) } : {}) }
}

export function initialRange(tz: string | null = null): RangeState {
  const zone = tz ?? deviceZone()
  return { preset: '30', ...rangeFor('30', zone), grain: null, tz }
}

