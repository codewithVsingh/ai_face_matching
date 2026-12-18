import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useId, useState } from 'react'
import { Link } from 'react-router'
import { adminApi } from '../../api/billing'
import type { AdminStoragePoint, AdminStorageProvider } from '../../api/billing'
import { Alert, Badge, Button, Card, ErrorState, PageHeader, PageSpinner, SelectField, StatusDot, TextField, useClientPagination, useToast } from '../../components/ui'
import { cn, formatBytes } from '../../lib/format'
import {
  accountTypeLabel,
  AdminKpiCard,
  AdminTableCard,
  AvatarChip,
  Pager,
  ReasonDialog,
  SearchInput,
  SegmentedTabs,
} from './AdminShared'

const PAGE_SIZE = 30

function ProviderStorageCard({
  p,
  onEditCap,
}: {
  p: AdminStorageProvider
  onEditCap: (provider: AdminStorageProvider) => void
}) {
  const capOrDisk = p.cap_bytes ?? (p.is_default ? p.disk?.total_bytes : null) ?? null
  const pct = p.is_default || p.cap_bytes != null ? (p.used_pct ?? 0) : null
  // The bar shows use of the cap, so its colour follows the cap; a filling server disk is said in words.
  const barLevel = p.cap_bytes == null ? p.alert_level : (pct ?? 0) >= 90 ? 'critical' : (pct ?? 0) >= 75 ? 'warn' : 'ok'
  const fillTone = barLevel === 'critical' ? 'tone-bad' : barLevel === 'warn' ? 'tone-warn' : ''
  const liveCount = p.live_objects.toLocaleString('en-IN')
  const trashedCount = p.trashed_objects.toLocaleString('en-IN')
  const freeDisplay = p.cap_bytes != null ? p.free_bytes : p.is_default ? p.free_bytes : null
  return (
    <Card className="flex flex-col gap-4">
      <div className="flex flex-wrap items-start justify-between gap-2">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-semibold text-ink">{p.id === 'b2' ? 'Backblaze B2' : p.id === 'local' ? 'Local disk' : p.label}</h3>
            {p.is_default && <Badge tone="accent">Default</Badge>}
            {p.disabled ? (
              <Badge tone="bad">Disabled</Badge>
            ) : p.is_default ? (
              <StatusDot tone="good">Active</StatusDot>
            ) : p.configured ? (
              <Badge tone="neutral">Read-only fallback</Badge>
            ) : (
              <Badge tone="neutral">Historical only</Badge>
            )}
          </div>
          <p className="mt-0.5 text-xs text-muted">
            {p.bucket ? `Bucket: ${p.bucket}${p.region ? ` (${p.region})` : ''}` : p.label}
          </p>
        </div>
        <Button size="sm" variant="secondary" onClick={() => onEditCap(p)}>
          {p.cap_bytes != null ? 'Edit cap' : 'Set cap'}
        </Button>
      </div>

      <div className="rounded-xl border border-line bg-[#fcfdff] p-3.5">
        <div className="flex flex-wrap items-baseline justify-between gap-2">
          <div>
            <span className="text-xs text-muted">App stored</span>
            <strong className="ml-2 text-lg tabular-nums text-ink">{formatBytes(p.total_bytes)}</strong>
          </div>
          <div className="text-right text-xs tabular-nums">
            {freeDisplay != null ? (
              <span className="font-medium text-sage-700">{formatBytes(freeDisplay)} free</span>
            ) : (
              <span className="text-muted">No cap set</span>
            )}
            {capOrDisk != null && (
              <span className="text-muted">
                {' '}· {p.cap_bytes != null ? `${formatBytes(p.cap_bytes)} cap` : `${formatBytes(capOrDisk)} disk`}
                {p.cap_is_default ? ' (free tier)' : ''}
              </span>
            )}
          </div>
        </div>

        {pct != null && (
          <div className="mt-2.5 space-y-1">
            <div className="relative admin-meter h-2.5">
              <div
                className={cn('admin-meter-fill', fillTone)}
                style={{ width: `${Math.min(100, Math.max(p.total_bytes > 0 ? 2 : 0, pct))}%` }}
              />
            </div>
            <div className="flex items-center justify-between text-[11px] text-muted tabular-nums">
              <span>{pct.toFixed(1)}% utilised</span>
              <span>Alerts at 75% / 90%</span>
            </div>
          </div>
        )}

        {p.is_default && p.disk && (
          <p className="mt-2 text-xs text-muted tabular-nums">
            Host OS disk: {formatBytes(p.disk.used_bytes)} used of {formatBytes(p.disk.total_bytes)} ({formatBytes(p.disk.free_bytes)} free)
          </p>
        )}
      </div>

      <div className="grid grid-cols-2 gap-2 text-xs sm:grid-cols-4">
        <div className="rounded-lg border border-line px-2.5 py-1.5">
          <span className="block text-muted">Originals</span>
          <strong className="tabular-nums text-ink">{formatBytes(p.original_bytes)}</strong>
        </div>
        <div className="rounded-lg border border-line px-2.5 py-1.5">
          <span className="block text-muted">Derivatives</span>
          <strong className="tabular-nums text-ink">{formatBytes(p.preview_bytes + p.small_bytes)}</strong>
        </div>
        <div className="rounded-lg border border-line px-2.5 py-1.5">
          <span className="block text-muted">Exports</span>
          <strong className="tabular-nums text-ink">{formatBytes(p.export_bytes)}</strong>
        </div>
        <div className="rounded-lg border border-line px-2.5 py-1.5">
          <span className="block text-muted">Trashed</span>
          <strong className="tabular-nums text-ink">{formatBytes(p.trashed_bytes)}</strong>
        </div>
      </div>

      <p className="text-xs text-muted tabular-nums">
        {liveCount} live objects · {trashedCount} trashed · {formatBytes(p.reserved_bytes)} reserved in-flight
      </p>
    </Card>
  )
}

