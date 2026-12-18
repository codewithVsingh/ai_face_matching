import { useQueries, useQuery } from '@tanstack/react-query'
import { useMemo, useState } from 'react'
import { Link } from 'react-router'
import { albums as albumsApi, events as eventsApi } from '../../api/photographer'
import type { UsageFilter } from '../../api/photographer'
import type { Album } from '../../api/types'
import type { IconName } from '../../components/ui'
import { Alert, Badge, Button, Card, Icon, Menu, PageHeader, PageSpinner } from '../../components/ui'
import { useAccountUsage } from '../../lib/account'
import { cn, formatBytes } from '../../lib/format'

type Segment = {
  key: string
  filterType?: string
  label: string
  shortLabel: string
  icon: IconName
  bytes: number
  color: string
}

/** Text colour with the better contrast on a hex background (the bright segments need dark text; WCAG 1.4.3). */
function inkOn(hex: string): string {
  const n = Number.parseInt(hex.slice(1), 16)
  const [r, g, b] = [(n >> 16) & 255, (n >> 8) & 255, n & 255].map((v) => {
    const c = v / 255
    return c <= 0.03928 ? c / 12.92 : ((c + 0.055) / 1.055) ** 2.4
  })
  const L = 0.2126 * r + 0.7152 * g + 0.0722 * b
  return 1.05 / (L + 0.05) >= (L + 0.05) / 0.056 ? '#ffffff' : '#0b1220'
}

const COLORS = {
  original: '#263ee8',
  preview: '#06b6d4',
  thumb: '#f59e0b',
  zip: '#8b5cf6',
  remaining: '#10b981',
} as const

const TYPE_OPTIONS: { value: string; label: string; icon: IconName; color?: string; group: 'layer' | 'format' }[] = [
  { value: 'original', label: 'Original photos', icon: 'photo', color: COLORS.original, group: 'layer' },
  { value: 'preview', label: 'Web previews', icon: 'eye', color: COLORS.preview, group: 'layer' },
  { value: 'thumb', label: 'Thumbnails', icon: 'grid', color: COLORS.thumb, group: 'layer' },
  { value: 'zip', label: 'Prepared ZIPs', icon: 'download', color: COLORS.zip, group: 'layer' },
  { value: 'jpeg', label: 'JPEG images', icon: 'photo', group: 'format' },
  { value: 'png', label: 'PNG images', icon: 'photo', group: 'format' },
  { value: 'webp', label: 'WebP images', icon: 'photo', group: 'format' },
]

type DatePreset = '' | 'today' | '7d' | '30d' | 'year' | 'last-year' | 'custom'
const THIS_YEAR = new Date().getFullYear()

function isoDate(d: Date): string {
  const y = d.getFullYear()
  const m = String(d.getMonth() + 1).padStart(2, '0')
  const day = String(d.getDate()).padStart(2, '0')
  return `${y}-${m}-${day}`
}

function presetDates(preset: DatePreset): { from_date?: string; to_date?: string } {
  if (!preset || preset === 'custom') return {}
  const now = new Date()
  const today = isoDate(now)
  if (preset === 'today') return { from_date: today, to_date: today }
  if (preset === '7d') {
    const start = new Date(now)
    start.setDate(start.getDate() - 6)
    return { from_date: isoDate(start), to_date: today }
  }
  if (preset === '30d') {
    const start = new Date(now)
    start.setDate(start.getDate() - 29)
    return { from_date: isoDate(start), to_date: today }
  }
  if (preset === 'year') return { from_date: `${now.getFullYear()}-01-01`, to_date: today }
  return { from_date: `${now.getFullYear() - 1}-01-01`, to_date: `${now.getFullYear() - 1}-12-31` }
}

function pctNum(part: number, total: number): number {
  if (total <= 0 || part <= 0) return 0
  return (part / total) * 100
}

function pctText(part: number, total: number): string {
  const pct = pctNum(part, total)
  if (pct <= 0) return '0%'
  if (pct < 1) return '<1%'
  return `${pct >= 10 || Number.isInteger(pct) ? Math.round(pct) : pct.toFixed(1)}%`
}