/** Says which limit is close: the provider's cap, or the server's own disk. */
function alertText(p: { id: string; cap_bytes: number | null; used_pct: number | null; disk_used_pct?: number | null }) {
  const name = p.id === 'local' ? 'local storage' : p.id
  const parts: string[] = []
  if (p.cap_bytes != null && (p.used_pct ?? 0) >= 75) parts.push(`${name} has used ${p.used_pct?.toFixed(1)}% of its cap`)
  if ((p.disk_used_pct ?? 0) >= 75) parts.push(`the server disk is ${p.disk_used_pct?.toFixed(1)}% full`)
  return parts.length ? parts.join(' and ') : `${name} is at ${p.used_pct?.toFixed(1)}%`
}

function StorageTrendChart({
  points,
  metric,
  grain,
}: {
  points: AdminStoragePoint[]
  metric: 'bytes_added' | 'files_added'
  grain: 'daily_30d' | 'monthly_12m'
}) {
  const id = useId()
  const W = 680
  const H = 200
  const pad = { l: 58, r: 10, t: 10, b: 26 }
  const vals = points.map((p) => p[metric])
  const rawMax = Math.max(0, ...vals)
  const max = rawMax > 0 ? rawMax : 1
  const iw = W - pad.l - pad.r
  const ih = H - pad.t - pad.b
  const slot = points.length ? iw / points.length : iw
  const bw = Math.max(3, Math.min(26, slot - 3))
  const every = Math.max(1, Math.ceil(points.length / 6))
  const fmtVal = (v: number) => (metric === 'bytes_added' ? formatBytes(v) : v.toLocaleString('en-IN'))
  const fmtLabel = (p: string) => (grain === 'daily_30d' ? p.slice(5) : p)

  return (
    <svg viewBox={`0 0 ${W} ${H}`} role="img" aria-labelledby={`${id}-title`} className="h-auto w-full">
      <title id={`${id}-title`}>Storage {metric === 'bytes_added' ? 'bytes added' : 'files stored'} over time</title>
      {[0, 0.5, 1].map((f) => {
        const val = Math.round(max * f)
        const y = pad.t + ih - f * ih
        return (
          <g key={f}>
            <line x1={pad.l} x2={W - pad.r} y1={y} y2={y} className="stroke-line" strokeWidth={1} />
            <text x={pad.l - 6} y={y + 4} textAnchor="end" className="fill-muted text-[10px]">
              {rawMax === 0 && f > 0 ? '' : fmtVal(val)}
            </text>
          </g>
        )
      })}
      {points.map((pt, i) => {
        const v = pt[metric]
        const h = rawMax > 0 ? (v / max) * ih : 0
        const x = pad.l + i * slot + (slot - bw) / 2
        return (
          <g key={pt.period}>
            <rect x={pad.l + i * slot} y={pad.t} width={slot} height={ih} fill="transparent">
              <title>{`${pt.period}: ${fmtVal(v)}`}</title>
            </rect>
            {v > 0 && (
              <rect
                x={x}
                y={pad.t + ih - h}
                width={bw}
                height={Math.max(2, h)}
                rx={Math.min(3, bw / 2)}
                className="fill-brand-600"
                pointerEvents="none"
              />
            )}
            {i % every === 0 && (
              <text x={pad.l + i * slot + slot / 2} y={H - 7} textAnchor="middle" className="fill-muted text-[10px]">
                {fmtLabel(pt.period)}
              </text>
            )}
          </g>
        )
      })}
    </svg>
  )
}