function FlushStackedBar({
  segments,
  totalCapacity,
  remaining,
  heightClass = 'h-12',
  showLabels = true,
  label,
}: {
  segments: Segment[]
  totalCapacity: number
  remaining: number | null
  heightClass?: string
  showLabels?: boolean
  label: string
}) {
  const denom = totalCapacity > 0 ? totalCapacity : 1
  const hasAny = segments.some((s) => s.bytes > 0) || (remaining !== null && remaining > 0)
  return (
    <div
      className={cn(
        'flex w-full overflow-hidden rounded-xl border border-line/80 bg-paper',
        heightClass,
      )}
      role="img"
      aria-label={label}
    >
      {!hasAny ? (
        <div className="flex w-full items-center justify-center text-xs font-medium text-muted">
          No tracked files match the current filter
        </div>
      ) : (
        <>
          {segments.map((s) => {
            if (s.bytes <= 0) return null
            const pct = Math.min(100, (s.bytes / denom) * 100)
            return (
              <div
                key={s.key}
                title={`${s.label}: ${formatBytes(s.bytes)} (${pctText(s.bytes, totalCapacity)})`}
                style={{ width: `${pct}%`, backgroundColor: s.color, color: inkOn(s.color) }}
                className="flex h-full min-w-[4px] items-center justify-center border-r border-white/25 text-xs font-semibold tabular-nums transition-all duration-300 last:border-r-0"
              >
                {showLabels && pct >= 6 && <span>{pctText(s.bytes, totalCapacity)}</span>}
              </div>
            )
          })}
          {remaining !== null && remaining > 0 && (
            <div
              title={`Remaining space: ${formatBytes(remaining)} (${pctText(remaining, totalCapacity)})`}
              style={{
                width: `${Math.min(100, (remaining / denom) * 100)}%`,
                backgroundColor: COLORS.remaining,
                color: inkOn(COLORS.remaining),
                backgroundImage:
                  'repeating-linear-gradient(-45deg, rgba(255,255,255,0.16) 0 6px, transparent 6px 12px)',
              }}
              className="flex h-full min-w-[4px] items-center justify-center text-xs font-semibold tabular-nums transition-all duration-300"
            >
              {showLabels && (remaining / denom) * 100 >= 8 && <span>{pctText(remaining, totalCapacity)}</span>}
            </div>
          )}
        </>
      )}
    </div>
  )
}

export default function Storage() {
  const [fileType, setFileType] = useState('')
  const [datePreset, setDatePreset] = useState<DatePreset>('')
  const [customFrom, setCustomFrom] = useState('')
  const [customTo, setCustomTo] = useState('')
  const [customOpen, setCustomOpen] = useState(false)
  const [eventId, setEventId] = useState('')
  const [albumId, setAlbumId] = useState('')

  const filter: UsageFilter = useMemo(() => {
    const dates =
      datePreset === 'custom'
        ? { from_date: customFrom || undefined, to_date: customTo || undefined }
        : presetDates(datePreset)
    return {
      file_type: fileType || undefined,
      event_id: eventId || undefined,
      album_id: albumId || undefined,
      ...dates,
    }
  }, [fileType, datePreset, customFrom, customTo, eventId, albumId])

  const usage = useAccountUsage(filter)
  const eventsQ = useQuery({ queryKey: ['events'], queryFn: eventsApi.list, retry: false })
  const eventList = useMemo(() => eventsQ.data ?? [], [eventsQ.data])
  const albumQueries = useQueries({
    queries: eventList.slice(0, 12).map((ev) => ({
      queryKey: ['albums', ev.id],
      queryFn: () => albumsApi.list(ev.id),
      retry: false,
      staleTime: 60_000,
    })),
  })

  const albumsByEvent = new Map<string, Album[]>()
  eventList.slice(0, 12).forEach((ev, i) => {
    const data = albumQueries[i]?.data
    if (data?.length) albumsByEvent.set(ev.id, data)
  })

  const totals = usage.data?.organizations.reduce(
    (a, w) => ({
      original: a.original + w.original_bytes,
      preview: a.preview + w.preview_bytes,
      thumb: a.thumb + w.thumbnail_bytes,
      zip: a.zip + w.export_bytes,
      pending: a.pending + w.pending_deletions,
      quota: a.quota !== null && w.quota_bytes != null ? a.quota + w.quota_bytes : null,
      available:
        a.available !== null && w.quota_bytes != null
          ? a.available + (w.available_bytes ?? Math.max(0, w.quota_bytes - w.total_bytes))
          : null,
    }),
    {
      original: 0,
      preview: 0,
      thumb: 0,
      zip: 0,
      pending: 0,
      quota:
        usage.data.organizations.every((w) => w.quota_bytes != null) && usage.data.organizations.length > 0
          ? 0
          : (null as number | null),
      available:
        usage.data.organizations.every((w) => w.quota_bytes != null) && usage.data.organizations.length > 0
          ? 0
          : (null as number | null),
    },
  )

  const segments: Segment[] = totals
    ? [
        { key: 'original', filterType: 'original', label: 'Original photographs', shortLabel: 'Originals', icon: 'photo', bytes: totals.original, color: COLORS.original },
        { key: 'preview', filterType: 'preview', label: 'Web previews', shortLabel: 'Previews', icon: 'eye', bytes: totals.preview, color: COLORS.preview },
        { key: 'thumb', filterType: 'thumb', label: 'Thumbnails', shortLabel: 'Thumbnails', icon: 'grid', bytes: totals.thumb, color: COLORS.thumb },
        { key: 'zip', filterType: 'zip', label: 'Prepared ZIPs', shortLabel: 'ZIPs', icon: 'download', bytes: totals.zip, color: COLORS.zip },
      ]
    : []

  const totalUsed = usage.data?.total_bytes ?? 0
  const totalQuota = totals?.quota ?? null
  const totalRemaining = totalQuota !== null ? Math.max(0, totals?.available ?? totalQuota - totalUsed) : null
  const capacityBase = totalQuota !== null ? totalQuota : segments.reduce((s, x) => s + x.bytes, 0) || totalUsed
  const orgs = usage.data?.organizations ?? []
  const singleOrg = orgs.length === 1 ? orgs[0] : null
  const totalEvents = orgs.reduce((n, w) => n + w.event_count, 0)
  const totalPhotos = orgs.reduce((n, w) => n + w.photo_count, 0)
  const plural = (n: number, word: string) => `${n} ${word}${n === 1 ? '' : 's'}`

  const activeTypeLabel = TYPE_OPTIONS.find((t) => t.value === fileType)?.label
  const thisYear = THIS_YEAR
  const activeDateLabel =
    datePreset === 'today'
      ? 'Today'
      : datePreset === '7d'
        ? 'Last 7 days'
        : datePreset === '30d'
          ? 'Last 30 days'
          : datePreset === 'year'
            ? `This year (${thisYear})`
            : datePreset === 'last-year'
              ? `Last year (${thisYear - 1})`
              : datePreset === 'custom' && (customFrom || customTo)
                ? `${customFrom || '…'} → ${customTo || '…'}`
                : undefined

  let activeSourceLabel: string | undefined
  if (albumId) {
    for (const [, list] of albumsByEvent) {
      const found = list.find((a) => a.id === albumId)
      if (found) {
        activeSourceLabel = `Album: ${found.title}`
        break
      }
    }
    activeSourceLabel ??= 'Album'
  } else if (eventId) {
    const ev = eventList.find((e) => e.id === eventId)
    activeSourceLabel = ev ? ev.name : 'Event'
  }

  const hasFilters = Boolean(fileType || datePreset || eventId || albumId)
  const clearAll = () => {
    setFileType('')
    setDatePreset('')
    setCustomFrom('')
    setCustomTo('')
    setCustomOpen(false)
    setEventId('')
    setAlbumId('')
  }

  const pillCls = (active: boolean) =>
    cn(
      'inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium transition-colors',
      active
        ? 'border-brand-600/40 bg-brand-50 text-brand-700'
        : 'border-line-strong bg-surface text-ink hover:bg-paper',
    )

  return (
    <>
      <PageHeader
        title="Storage usage"
        subtitle="A clear picture of the files in this workspace."
        actions={
          <Button variant="secondary" onClick={() => usage.refetch()} loading={usage.isFetching}>
            Refresh usage
          </Button>
        }
      />

      <div className="mb-4 flex flex-wrap items-center gap-2" role="toolbar" aria-label="Storage filters">
        <Menu
          label={`${activeTypeLabel ?? 'Type'}, filter by file type`}
          triggerClassName={pillCls(!!fileType)}
          panelClassName="w-60 p-1.5"
          trigger={
            <>
              <span>{activeTypeLabel ?? 'Type'}</span>
              <Icon name="chevron" className="size-3.5 text-muted" />
            </>
          }
        >
          {({ close }) => (
            <>
              <button
                type="button"
                className="menu-item"
                aria-current={!fileType ? 'true' : undefined}
                onClick={() => {
                  setFileType('')
                  close()
                }}
              >
                <Icon name="storage" />
                <span>All file types</span>
                {!fileType && <Icon name="check" className="ml-auto" />}
              </button>
              <p className="menu-caption">Storage layers</p>
              {TYPE_OPTIONS.filter((o) => o.group === 'layer').map((o) => (
                <button
                  key={o.value}
                  type="button"
                  className="menu-item"
                  aria-current={fileType === o.value ? 'true' : undefined}
                  onClick={() => {
                    setFileType(o.value)
                    close()
                  }}
                >
                  <span className="grid size-5 shrink-0 place-items-center rounded" style={{ backgroundColor: `${o.color}18`, color: o.color }}>
                    <Icon name={o.icon} className="size-3.5" />
                  </span>
                  <span>{o.label}</span>
                  {fileType === o.value && <Icon name="check" className="ml-auto" />}
                </button>
              ))}
              <p className="menu-caption">Image formats</p>
              {TYPE_OPTIONS.filter((o) => o.group === 'format').map((o) => (
                <button
                  key={o.value}
                  type="button"
                  className="menu-item"
                  aria-current={fileType === o.value ? 'true' : undefined}
                  onClick={() => {
                    setFileType(o.value)
                    close()
                  }}
                >
                  <Icon name={o.icon} />
                  <span>{o.label}</span>
                  {fileType === o.value && <Icon name="check" className="ml-auto" />}
                </button>
              ))}
            </>
          )}
        </Menu>

        <Menu
          label={`${activeDateLabel ?? 'Uploaded'}, filter by upload date`}
          triggerClassName={pillCls(!!activeDateLabel)}
          panelClassName="w-64 p-1.5"
          trigger={
            <>
              <span>{activeDateLabel ?? 'Uploaded'}</span>
              <Icon name="chevron" className="size-3.5 text-muted" />
            </>
          }
        >
          {({ close }) => (
            <>
              {(
                [
                  ['', 'Any time'],
                  ['today', 'Today'],
                  ['7d', 'Last 7 days'],
                  ['30d', 'Last 30 days'],
                  ['year', `This year (${thisYear})`],
                  ['last-year', `Last year (${thisYear - 1})`],
                ] as [DatePreset, string][]
              ).map(([preset, text]) => (
                <button
                  key={preset || 'any'}
                  type="button"
                  className="menu-item"
                  aria-current={datePreset === preset ? 'true' : undefined}
                  onClick={() => {
                    setDatePreset(preset)
                    setCustomOpen(false)
                    close()
                  }}
                >
                  <span>{text}</span>
                  {datePreset === preset && <Icon name="check" className="ml-auto" />}
                </button>
              ))}
              <button
                type="button"
                className="menu-item justify-between"
                aria-expanded={customOpen}
                onClick={() => setCustomOpen((v) => !v)}
              >
                <span>Custom date range</span>
                <Icon name="chevron" className={cn('size-3.5 transition-transform', !customOpen && '-rotate-90')} />
              </button>
              {customOpen && (
                <div className="mt-1 space-y-2 border-t border-line px-2 pt-2">
                  <label className="block text-[11px] font-medium text-muted">
                    From
                    <input
                      type="date"
                      value={customFrom}
                      onChange={(e) => setCustomFrom(e.target.value)}
                      className="mt-1 h-8 w-full rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink"
                    />
                  </label>
                  <label className="block text-[11px] font-medium text-muted">
                    To
                    <input
                      type="date"
                      value={customTo}
                      onChange={(e) => setCustomTo(e.target.value)}
                      className="mt-1 h-8 w-full rounded-lg border border-line-strong bg-surface px-2 text-xs text-ink"
                    />
                  </label>
                  <div className="flex items-center justify-between pt-1 text-xs">
                    <button
                      type="button"
                      className="text-muted hover:text-ink"
                      onClick={() => {
                        setCustomFrom('')
                        setCustomTo('')
                        if (datePreset === 'custom') setDatePreset('')
                        setCustomOpen(false)
                        close()
                      }}
                    >
                      Clear
                    </button>
                    <Button
                      size="sm"
                      onClick={() => {
                        setDatePreset('custom')
                        close()
                      }}
                    >
                      Apply
                    </Button>
                  </div>
                </div>
              )}
            </>
          )}
        </Menu>

        <Menu
          label={`${activeSourceLabel ?? 'Event / Album'}, filter by event or album`}
          triggerClassName={pillCls(!!(eventId || albumId))}
          panelClassName="w-72 p-1.5"
          trigger={
            <>
              <span className="max-w-44 truncate">{activeSourceLabel ?? 'Event / Album'}</span>
              <Icon name="chevron" className="size-3.5 text-muted" />
            </>
          }
        >
          {({ close }) => (
            <>
              <button
                type="button"
                className="menu-item"
                aria-current={!eventId && !albumId ? 'true' : undefined}
                onClick={() => {
                  setEventId('')
                  setAlbumId('')
                  close()
                }}
              >
                <Icon name="grid" />
                <span>All events &amp; albums</span>
                {!eventId && !albumId && <Icon name="check" className="ml-auto" />}
              </button>
              {eventList.length === 0 ? (
                <p className="menu-note">No events or albums yet.</p>
              ) : (
                <div className="max-h-72 overflow-y-auto">
                  <p className="menu-caption">Events &amp; galleries</p>
                  {eventList.map((ev) => {
                    const evAlbums = albumsByEvent.get(ev.id) ?? []
                    return (
                      <div key={ev.id}>
                        <button
                          type="button"
                          className="menu-item"
                          aria-current={eventId === ev.id && !albumId ? 'true' : undefined}
                          onClick={() => {
                            setEventId(ev.id)
                            setAlbumId('')
                            close()
                          }}
                        >
                          <Icon name={ev.kind === 'gallery' ? 'photo' : 'grid'} />
                          <span className="menu-item-text">
                            <strong className="truncate">{ev.name}</strong>
                            <small>{plural(ev.asset_count, 'photo')}</small>
                          </span>
                          {eventId === ev.id && !albumId && <Icon name="check" className="ml-auto" />}
                        </button>
                        {evAlbums.map((al) => (
                          <button
                            key={al.id}
                            type="button"
                            className="menu-item pl-7"
                            aria-current={albumId === al.id ? 'true' : undefined}
                            onClick={() => {
                              setEventId(ev.id)
                              setAlbumId(al.id)
                              close()
                            }}
                          >
                            <Icon name="folder" />
                            <span className="menu-item-text">
                              <strong className="truncate">{al.title}</strong>
                              <small>{ev.name} · {plural(al.asset_count, 'photo')}</small>
                            </span>
                            {albumId === al.id && <Icon name="check" className="ml-auto" />}
                          </button>
                        ))}
                      </div>
                    )
                  })}
                </div>
              )}
            </>
          )}
        </Menu>

        {hasFilters && (
          <button
            type="button"
            onClick={clearAll}
            className="inline-flex h-9 items-center gap-1 rounded-lg px-2.5 text-xs font-medium text-brand-700 hover:bg-brand-50"
          >
            <Icon name="close" className="size-3.5" />
            Clear filters
          </button>
        )}
      </div>

      {usage.isPending && <PageSpinner />}
      {usage.error && <Alert>{usage.error.message}</Alert>}
      {usage.data && totals && (
        <>
          <section className="mb-6 space-y-4 rounded-2xl border border-line bg-surface p-6">
            <div className="flex flex-wrap items-start justify-between gap-4">
              <div>
                <h2 className="text-lg font-semibold text-ink">
                  {singleOrg ? singleOrg.org_name : `All ${orgs.length} workspaces`}
                </h2>
                <p className="mt-0.5 text-sm text-muted">
                  {plural(totalEvents, 'event')} · {plural(totalPhotos, 'photo')}
                  {singleOrg && (singleOrg.pending_uploads ?? 0) > 0 && ` · ${singleOrg.pending_uploads} uploading (${formatBytes(singleOrg.reserved_bytes ?? 0)} held)`}
                  {singleOrg && (singleOrg.trashed_photo_count ?? 0) > 0 && ` · ${singleOrg.trashed_photo_count} in trash`}
                </p>
              </div>

              <div className="flex flex-wrap items-center gap-4 rounded-xl border border-line bg-paper/70 px-4 py-2 text-xs">
                <div>
                  <span className="block text-[10px] font-semibold uppercase tracking-wider text-muted">Storage limit</span>
                  <strong className="text-sm font-semibold tabular-nums text-ink">
                    {totalQuota !== null ? formatBytes(totalQuota) : 'Unlimited'}
                  </strong>
                </div>
                <span className="h-6 w-px bg-line" aria-hidden="true" />
                <div>
                  <span className="block text-[10px] font-semibold uppercase tracking-wider text-muted">Media used</span>
                  <strong className="text-sm font-semibold tabular-nums text-ink">
                    {formatBytes(totalUsed)}
                    {totalQuota !== null && totalQuota > 0 && (
                      <span className="ml-1 text-xs font-medium text-muted">({pctText(totalUsed, totalQuota)})</span>
                    )}
                  </strong>
                </div>
                <span className="h-6 w-px bg-line" aria-hidden="true" />
                <div>
                  <span className="block text-[10px] font-semibold uppercase tracking-wider text-muted">Free space</span>
                  <strong className="text-sm font-semibold tabular-nums text-ink">
                    {totalRemaining !== null ? (
                      <>
                        {formatBytes(totalRemaining)}
                        <span className="ml-1 text-xs font-medium text-muted">({pctText(totalRemaining, totalQuota ?? 0)})</span>
                      </>
                    ) : (
                      'No limit set'
                    )}
                  </strong>
                </div>
              </div>
            </div>

            <div className="flex flex-wrap items-center gap-x-4 gap-y-1.5 rounded-xl border border-line/80 bg-paper/60 px-3.5 py-2 text-xs">
              {segments.map((s) => (
                <span key={s.key} className="inline-flex items-center gap-1.5">
                  <span className="size-2.5 shrink-0 rounded-xs" style={{ backgroundColor: s.color }} aria-hidden="true" />
                  <span className="font-medium text-ink">{s.label}</span>
                  <span className="tabular-nums text-muted">
                    · {formatBytes(s.bytes)} ({pctText(s.bytes, capacityBase)})
                  </span>
                </span>
              ))}
              <span className="inline-flex items-center gap-1.5">
                <span className="size-2.5 shrink-0 rounded-xs" style={{ backgroundColor: COLORS.remaining }} aria-hidden="true" />
                <span className="font-medium text-ink">Remaining space</span>
                <span className="tabular-nums text-muted">
                  · {totalRemaining !== null ? `${formatBytes(totalRemaining)} (${pctText(totalRemaining, totalQuota ?? 0)})` : 'Unlimited'}
                </span>
              </span>
            </div>

            <FlushStackedBar
              segments={segments}
              totalCapacity={capacityBase}
              remaining={totalRemaining}
              label={`Storage distribution: ${segments.map((s) => `${s.label} ${formatBytes(s.bytes)}`).join(', ')}${totalRemaining !== null ? `, Remaining space ${formatBytes(totalRemaining)}` : ''}`}
            />

            <div className="flex flex-wrap items-center gap-2 pt-0.5">
              {segments.map((s) => {
                const active = fileType === s.filterType
                return (
                  <button
                    key={s.key}
                    type="button"
                    aria-pressed={active}
                    onClick={() => setFileType((cur) => (cur === s.filterType ? '' : (s.filterType ?? '')))}
                    className={cn(
                      'inline-flex items-center gap-2 rounded-lg border px-3 py-1.5 text-xs transition-colors',
                      active
                        ? 'border-brand-600/40 bg-brand-50 font-semibold text-brand-700'
                        : 'border-line bg-paper/70 text-ink hover:bg-paper',
                    )}
                  >
                    <Icon name={s.icon} className="size-3.5" style={{ color: s.color }} />
                    <span>{s.shortLabel}</span>
                    <span className="text-muted">·</span>
                    <strong className="tabular-nums">{formatBytes(s.bytes)}</strong>
                  </button>
                )
              })}
              <span className="inline-flex items-center gap-2 rounded-lg border border-line bg-paper/70 px-3 py-1.5 text-xs text-ink">
                <Icon name="storage" className="size-3.5" style={{ color: COLORS.remaining }} />
                <span>Free</span>
                <span className="text-muted">·</span>
                <strong className="tabular-nums">{totalRemaining !== null ? formatBytes(totalRemaining) : 'Unlimited'}</strong>
              </span>
              {totalRemaining !== null && totalQuota && (
                <Badge className="ml-auto" tone={totalUsed / totalQuota > 0.9 ? 'bad' : totalUsed / totalQuota > 0.75 ? 'warn' : 'good'}>
                  {pctText(totalUsed, totalQuota)} used
                </Badge>
              )}
            </div>
          </section>

          {orgs.length > 1 && (
            <div className="usage-workspaces">
              <h2 className="text-xl font-semibold">Workspace breakdown</h2>
              {orgs.map((w) => {
                const wsSegments: Segment[] = [
                  { key: 'original', filterType: 'original', label: 'Originals', shortLabel: 'Originals', icon: 'photo', bytes: w.original_bytes, color: COLORS.original },
                  { key: 'preview', filterType: 'preview', label: 'Web previews', shortLabel: 'Previews', icon: 'eye', bytes: w.preview_bytes, color: COLORS.preview },
                  { key: 'thumb', filterType: 'thumb', label: 'Thumbnails', shortLabel: 'Thumbnails', icon: 'grid', bytes: w.thumbnail_bytes, color: COLORS.thumb },
                  { key: 'zip', filterType: 'zip', label: 'ZIPs', shortLabel: 'ZIPs', icon: 'download', bytes: w.export_bytes, color: COLORS.zip },
                ]
                const wsRem = w.quota_bytes != null ? Math.max(0, w.available_bytes ?? w.quota_bytes - w.total_bytes) : null
                const wsCap = w.quota_bytes != null ? w.quota_bytes : wsSegments.reduce((s, x) => s + x.bytes, 0) || w.total_bytes
                return (
                  <Card key={w.org_id}>
                    <div className="usage-workspace-heading">
                      <div>
                        <h3>{w.org_name}</h3>
                        <span>
                          {plural(w.event_count, 'event')} · {plural(w.photo_count, 'photo')}
                        </span>
                      </div>
                      <div className="text-right">
                        <strong className="text-xl font-semibold tracking-tight">{formatBytes(w.total_bytes)}</strong>
                        {w.quota_bytes != null && (
                          <span className="block text-xs text-muted">
                            {formatBytes(wsRem ?? 0)} remaining of {formatBytes(w.quota_bytes)}
                          </span>
                        )}
                      </div>
                    </div>
                    <div className="mt-4">
                      <FlushStackedBar
                        segments={wsSegments}
                        totalCapacity={wsCap}
                        remaining={wsRem}
                        heightClass="h-4"
                        showLabels={false}
                        label={`${w.org_name} storage breakdown`}
                      />
                    </div>
                  </Card>
                )
              })}
            </div>
          )}

          <div className="storage-footnote">
            <Icon name="storage" />
            <div>
              <h2>What this number includes</h2>
              <p>
                Recorded original files, previews, thumbnails and ZIP files still tracked by the product. This
                is workspace usage, not the server’s free disk space.{' '}
                {usage.data.organizations.some((w) => w.quota_bytes != null)
                  ? 'A storage limit counts original photos plus uploads in progress.'
                  : 'No account storage quota has been configured.'}
              </p>
              <p>
                Database data, temporary files and files awaiting physical deletion are excluded.{' '}
                {totals.pending > 0
                  ? `${totals.pending} deletion cleanup job(s) are still pending.`
                  : 'Storage totals refresh periodically and can change while processing finishes.'}
              </p>
              <Link to="/app/events">Manage your events →</Link>
            </div>
          </div>
        </>
      )}
    </>
  )
}