export function AdminStorage() {
  const qc = useQueryClient()
  const toast = useToast()
  const [grain, setGrain] = useState<'daily_30d' | 'monthly_12m'>('daily_30d')
  const [metric, setMetric] = useState<'bytes_added' | 'files_added'>('bytes_added')
  const [showTrendTable, setShowTrendTable] = useState(false)

  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [sort, setSort] = useState('total_desc')
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(PAGE_SIZE)

  const [capTarget, setCapTarget] = useState<AdminStorageProvider | null>(null)
  const [capGb, setCapGb] = useState('')
  const [clearCap, setClearCap] = useState(false)
  const [showUnused, setShowUnused] = useState(false)

  useEffect(() => {
    const t = setTimeout(() => {
      setOffset(0)
      setTerm(q.trim())
    }, 200)
    return () => clearTimeout(t)
  }, [q])

  const st = useQuery({ queryKey: ['admin', 'storage'], queryFn: adminApi.storage })
  const users = useQuery({
    queryKey: ['admin', 'storage', 'users', term, sort, offset, limit],
    queryFn: () => adminApi.storageUsers({ q: term || undefined, sort, offset, limit }),
  })

  const saveCap = useMutation({
    mutationFn: (reason: string) => {
      if (!capTarget) throw new Error('No provider chosen')
      const bytes = clearCap ? null : Math.round(Number(capGb) * 1024 ** 3)
      return adminApi.saveStorageCaps({ caps: { [capTarget.id]: bytes }, reason })
    },
    onSuccess: () => {
      toast.show('Storage cap updated.', 'success')
      setCapTarget(null)
      void qc.invalidateQueries({ queryKey: ['admin', 'storage'] })
    },
  })

  const d = st.data
  const defaultProv = d?.providers.find((p) => p.is_default) ?? d?.providers[0]
  const visibleProviders = (d?.providers ?? []).filter(
    (p) => showUnused || p.is_default || p.total_bytes > 0 || p.live_objects > 0 || p.trashed_objects > 0,
  )
  const unusedCount = (d?.providers.length ?? 0) - visibleProviders.length
  const alerts = (d?.providers ?? []).filter(
    (p) => (p.is_default || p.cap_bytes != null) && (p.alert_level === 'warn' || p.alert_level === 'critical'),
  )
  const totalComposed = d ? Math.max(1, d.summary.total_used_bytes) : 1
  const points = d ? d.series[grain] : []
  const pointsReversed = points.slice().reverse()
  const trendPage = useClientPagination(pointsReversed, 15)

  const providerName =
    defaultProv?.id === 'b2' ? 'Backblaze B2' : defaultProv?.id === 'local' ? 'Local disk' : defaultProv?.label ?? 'Active storage'
  const allottedValue =
    defaultProv?.cap_bytes != null
      ? formatBytes(defaultProv.cap_bytes)
      : defaultProv?.disk?.total_bytes != null
        ? formatBytes(defaultProv.disk.total_bytes)
        : 'Unlimited'
  const allottedHint =
    defaultProv?.cap_bytes != null
      ? `${providerName}${defaultProv.bucket ? ` · ${defaultProv.bucket}` : ''}${defaultProv.cap_is_default ? ' (free tier)' : ''}`
      : `Default target: ${d?.summary.default_provider ?? 'local'}`
  const freeLabel = defaultProv?.cap_bytes != null ? 'Free within the cap' : defaultProv?.id === 'local' ? 'Host disk free' : `${providerName} free`
  const freeValue =
    defaultProv?.free_bytes != null
      ? formatBytes(defaultProv.free_bytes)
      : d?.summary.host_disk_free_bytes != null && defaultProv?.id === 'local'
        ? formatBytes(d.summary.host_disk_free_bytes)
        : 'Unlimited'
  const freeHint =
    defaultProv?.cap_bytes != null
      ? `${defaultProv.used_pct?.toFixed(1) ?? '0.0'}% of the ${formatBytes(defaultProv.cap_bytes)} cap used`
      : `Default target: ${d?.summary.default_provider ?? 'local'}`

  return (
    <>
      <PageHeader
        title="Storage & caps"
        subtitle="Total allotted capacity, storage occupied by all users combined, growth trends, and per-user breakdown."
      />

      {alerts.length > 0 && (
        <Alert tone={alerts.some((a) => a.alert_level === 'critical') ? 'bad' : 'warn'} className="mb-5">
          Capacity alert:{' '}
          {alerts
            .map((a) => alertText(a))
            .join(' · ')}
        </Alert>
      )}

      {st.isPending && <PageSpinner />}
      {st.error && <ErrorState message={st.error.message} onRetry={() => st.refetch()} />}

      {d && (
        <>
          <div className="admin-kpi-grid">
            <AdminKpiCard
              label="Allotted capacity"
              value={allottedValue}
              hint={allottedHint}
              icon="tag"
            />
            <AdminKpiCard
              label="Occupied by all users"
              value={formatBytes(d.summary.total_used_bytes)}
              hint={`${formatBytes(d.summary.total_original_bytes)} originals · ${formatBytes(d.summary.total_derivative_bytes)} derivatives`}
              icon="storage"
            />
            <AdminKpiCard
              label={freeLabel}
              value={freeValue}
              hint={freeHint}
              icon="folder"
              tone={defaultProv?.alert_level === 'critical' ? 'bad' : defaultProv?.alert_level === 'warn' ? 'warn' : 'good'}
            />
            <AdminKpiCard
              label="Stored objects"
              value={d.summary.total_objects.toLocaleString('en-IN')}
              hint={`${formatBytes(d.summary.total_trashed_bytes)} in trash · ${d.summary.downloads_30d} downloads (30d)`}
              icon="photo"
            />
          </div>

          <section aria-label="Storage providers and capacity caps" className="mb-6">
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h2 className="font-medium text-ink">Providers & capacity caps</h2>
              <div className="flex items-center gap-3 text-xs text-muted">
                <span>Active upload target: <strong className="text-ink">{d.summary.default_provider}</strong></span>
                {(unusedCount > 0 || showUnused) && (
                  <button
                    type="button"
                    className="text-brand-700 hover:underline"
                    onClick={() => setShowUnused((v) => !v)}
                  >
                    {showUnused ? 'Hide unused providers' : `Show unused providers (${unusedCount})`}
                  </button>
                )}
              </div>
            </div>
            <div className="grid gap-4 lg:grid-cols-2">
              {visibleProviders.map((p) => (
                <ProviderStorageCard
                  key={p.id}
                  p={p}
                  onEditCap={(prov) => {
                    setCapTarget(prov)
                    setClearCap(prov.cap_bytes == null)
                    setCapGb(prov.cap_bytes != null ? String(Math.round((prov.cap_bytes / 1024 ** 3) * 100) / 100) : '10')
                  }}
                />
              ))}
            </div>
          </section>

          <div className="mb-6 grid gap-4 lg:grid-cols-5">
            <Card className="lg:col-span-2">
              <h2 className="font-medium">Storage composition</h2>
              <p className="mt-1 text-xs text-muted">All bytes held across every configured and historical backend.</p>
              <div className="mt-4 flex h-3 w-full overflow-hidden rounded-full bg-[#edf0f7]" aria-hidden="true">
                {[
                  [d.summary.total_original_bytes, '#263ee8'],
                  [d.summary.total_derivative_bytes, '#06b6d4'],
                  [d.summary.total_export_bytes, '#8b5cf6'],
                  [d.summary.total_reserved_bytes, '#f59e0b'],
                ].map(([bytes, color], idx) =>
                  Number(bytes) > 0 ? (
                    <span
                      key={idx}
                      style={{ width: `${Math.min(100, (Number(bytes) / totalComposed) * 100)}%`, backgroundColor: String(color) }}
                      className="h-full min-w-[2px]"
                    />
                  ) : null,
                )}
              </div>
              <div className="mt-4 space-y-2 text-sm">
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2.5 rounded-full bg-[#263ee8]" />Originals</span>
                  <strong className="tabular-nums">{formatBytes(d.summary.total_original_bytes)}</strong>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2.5 rounded-full bg-[#06b6d4]" />Previews & thumbnails</span>
                  <strong className="tabular-nums">{formatBytes(d.summary.total_derivative_bytes)}</strong>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2.5 rounded-full bg-[#8b5cf6]" />ZIP exports</span>
                  <strong className="tabular-nums">{formatBytes(d.summary.total_export_bytes)}</strong>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2.5 rounded-full bg-[#f59e0b]" />In-flight reserved</span>
                  <strong className="tabular-nums">{formatBytes(d.summary.total_reserved_bytes)}</strong>
                </div>
              </div>
            </Card>

            <Card className="lg:col-span-3">
              <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-medium">Storage activity</h2>
                  <p className="text-xs text-muted">New stored objects and bytes added over time.</p>
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <SegmentedTabs
                    label="Time range"
                    value={grain}
                    options={[
                      { value: 'daily_30d', label: '30 days' },
                      { value: 'monthly_12m', label: '12 months' },
                    ]}
                    onChange={setGrain}
                  />
                  <SegmentedTabs
                    label="Chart metric"
                    value={metric}
                    options={[
                      { value: 'bytes_added', label: 'Bytes' },
                      { value: 'files_added', label: 'Files' },
                    ]}
                    onChange={setMetric}
                  />
                  <Button size="sm" variant="ghost" onClick={() => setShowTrendTable((v) => !v)}>
                    {showTrendTable ? 'Chart' : 'Table'}
                  </Button>
                </div>
              </div>
              {showTrendTable ? (
                <div className="rounded-lg border border-line">
                  <div className="overflow-x-auto">
                    <table className="admin-table">
                      <thead><tr><th>Period</th><th className="text-right">Bytes added</th><th className="text-right">Files</th></tr></thead>
                      <tbody>
                        {trendPage.items.map((pt) => (
                          <tr key={pt.period}>
                            <td className="text-xs text-muted">{pt.period}</td>
                            <td className="text-right tabular-nums">{formatBytes(pt.bytes_added)}</td>
                            <td className="text-right tabular-nums">{pt.files_added.toLocaleString('en-IN')}</td>
                          </tr>
                        ))}
                      </tbody>
                    </table>
                  </div>
                  <Pager offset={trendPage.offset} limit={trendPage.limit} total={trendPage.total} onPage={trendPage.setOffset} />
                </div>
              ) : (
                <StorageTrendChart points={points} metric={metric} grain={grain} />
              )}
            </Card>
          </div>
        </>
      )}

      {users.error && <ErrorState message={users.error.message} onRetry={() => users.refetch()} />}

      <AdminTableCard
        toolbar={
          <>
            <div className="mr-auto">
              <h2 className="font-medium">Storage utilised by user</h2>
              <p className="text-xs text-muted">Disk and cloud space attributed to each uploader across all workspaces.</p>
            </div>
            <SearchInput
              label="Search user by name or e-mail"
              placeholder="Search user…"
              value={q}
              onChange={setQ}
              onClear={() => setTerm('')}
            />
            <SelectField
              label="Sort user storage"
              hideLabel
              className="admin-filter-select"
              value={sort}
              onChange={(e) => {
                setSort(e.target.value)
                setOffset(0)
              }}
            >
              <option value="total_desc">Most total space</option>
              <option value="originals_desc">Most originals</option>
              <option value="files_desc">Most files</option>
              <option value="trashed_desc">Most trashed</option>
            </SelectField>
            {(q || sort !== 'total_desc') && (
              <Button size="sm" variant="ghost" onClick={() => { setQ(''); setTerm(''); setSort('total_desc'); setOffset(0) }}>
                Reset
              </Button>
            )}
          </>
        }
        footer={
          users.data && (
            <Pager
              offset={offset}
              limit={limit}
              total={users.data.total}
              onPage={setOffset}
              pageSizeOptions={[15, 30, 50, 100]}
              onLimitChange={setLimit}
            />
          )
        }
      >
        {users.isPending ? (
          <div className="p-8"><PageSpinner /></div>
        ) : (
          <table className="admin-table">
            <caption className="sr-only">Storage utilised by user</caption>
            <thead>
              <tr>
                <th>User</th>
                <th>Account type</th>
                <th className="text-right">Files</th>
                <th className="text-right">Originals</th>
                <th className="text-right">Derivatives & ZIPs</th>
                <th className="text-right">Trashed</th>
                <th>Providers</th>
                <th>Total & share</th>
              </tr>
            </thead>
            <tbody>
              {(users.data?.items ?? []).map((u) => {
                const deriv = u.preview_bytes + u.small_bytes + u.export_bytes
                const backends = Object.entries(u.by_backend)
                return (
                  <tr key={u.user_id ?? 'unattributed'}>
                    <td>
                      <div className="flex items-center gap-3">
                        <AvatarChip name={u.display_name} />
                        <div className="min-w-0">
                          {u.user_id ? (
                            <Link className="admin-link-primary block truncate" to={`/admin/users/${u.user_id}`}>
                              {u.display_name}
                            </Link>
                          ) : (
                            <span className="block font-medium text-ink">{u.display_name}</span>
                          )}
                          <span className="block truncate text-xs text-muted">{u.email}</span>
                        </div>
                      </div>
                    </td>
                    <td>{u.user_id ? accountTypeLabel(u.account_type, u.is_platform_admin) : <Badge tone="neutral">System</Badge>}</td>
                    <td className="text-right tabular-nums">
                      <span className="font-medium text-ink">{u.files_count.toLocaleString('en-IN')}</span>
                      {u.trashed_files_count > 0 && (
                        <span className="block text-xs text-muted">{u.trashed_files_count} trashed</span>
                      )}
                    </td>
                    <td className="text-right tabular-nums">{formatBytes(u.original_bytes)}</td>
                    <td className="text-right tabular-nums">{formatBytes(deriv)}</td>
                    <td className="text-right tabular-nums text-muted">{formatBytes(u.trashed_bytes)}</td>
                    <td>
                      {backends.length > 0 ? (
                        <div className="flex flex-wrap gap-1">
                          {backends.map(([b, bytes]) => (
                            <Badge key={b} tone={b === 'b2' ? 'accent' : 'neutral'}>
                              {b}: {formatBytes(bytes)}
                            </Badge>
                          ))}
                        </div>
                      ) : (
                        <span className="text-muted">—</span>
                      )}
                    </td>
                    <td>
                      <div className="min-w-32 space-y-1">
                        <div className="flex items-baseline justify-between gap-2 text-xs tabular-nums">
                          <strong className="text-ink">{formatBytes(u.total_bytes)}</strong>
                          <span className="text-muted">{u.share_pct.toFixed(1)}%</span>
                        </div>
                        <div className="admin-meter" aria-hidden="true">
                          <div
                            className="admin-meter-fill"
                            style={{ width: `${Math.min(100, Math.max(u.total_bytes > 0 ? 3 : 0, u.share_pct))}%` }}
                          />
                        </div>
                      </div>
                    </td>
                  </tr>
                )
              })}
              {users.data && users.data.items.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-sm text-muted">
                    No users match your search.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </AdminTableCard>

      <ReasonDialog
        platformWide
        open={!!capTarget}
        title={`Storage cap for ${capTarget?.id ?? ''}`}
        confirm="Save cap"
        busy={saveCap.isPending}
        error={saveCap.error?.message}
        onClose={() => setCapTarget(null)}
        onSubmit={(r) => saveCap.mutate(r)}
      >
        <p className="text-sm text-muted">
          Set an advisory capacity cap in GiB to track free space and trigger 75% / 90% alerts on the dashboard.
        </p>
        <TextField
          label="Capacity cap (GiB)"
          type="number"
          min={0}
          step="0.5"
          value={capGb}
          onChange={(e) => setCapGb(e.target.value)}
          disabled={clearCap}
        />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={clearCap} onChange={(e) => setClearCap(e.target.checked)} />
          No cap (unlimited / host disk only)
        </label>
      </ReasonDialog>
    </>
  )
}
