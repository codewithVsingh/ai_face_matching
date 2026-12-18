import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams, useSearchParams } from 'react-router'
import { adminApi } from '../../api/billing'
import type { AdminInvoiceRow, AdminPlan, CycleKey, PlatformSettings } from '../../api/billing'
import { Alert, Badge, Button, Card, ErrorState, PageHeader, PageSpinner, SelectField, StatusDot, TextField, useClientPagination, useToast } from '../../components/ui'
import { CYCLE_LABEL, invoiceStateText, paymentMethodSummary } from '../../features/billing/billingModel'
import { formatBytes, formatDate, formatDateTime } from '../../lib/format'
import { FEATURE_LABELS, limitText, rupees, NOT_DELIVERED } from '../../lib/plan'
import {
  accountTypeLabel,
  AdminKpiCard,
  AdminTableCard,
  AvatarChip,
  Pager,
  ReasonDialog,
  SearchInput,
  SegmentedTabs,
  UsageMeter,
} from './AdminShared'
import { CollectPaymentDialog } from './CollectPaymentDialog'

const CYCLES: CycleKey[] = ['monthly', 'quarterly', 'half_yearly', 'annual']
const PAGE_SIZE = 50

// ---- workspaces ------------------------------------------------------------------------------------------------
export function AdminHome() {
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [planFilter, setPlanFilter] = useState('')
  const [statusFilter, setStatusFilter] = useState<'' | 'false' | 'true'>('')
  const [sort, setSort] = useState('created_desc')
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(PAGE_SIZE)

  useEffect(() => {
    const t = setTimeout(() => {
      setOffset(0)
      setTerm(q.trim())
    }, 200)
    return () => clearTimeout(t)
  }, [q])

  const ov = useQuery({ queryKey: ['admin', 'overview'], queryFn: adminApi.overview })
  const plans = useQuery({ queryKey: ['admin', 'plans'], queryFn: adminApi.plans })
  const list = useQuery({
    queryKey: ['admin', 'workspaces', term, planFilter, statusFilter, sort, offset, limit],
    queryFn: () =>
      adminApi.workspaces(term, offset, {
        plan: planFilter || undefined,
        suspended: statusFilter || undefined,
        sort: sort !== 'created_desc' ? sort : undefined,
        limit,
      }),
  })

  const hasFilters = !!(q || planFilter || statusFilter || sort !== 'created_desc')
  const o = ov.data
  return (
    <>
      <PageHeader title="Workspaces" subtitle="Every studio workspace on this platform, with its active plan, utilisation and status." />
      {o && (
        <>
          <div className="admin-kpi-grid">
            <AdminKpiCard
              label="Workspaces"
              value={o.workspaces}
              hint={o.suspended > 0 ? `${o.suspended} suspended` : 'All active'}
              icon="grid"
              tone={o.suspended > 0 ? 'warn' : 'good'}
            />
            {o.users_total != null && (
              <AdminKpiCard
                label="Users"
                value={o.users_total}
                hint={`${o.users_verified ?? 0} verified · ${o.users_active ?? o.users_total} active`}
                icon="users"
              />
            )}
            {o.storage_total_bytes != null && (
              <AdminKpiCard
                label="Occupied storage"
                value={formatBytes(o.storage_total_bytes)}
                hint={
                  o.storage_cap_bytes != null
                    ? `of ${formatBytes(o.storage_cap_bytes)} allotted (${formatBytes(o.storage_free_bytes ?? 0)} free)`
                    : o.storage_original_bytes != null
                      ? `${formatBytes(o.storage_original_bytes)} originals`
                      : undefined
                }
                icon="storage"
                tone={
                  o.storage_used_pct != null && o.storage_used_pct >= 90
                    ? 'bad'
                    : o.storage_used_pct != null && o.storage_used_pct >= 75
                      ? 'warn'
                      : 'neutral'
                }
              />
            )}
            <AdminKpiCard
              label="Paid this month"
              value={rupees(o.paid_this_month_paise)}
              hint={`${o.open_orders} orders waiting`}
              icon="card"
            />
            <AdminKpiCard
              label="Monthly estimate"
              value={rupees(o.mrr_paise_estimate)}
              hint={
                o.gateway.provider === 'none'
                  ? 'Payment gateway off'
                  : o.gateway.provider === 'fake'
                    ? 'SIMULATED (no money moves)'
                    : o.gateway.provider
              }
              icon="activity"
              tone={o.gateway.provider === 'fake' ? 'warn' : 'neutral'}
            />
          </div>

          {o.storage_total_bytes != null && o.storage_cap_bytes != null && (
            <div className="mb-4 rounded-xl border border-line bg-surface px-4 py-3">
              <div className="flex flex-wrap items-center justify-between gap-2 text-xs">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-semibold text-ink">
                    {o.storage_provider === 'b2' ? 'Backblaze B2' : o.storage_provider ?? 'Storage'} capacity
                  </span>
                  <Badge tone="accent">{formatBytes(o.storage_cap_bytes)} allotted</Badge>
                  <span className="text-muted tabular-nums">
                    <strong className="text-ink">{formatBytes(o.storage_total_bytes)}</strong> occupied by all users ({o.storage_used_pct?.toFixed(1) ?? '0.0'}%) ·{' '}
                    <strong className="text-sage-700">{formatBytes(o.storage_free_bytes ?? 0)}</strong> free
                  </span>
                </div>
                <Link to="/admin/storage" className="font-medium text-brand-700 hover:underline">
                  Storage & per-user usage →
                </Link>
              </div>
              <div className="admin-meter mt-2 h-2">
                <div
                  className={`admin-meter-fill ${
                    (o.storage_used_pct ?? 0) >= 90 ? 'tone-bad' : (o.storage_used_pct ?? 0) >= 75 ? 'tone-warn' : ''
                  }`}
                  style={{ width: `${Math.min(100, Math.max(o.storage_total_bytes > 0 ? 2 : 0, o.storage_used_pct ?? 0))}%` }}
                />
              </div>
            </div>
          )}

          <div className="mb-5 flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-surface px-4 py-2.5 text-xs text-muted">
            <div className="flex flex-wrap items-center gap-1.5">
              <span className="font-medium text-ink">By plan:</span>
              {Object.entries(o.by_plan).map(([k, n]) => (
                <Badge key={k} tone="neutral">
                  {k}: {n}
                </Badge>
              ))}
            </div>
            <div className="flex flex-wrap items-center gap-3">
              {o.workers_online != null && (
                <StatusDot tone={o.workers_online > 0 ? 'good' : 'warn'}>
                  {o.workers_online} worker{o.workers_online === 1 ? '' : 's'} online
                </StatusDot>
              )}
              <span>{o.note}</span>
            </div>
          </div>
        </>
      )}

      {list.error && <ErrorState message={list.error.message} onRetry={() => list.refetch()} />}

      <AdminTableCard
        toolbar={
          <>
            <SearchInput
              label="Search by workspace name or owner e-mail"
              placeholder="Search workspace or owner e-mail…"
              value={q}
              onChange={setQ}
              onClear={() => setTerm('')}
            />
            <SegmentedTabs
              label="Workspace status"
              value={statusFilter}
              options={[
                { value: '', label: 'All' },
                { value: 'false', label: 'Active' },
                { value: 'true', label: 'Suspended' },
              ]}
              onChange={(v) => {
                setStatusFilter(v)
                setOffset(0)
              }}
            />
            <SelectField
              label="Plan"
              hideLabel
              className="admin-filter-select"
              value={planFilter}
              onChange={(e) => {
                setPlanFilter(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All plans</option>
              {(plans.data ?? []).map((p) => (
                <option key={p.key} value={p.key}>
                  {p.name}
                </option>
              ))}
            </SelectField>
            <SelectField
              label="Sort"
              hideLabel
              className="admin-filter-select"
              value={sort}
              onChange={(e) => {
                setSort(e.target.value)
                setOffset(0)
              }}
            >
              <option value="created_desc">Newest first</option>
              <option value="frames_desc">Most frames</option>
              <option value="storage_desc">Most storage</option>
              <option value="name_asc">Name A–Z</option>
            </SelectField>
            {hasFilters && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQ('')
                  setTerm('')
                  setPlanFilter('')
                  setStatusFilter('')
                  setSort('created_desc')
                  setOffset(0)
                }}
              >
                Reset
              </Button>
            )}
          </>
        }
        footer={
          list.data && (
            <Pager
              offset={offset}
              limit={limit}
              total={list.data.total}
              onPage={setOffset}
              pageSizeOptions={[25, 50, 100]}
              onLimitChange={setLimit}
            />
          )
        }
      >
        {list.isPending ? (
          <div className="p-8"><PageSpinner /></div>
        ) : (
          <table className="admin-table">
            <caption className="sr-only">Workspaces</caption>
            <thead>
              <tr>
                <th>Workspace</th>
                <th>Owner</th>
                <th>Plan</th>
                <th>Frames</th>
                <th>Storage</th>
                <th>Events · Seats</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {(list.data?.items ?? []).map((w) => (
                <tr key={w.id}>
                  <td>
                    <div className="flex items-center gap-3">
                      <AvatarChip name={w.name} />
                      <div className="min-w-0">
                        <Link className="admin-link-primary block truncate" to={`/admin/workspaces/${w.id}`}>
                          {w.name}
                        </Link>
                        <span className="block text-xs text-muted">Created {formatDate(w.created_at)}</span>
                      </div>
                    </div>
                  </td>
                  <td>
                    {w.owners[0] ? (
                      <div>
                        <span className="block text-sm text-ink">{w.owners[0].email}</span>
                        <span className="text-xs text-muted">{w.owners[0].verified ? 'Verified' : 'Unverified'}</span>
                      </div>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td>
                    <Badge tone={w.state === 'active' || w.state === 'founders' ? 'neutral' : 'warn'}>
                      {w.plan_name}
                      {w.state !== 'active' && w.state !== 'founders' ? ` · ${w.state.replace('_', ' ')}` : ''}
                    </Badge>
                  </td>
                  <td>
                    <UsageMeter used={w.frames_used} limit={w.frame_limit} />
                  </td>
                  <td>
                    {w.storage_original_bytes != null ? (
                      <UsageMeter
                        used={w.storage_original_bytes}
                        limit={w.storage_quota_bytes}
                        format={formatBytes}
                      />
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td className="tabular-nums text-sm">
                    <span className="font-medium text-ink">{w.events_used}</span>
                    <span className="text-muted"> events · </span>
                    <span className="font-medium text-ink">{w.seats_used}</span>
                    <span className="text-muted"> seats</span>
                  </td>
                  <td>
                    {w.suspended ? <StatusDot tone="bad">Suspended</StatusDot> : <StatusDot tone="good">Active</StatusDot>}
                  </td>
                </tr>
              ))}
              {list.data && list.data.items.length === 0 && (
                <tr>
                  <td colSpan={7} className="py-10 text-center text-sm text-muted">
                    No workspace matches your current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </AdminTableCard>
    </>
  )
}

type Action = 'plan' | 'limits' | 'extend' | 'pass' | 'suspend' | 'unsuspend' | 'payment' | null

export function AdminWorkspace() {
  const { orgId = '' } = useParams()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'workspace', orgId], queryFn: () => adminApi.workspace(orgId) })
  const plans = useQuery({ queryKey: ['admin', 'plans'], queryFn: adminApi.plans })
  const [act, setAct] = useState<Action>(null)
  const [plan, setPlan] = useState('lens')
  const [cycle, setCycle] = useState<CycleKey>('monthly')
  const [months, setMonths] = useState(1)
  const [frames, setFrames] = useState('')
  const [events, setEvents] = useState('')
  const [seats, setSeats] = useState('')
  const [storageGb, setStorageGb] = useState('')
  const [clearStorage, setClearStorage] = useState(false)
  const [days, setDays] = useState(7)
  const [sku, setSku] = useState('single')
  const done = (msg: string) => {
    toast.show(msg, 'success')
    setAct(null)
    void qc.invalidateQueries({ queryKey: ['admin'] })
  }
  const run = useMutation({
    mutationFn: async (reason: string) => {
      switch (act) {
        case 'plan':
          return adminApi.changePlan(orgId, {
            plan,
            cycle: plans.data?.find((p) => p.key === plan)?.kind === 'paid' ? cycle : null,
            period_months: months,
            reason,
          })
        case 'limits':
          return adminApi.setLimits(orgId, {
            ...(frames ? { frames: Number(frames) } : {}),
            ...(events ? { events: Number(events) } : {}),
            ...(seats ? { seats: Number(seats) } : {}),
            ...(!clearStorage && storageGb ? { storage_bytes: Math.round(Number(storageGb) * 1024 ** 3) } : {}),
            ...(clearStorage ? { clear: ['storage_bytes'] } : {}),
            reason,
          })
        case 'extend':
          return adminApi.extend(orgId, { days, reason })
        case 'pass':
          return adminApi.grantPass(orgId, { sku, reason })
        case 'suspend':
          return adminApi.suspend(orgId, reason)
        case 'unsuspend':
          return adminApi.unsuspend(orgId, reason)
        default:
          throw new Error('Nothing chosen')
      }
    },
    onSuccess: () => done('Done. The workspace owner was told.'),
  })
  const voidInv = useMutation({
    mutationFn: (v: { id: string; reason: string }) => adminApi.voidInvoice(v.id, v.reason),
    onSuccess: () => done('Open order cancelled.'),
  })
  const credit = useMutation({
    mutationFn: (v: { id: string; reason: string }) => adminApi.creditNote(v.id, v.reason),
    onSuccess: () => done('Credit note issued.'),
  })
  const [settleTarget, setSettleTarget] = useState<AdminInvoiceRow | null>(null)
  const [invAct, setInvAct] = useState<{ id: string; kind: 'void' | 'credit' } | null>(null)

  const membersList = q.data?.members ?? []
  const passesList = q.data?.passes ?? []
  const invoicesList = q.data?.invoices ?? []
  const actionsList = q.data?.admin_actions ?? []
  const membersPage = useClientPagination(membersList, 15)
  const passesPage = useClientPagination(passesList, 10)
  const invoicesPage = useClientPagination(invoicesList, 10)
  const actionsPage = useClientPagination(actionsList, 10)

  if (q.isPending) return <PageSpinner />
  if (q.error || !q.data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />
  const w = q.data
  const paidPlan = (plans.data ?? []).find((p) => p.key === plan)?.kind === 'paid'
  const storageTotal = w.storage ? Math.max(1, w.storage.total_bytes) : 1

  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-3 flex items-center gap-2 text-xs text-muted">
        <Link to="/admin" className="hover:text-ink hover:underline">Workspaces</Link>
        <span aria-hidden="true">/</span>
        <span className="font-medium text-ink">{w.name}</span>
      </nav>

      <div className="admin-card mb-6 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <AvatarChip name={w.name} size="lg" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-2xl font-semibold tracking-tight">{w.name}</h1>
                {w.suspended ? <Badge tone="bad">Suspended</Badge> : <Badge tone="good">Active</Badge>}
                <Badge tone="neutral">{w.plan_name}</Badge>
              </div>
              <p className="mt-1 text-sm text-muted">
                Created {formatDate(w.created_at)} · Owner {w.owners[0]?.email ?? '—'}
                {w.owners[0] && !w.owners[0].verified ? ' (e-mail not confirmed)' : ''}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button size="sm" variant="secondary" onClick={() => setAct('plan')}>Change plan</Button>
            <Button size="sm" variant="secondary" onClick={() => setAct('limits')}>Set limits</Button>
            <Button size="sm" variant="secondary" onClick={() => setAct('extend')}>Extend period</Button>
            <Button size="sm" variant="secondary" onClick={() => setAct('pass')}>Grant passes</Button>
            <Button size="sm" variant="secondary" onClick={() => setAct('payment')}>Record a payment</Button>
            {w.suspended ? (
              <Button size="sm" onClick={() => setAct('unsuspend')}>Unsuspend</Button>
            ) : (
              <Button size="sm" variant="danger" onClick={() => setAct('suspend')}>Suspend</Button>
            )}
          </div>
        </div>
      </div>

      {w.suspended && (
        <Alert tone="bad" className="mb-5">
          Suspended {w.suspended_at ? formatDate(w.suspended_at) : ''}: {w.suspended_reason}. The owner can still view and download everything.
        </Alert>
      )}

      <div className="admin-kpi-grid">
        <AdminKpiCard
          label="Plan & cycle"
          value={w.plan_name}
          hint={`${w.state}${w.period_end ? ` · until ${formatDate(w.period_end)}` : ''}${w.subscription?.complimentary ? ' · complimentary' : ''}`}
          icon="tag"
        />
        <AdminKpiCard
          label="Frames"
          value={`${w.frames_used.toLocaleString('en-IN')} / ${limitText(w.frame_limit)}`}
          hint={w.frame_limit ? `${Math.round((w.frames_used / w.frame_limit) * 100)}% used` : 'No frame cap'}
          icon="photo"
        />
        <AdminKpiCard
          label="Events · seats"
          value={`${w.event_count} · ${w.seats_used}`}
          hint={`${w.photo_count.toLocaleString('en-IN')} live photos`}
          icon="users"
        />
        <AdminKpiCard
          label="Storage charged"
          value={w.storage ? formatBytes(w.storage.charged_bytes) : '—'}
          hint={w.storage?.quota_bytes != null ? `of ${formatBytes(w.storage.quota_bytes)} quota` : 'No storage quota'}
          icon="storage"
        />
      </div>

      {w.subscription && Object.keys(w.subscription.overrides).length > 0 && (
        <Alert tone="neutral" className="mb-5">
          Active limit overrides: {Object.entries(w.subscription.overrides).map(([k, v]) => `${k} = ${v}`).join(', ')}
        </Alert>
      )}

      {(w.storage || w.processing || w.ai_30d || w.events_breakdown) && (
        <div className="mb-6 grid gap-4 lg:grid-cols-2">
          {w.storage && (
            <Card>
              <div className="flex items-center justify-between">
                <h2 className="font-medium">Storage & quota</h2>
                <span className="text-xs text-muted tabular-nums">
                  {formatBytes(w.storage.charged_bytes)} / {w.storage.quota_bytes != null ? formatBytes(w.storage.quota_bytes) : 'unlimited'}
                </span>
              </div>
              <div className="mt-3 flex h-2.5 w-full overflow-hidden rounded-full bg-[#edf0f7]" aria-hidden="true">
                {[
                  [w.storage.original_bytes, '#263ee8'],
                  [w.storage.preview_bytes, '#06b6d4'],
                  [w.storage.small_bytes, '#f59e0b'],
                  [w.storage.export_bytes, '#8b5cf6'],
                ].map(([bytes, color], idx) =>
                  Number(bytes) > 0 ? (
                    <span
                      key={idx}
                      style={{ width: `${Math.min(100, (Number(bytes) / storageTotal) * 100)}%`, backgroundColor: String(color) }}
                      className="h-full min-w-[2px]"
                    />
                  ) : null,
                )}
              </div>
              <div className="mt-4 grid grid-cols-2 gap-2.5 text-sm">
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2 rounded-full bg-[#263ee8]" />Originals</span>
                  <strong className="tabular-nums">{formatBytes(w.storage.original_bytes)}</strong>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2 rounded-full bg-[#06b6d4]" />Previews</span>
                  <strong className="tabular-nums">{formatBytes(w.storage.preview_bytes)}</strong>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2 rounded-full bg-[#f59e0b]" />Thumbnails</span>
                  <strong className="tabular-nums">{formatBytes(w.storage.small_bytes)}</strong>
                </div>
                <div className="flex items-center justify-between rounded-lg border border-line px-3 py-2">
                  <span className="flex items-center gap-2 text-muted"><span className="size-2 rounded-full bg-[#8b5cf6]" />Exports</span>
                  <strong className="tabular-nums">{formatBytes(w.storage.export_bytes)}</strong>
                </div>
              </div>
              <p className="mt-3 text-xs text-muted">
                Reserved in-flight: {formatBytes(w.storage.reserved_bytes)} ({w.storage.pending_uploads} active) · Total held: {formatBytes(w.storage.total_bytes)}
              </p>
            </Card>
          )}
          {(w.processing || w.ai_30d || w.events_breakdown) && (
            <Card>
              <h2 className="font-medium">Events, processing & AI</h2>
              <div className="mt-3 grid grid-cols-2 gap-2.5 text-sm">
                {w.events_breakdown && (
                  <>
                    <div className="rounded-lg border border-line px-3 py-2">
                      <span className="block text-xs text-muted">Active events</span>
                      <strong className="text-base tabular-nums">{w.events_breakdown.active}</strong>
                    </div>
                    <div className="rounded-lg border border-line px-3 py-2">
                      <span className="block text-xs text-muted">Galleries · archived</span>
                      <strong className="text-base tabular-nums">{w.events_breakdown.galleries} · {w.events_breakdown.archived}</strong>
                    </div>
                  </>
                )}
                {w.processing && (
                  <>
                    <div className="rounded-lg border border-line px-3 py-2">
                      <span className="block text-xs text-muted">Faces indexed</span>
                      <strong className="text-base tabular-nums">{w.processing.faces_indexed.toLocaleString('en-IN')}</strong>
                    </div>
                    <div className="rounded-lg border border-line px-3 py-2">
                      <span className="block text-xs text-muted">Jobs (q / run / fail)</span>
                      <strong className="text-base tabular-nums">{w.processing.queued} / {w.processing.leased} / {w.processing.failed}</strong>
                    </div>
                    <div className="rounded-lg border border-line px-3 py-2">
                      <span className="block text-xs text-muted">Quarantined assets</span>
                      <strong className="text-base tabular-nums">{w.processing.quarantined_assets}</strong>
                    </div>
                  </>
                )}
                {w.ai_30d && (
                  <div className="rounded-lg border border-line px-3 py-2">
                    <span className="block text-xs text-muted">AI usage (30d)</span>
                    <strong className="text-base tabular-nums">{w.ai_30d.calls} calls</strong>
                    <span className="block text-xs text-muted">{(w.ai_30d.prompt_tokens + w.ai_30d.completion_tokens).toLocaleString('en-IN')} tokens</span>
                  </div>
                )}
              </div>
              {w.invitations_pending != null && (
                <p className="mt-3 text-xs text-muted">Pending team invitations: <strong>{w.invitations_pending}</strong></p>
              )}
            </Card>
          )}
        </div>
      )}

      {w.members && (
        <AdminTableCard
          className="mb-6"
          toolbar={<h2 className="font-medium">Team & access ({w.members.length})</h2>}
          footer={<Pager offset={membersPage.offset} limit={membersPage.limit} total={membersPage.total} onPage={membersPage.setOffset} />}
        >
          <table className="admin-table">
            <thead>
              <tr>
                <th>Member</th>
                <th>Account type</th>
                <th>Role</th>
                <th>Effective perms</th>
                <th>Events assigned</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {membersPage.items.map((m) => (
                <tr key={m.user_id}>
                  <td>
                    <div className="flex items-center gap-3">
                      <AvatarChip name={m.name} />
                      <div>
                        <Link className="admin-link-primary block" to={`/admin/users/${m.user_id}`}>{m.name}</Link>
                        <span className="text-xs text-muted">{m.email}</span>
                      </div>
                    </div>
                  </td>
                  <td>{accountTypeLabel(m.account_type)}</td>
                  <td><Badge tone="accent">{m.role_label}</Badge></td>
                  <td className="tabular-nums">{m.effective_permissions_count}</td>
                  <td>{m.role === 'collaborator' || m.role === 'organizer' || m.event_assignments_count > 0 ? m.event_assignments_count : 'All'}</td>
                  <td>{m.is_active ? <StatusDot tone="good">Active</StatusDot> : <StatusDot tone="bad">Disabled</StatusDot>}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </AdminTableCard>
      )}

      {passesList.length > 0 && (
        <AdminTableCard
          className="mb-6"
          toolbar={<h2 className="font-medium">Event passes ({passesList.length})</h2>}
          footer={<Pager offset={passesPage.offset} limit={passesPage.limit} total={passesPage.total} onPage={passesPage.setOffset} />}
        >
          <table className="admin-table">
            <thead><tr><th>Pass</th><th>Frames</th><th>State</th><th>Expires</th></tr></thead>
            <tbody>
              {passesPage.items.map((p) => (
                <tr key={p.id}>
                  <td className="font-medium capitalize">{p.kind}</td>
                  <td className="tabular-nums">{p.frames.toLocaleString('en-IN')}</td>
                  <td>{p.active ? <StatusDot tone="good">Active</StatusDot> : p.activated_at ? <Badge tone="neutral">Ended</Badge> : <Badge tone="neutral">Unused</Badge>}</td>
                  <td className="text-xs text-muted">{p.expires_at ? formatDate(p.expires_at) : 'Not started'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </AdminTableCard>
      )}

      <AdminTableCard
        className="mb-6"
        toolbar={
          <div className="flex w-full flex-wrap items-center justify-between gap-2">
            <h2 className="font-medium">Invoices ({invoicesList.length})</h2>
            <div className="flex flex-wrap items-center gap-2">
              <Button size="sm" variant="secondary" onClick={() => setAct('payment')}>Collect payment</Button>
              <Link to={`/admin/invoices?org_id=${orgId}`} className="text-xs font-medium text-brand-700 hover:underline">
                All workspace invoices →
              </Link>
            </div>
          </div>
        }
        footer={<Pager offset={invoicesPage.offset} limit={invoicesPage.limit} total={invoicesPage.total} onPage={invoicesPage.setOffset} />}
      >
        <table className="admin-table">
          <thead><tr><th>Number</th><th>Method & Ref</th><th>Date</th><th className="text-right">Total</th><th>State</th><th /></tr></thead>
          <tbody>
            {invoicesPage.items.map((i) => (
              <tr key={i.id}>
                <td className="font-medium">
                  <Link className="admin-link-primary" to={`/admin/invoices/${i.id}`}>
                    {i.number ?? 'Open order'}
                  </Link>
                  {i.simulated && <Badge tone="warn" className="ml-2">Simulated</Badge>}
                </td>
                <td className="text-xs text-muted">
                  <span className="font-medium text-ink">{paymentMethodSummary(i)}</span>
                  {i.payment_ref ? <span className="ml-1.5 font-mono">· {i.payment_ref}</span> : null}
                </td>
                <td className="text-xs text-muted">{formatDate(i.paid_at ?? i.created_at)}</td>
                <td className="text-right font-medium tabular-nums">{rupees(i.total_paise)}</td>
                <td>{invoiceStateText(i)}</td>
                <td className="space-x-2 text-right">
                  <Link to={`/admin/invoices/${i.id}`} className="text-xs font-medium text-brand-700 hover:underline">View</Link>
                  {i.state === 'open' && (
                    <>
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() =>
                          setSettleTarget({
                            ...i,
                            org_id: orgId,
                            org_name: w.name,
                          })
                        }
                      >
                        Mark paid
                      </Button>
                      <Button size="sm" variant="ghost" onClick={() => setInvAct({ id: i.id, kind: 'void' })}>Void</Button>
                    </>
                  )}
                  {i.state === 'paid' && i.series === 'INV' && <Button size="sm" variant="secondary" onClick={() => setInvAct({ id: i.id, kind: 'credit' })}>Credit note</Button>}
                </td>
              </tr>
            ))}
            {w.invoices.length === 0 && (
              <tr><td colSpan={6} className="py-6 text-center text-sm text-muted">No invoices yet.</td></tr>
            )}
          </tbody>
        </table>
      </AdminTableCard>

      <Card>
        <div className="flex items-center justify-between">
          <h2 className="font-medium">What the platform changed (also shown to the owner as “Platform support”)</h2>
          <span className="text-xs text-muted">{actionsList.length} recorded</span>
        </div>
        <ul role="list" className="mt-3 divide-y divide-line text-sm">
          {actionsPage.items.map((a, n) => (
            <li key={n} className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
              <div className="flex items-center gap-2">
                <Badge tone="neutral">{a.action.replace('admin.', '').replace(/_/g, ' ')}</Badge>
                <span>{a.reason}</span>
              </div>
              <span className="text-xs text-muted">{formatDateTime(a.at)}</span>
            </li>
          ))}
          {w.admin_actions.length === 0 && <li className="text-sm text-muted">Nothing yet.</li>}
        </ul>
        <Pager className="mt-3 border-t border-line pt-3 px-0" offset={actionsPage.offset} limit={actionsPage.limit} total={actionsPage.total} onPage={actionsPage.setOffset} />
      </Card>

      <ReasonDialog open={act === 'plan'} title="Change plan without payment" confirm="Change plan" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <SelectField label="Plan" value={plan} onChange={(e) => setPlan(e.target.value)}>
          {(plans.data ?? []).map((p) => <option key={p.key} value={p.key}>{p.name}</option>)}
        </SelectField>
        {paidPlan && (
          <>
            <SelectField label="Billing period label" value={cycle} onChange={(e) => setCycle(e.target.value as CycleKey)}>
              {CYCLES.map((c) => <option key={c} value={c}>{CYCLE_LABEL[c]}</option>)}
            </SelectField>
            <TextField label="Given for (months)" type="number" min={1} max={36} value={months} onChange={(e) => setMonths(Number(e.target.value) || 1)} />
          </>
        )}
      </ReasonDialog>
      <ReasonDialog open={act === 'limits'} title="Set limits for this workspace" confirm="Save limits" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <p className="text-sm text-muted">Leave a box empty to keep the plan’s own limit.</p>
        <TextField label="Frames" type="number" min={0} value={frames} onChange={(e) => setFrames(e.target.value)} />
        <TextField label="Live events" type="number" min={0} value={events} onChange={(e) => setEvents(e.target.value)} />
        <TextField label="Team seats" type="number" min={1} value={seats} onChange={(e) => setSeats(e.target.value)} />
        <TextField label="Storage quota (GB)" type="number" min={0} step="0.5" value={storageGb} onChange={(e) => setStorageGb(e.target.value)} disabled={clearStorage} />
        <label className="flex items-center gap-2 text-sm">
          <input type="checkbox" checked={clearStorage} onChange={(e) => setClearStorage(e.target.checked)} /> Clear storage quota override (use default)
        </label>
      </ReasonDialog>
      <ReasonDialog open={act === 'extend'} title="Extend the paid period" confirm="Extend" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <TextField label="Days to add" type="number" min={1} max={366} value={days} onChange={(e) => setDays(Number(e.target.value) || 1)} />
      </ReasonDialog>
      <ReasonDialog open={act === 'pass'} title="Grant Event Passes" confirm="Grant" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <SelectField label="Pass" value={sku} onChange={(e) => setSku(e.target.value)}>
          <option value="single">Single pass</option>
          <option value="pack5">Pack of 5</option>
          <option value="pack15">Pack of 15</option>
          <option value="pack40">Pack of 40</option>
          <option value="plus">Plus pass</option>
        </SelectField>
      </ReasonDialog>
      <CollectPaymentDialog
        open={act === 'payment'}
        onClose={() => setAct(null)}
        fixedOrgId={orgId}
        fixedOrgName={w.name}
      />
      <CollectPaymentDialog
        open={!!settleTarget}
        onClose={() => setSettleTarget(null)}
        settleInvoice={settleTarget}
      />
      <ReasonDialog open={act === 'suspend'} title="Suspend this workspace" confirm="Suspend" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)}>
        <p className="text-sm text-muted">Uploading, new events and new share links stop, and the public portfolio goes offline. Nothing is deleted or hidden from the owner.</p>
      </ReasonDialog>
      <ReasonDialog open={act === 'unsuspend'} title="Unsuspend this workspace" confirm="Unsuspend" busy={run.isPending} error={run.error?.message} onClose={() => setAct(null)} onSubmit={(r) => run.mutate(r)} />
      <ReasonDialog
        open={!!invAct}
        title={invAct?.kind === 'void' ? 'Void unpaid order' : 'Issue a credit note'}
        confirm={invAct?.kind === 'void' ? 'Void order' : 'Issue credit note'}
        busy={voidInv.isPending || credit.isPending}
        error={voidInv.error?.message ?? credit.error?.message}
        onClose={() => setInvAct(null)}
        onSubmit={(r) => {
          if (!invAct) return
          ;(invAct.kind === 'void' ? voidInv : credit).mutate({ id: invAct.id, reason: r }, { onSuccess: () => setInvAct(null) })
        }}
      />
    </>
  )
}

/** 22.5: studios that asked about the custom plan. */
function DarkroomRequests() {
  const qc = useQueryClient()
  const q = useQuery({ queryKey: ['admin', 'darkroom'], queryFn: adminApi.darkroom })
  const done = useMutation({ mutationFn: (id: string) => adminApi.darkroomHandled(id), onSuccess: () => void qc.invalidateQueries({ queryKey: ['admin', 'darkroom'] }) })
  if (!Array.isArray(q.data) || q.data.length === 0) return null
  return (
    <section className="mt-8" aria-labelledby="darkroom-h">
      <h2 id="darkroom-h" className="font-display text-lg font-semibold">Darkroom requests</h2>
      {done.error && <Alert>{done.error.message}</Alert>}
      <ul role="list" className="mt-3 space-y-3">
        {q.data.map((r) => (
          <li key={r.id} className="rounded-lg border border-line bg-surface p-4">
            <p className="font-medium">
              <Link to={`/admin/workspaces/${r.org_id}`} className="hover:underline">{r.org_name}</Link> · {r.contact_name} · {r.email}
              {r.phone ? ` · ${r.phone}` : ''}
            </p>
            <p className="mt-1 whitespace-pre-line text-sm">{r.message}</p>
            <p className="mt-1 text-xs text-muted">{formatDate(r.created_at)}</p>
            {r.handled_at ? <StatusDot tone="neutral">Handled</StatusDot> : <Button size="sm" variant="secondary" className="mt-2" onClick={() => done.mutate(r.id)}>Mark handled</Button>}
          </li>
        ))}
      </ul>
    </section>
  )
}

// ---- catalogue ---------------------------------------------------------------------------------------------------
export function AdminPlans() {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'plans'], queryFn: adminApi.plans })
  const [edit, setEdit] = useState<AdminPlan | null>(null)
  const [f, setF] = useState({ name: '', frames: '', events: '', seats: '', messages: '', features: [] as string[], cull: '', galleryDays: '', active: true, prices: {} as Record<string, string> })
  const open = (p: AdminPlan) => {
    setEdit(p)
    setF({ name: p.name, frames: p.frame_limit?.toString() ?? '', events: p.event_limit?.toString() ?? '', seats: p.seat_limit?.toString() ?? '', messages: p.message_allowance?.toString() ?? '', features: p.features ?? [], cull: p.cull_allowance?.toString() ?? '', galleryDays: p.gallery_days?.toString() ?? '', active: p.active, prices: Object.fromEntries(CYCLES.map((c) => [c, p.prices[c] != null ? String(p.prices[c]! / 100) : ''])) })
  }
  const save = useMutation({
    mutationFn: (reason: string) =>
      adminApi.editPlan(edit!.key, {
        name: f.name, frame_limit: f.frames ? Number(f.frames) : null, event_limit: f.events ? Number(f.events) : null, seat_limit: f.seats ? Number(f.seats) : null, message_allowance: f.messages ? Number(f.messages) : null, features: f.features, cull_allowance: f.cull ? Number(f.cull) : null, gallery_days: f.galleryDays ? Number(f.galleryDays) : null, active: f.active,
        prices: Object.fromEntries(CYCLES.filter((c) => f.prices[c]).map((c) => [c, Math.round(Number(f.prices[c]) * 100)])), reason,
      }),
    onSuccess: () => {
      toast.show('Plan saved. It applies to new purchases only.', 'success')
      setEdit(null)
      void qc.invalidateQueries({ queryKey: ['admin', 'plans'] })
    },
  })
  return (
    <>
      <PageHeader title="Plans and prices" subtitle="Changes apply to new purchases. An invoice that was issued keeps the price it was made with, and a running plan keeps its period." />
      <Alert tone="warn" className="mb-5">The seeded plans and prices are drafts from the market research, not settled commercial terms (open decision D19). Prices are before GST, in rupees.</Alert>
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      <AdminTableCard>
        {q.isPending ? (
          <div className="p-8"><PageSpinner /></div>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Plan</th>
                <th>Frames</th>
                <th>Events</th>
                <th>Seats</th>
                {CYCLES.map((c) => <th key={c}>{CYCLE_LABEL[c]}</th>)}
                <th>Status</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(q.data ?? []).map((p) => (
                <tr key={p.key}>
                  <td>
                    <span className="font-semibold text-ink">{p.name}</span>
                    <span className="ml-2 text-xs text-muted">{p.kind}</span>
                  </td>
                  <td className="tabular-nums">{limitText(p.frame_limit)}</td>
                  <td className="tabular-nums">{limitText(p.event_limit)}</td>
                  <td className="tabular-nums">{limitText(p.seat_limit)}</td>
                  {CYCLES.map((c) => (
                    <td key={c} className="tabular-nums">
                      {p.prices[c] != null ? rupees(p.prices[c]) : <span className="text-muted">—</span>}
                    </td>
                  ))}
                  <td>{p.active ? <StatusDot tone="good">For sale</StatusDot> : <StatusDot tone="neutral">Off sale</StatusDot>}</td>
                  <td className="text-right"><Button size="sm" variant="secondary" onClick={() => open(p)}>Edit</Button></td>
                </tr>
              ))}
            </tbody>
          </table>
        )}
      </AdminTableCard>
      <ReasonDialog platformWide open={!!edit} title={`Edit ${edit?.name ?? ''}`} confirm="Save plan" busy={save.isPending} error={save.error?.message} onClose={() => setEdit(null)} onSubmit={(r) => save.mutate(r)}>
        <TextField label="Name" value={f.name} onChange={(e) => setF({ ...f, name: e.target.value })} />
        <div className="grid grid-cols-3 gap-2">
          <TextField label="Frames" type="number" value={f.frames} onChange={(e) => setF({ ...f, frames: e.target.value })} hint="Empty = no limit" />
          <TextField label="Events" type="number" value={f.events} onChange={(e) => setF({ ...f, events: e.target.value })} />
          <TextField label="Seats" type="number" value={f.seats} onChange={(e) => setF({ ...f, seats: e.target.value })} />
        </div>
        <TextField label="SMS and WhatsApp a month" type="number" min={0} value={f.messages} onChange={(e) => setF({ ...f, messages: e.target.value })} hint="Charged to the platform’s own account. Empty = no limit, 0 = none." />
        <div className="grid grid-cols-2 gap-2">
          <TextField label="Photos culled a month" type="number" min={0} value={f.cull} onChange={(e) => setF({ ...f, cull: e.target.value })} hint="Empty = no limit" />
          <TextField label="Days a gallery stays open" type="number" min={1} value={f.galleryDays} onChange={(e) => setF({ ...f, galleryDays: e.target.value })} hint="Empty = while paid" />
        </div>
        <fieldset>
          <legend className="mb-1.5 text-sm font-medium">The plan includes</legend>
          <div className="grid gap-1 sm:grid-cols-2">
            {Object.entries(FEATURE_LABELS).map(([key, label]) => (
              <label key={key} className="flex items-start gap-2 text-sm">
                <input type="checkbox" checked={f.features.includes(key)} onChange={(e) => setF({ ...f, features: e.target.checked ? [...f.features, key] : f.features.filter((x) => x !== key) })} />
                <span>
                  {label}
                  {NOT_DELIVERED.includes(key) && <span className="block text-xs text-muted">Not built yet; customers do not see it</span>}
                </span>
              </label>
            ))}
          </div>
        </fieldset>
        {edit?.kind === 'paid' && (
          <div className="grid grid-cols-2 gap-2">
            {CYCLES.map((c) => <TextField key={c} label={`${CYCLE_LABEL[c]} (₹)`} type="number" min={0} value={f.prices[c] ?? ''} onChange={(e) => setF({ ...f, prices: { ...f.prices, [c]: e.target.value } })} />)}
          </div>
        )}
        <label className="flex items-center gap-2 text-sm"><input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> For sale</label>
      </ReasonDialog>
      <DarkroomRequests />
    </>
  )
}

// ---- all invoices ----------------------------------------------------------------------------------------------------
export function AdminInvoices() {
  const qc = useQueryClient()
  const toast = useToast()
  const [searchParams, setSearchParams] = useSearchParams()
  const orgFilter = searchParams.get('org_id') ?? ''
  const [qText, setQText] = useState('')
  const [term, setTerm] = useState('')
  const [state, setState] = useState<'' | 'open' | 'paid' | 'credited' | 'void'>('')
  const [channel, setChannel] = useState('')
  const [kind, setKind] = useState('')
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(25)

  const [collectOpen, setCollectOpen] = useState(false)
  const [settleTarget, setSettleTarget] = useState<AdminInvoiceRow | null>(null)
  const [invAct, setInvAct] = useState<{ id: string; kind: 'void' | 'credit' } | null>(null)

  useEffect(() => {
    const t = setTimeout(() => {
      setOffset(0)
      setTerm(qText.trim())
    }, 200)
    return () => clearTimeout(t)
  }, [qText])

  const q = useQuery({
    queryKey: ['admin', 'invoices', orgFilter, term, state, channel, kind, offset, limit],
    queryFn: () =>
      adminApi.invoices({
        org_id: orgFilter || undefined,
        q: term || undefined,
        state: state || undefined,
        channel: channel || undefined,
        kind: kind || undefined,
        offset,
        limit,
      }),
  })

  const voidInv = useMutation({
    mutationFn: (v: { id: string; reason: string }) => adminApi.voidInvoice(v.id, v.reason),
    onSuccess: () => {
      toast.show('Open order cancelled.', 'success')
      setInvAct(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })
  const credit = useMutation({
    mutationFn: (v: { id: string; reason: string }) => adminApi.creditNote(v.id, v.reason),
    onSuccess: () => {
      toast.show('Credit note issued.', 'success')
      setInvAct(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })

  const s = q.data?.summary
  const hasFilters = !!(qText || state || channel || kind || orgFilter)

  return (
    <>
      <PageHeader
        title="Invoices & offline collection"
        subtitle="Track every order, bank/UPI payment, credit note and tax invoice across workspaces."
        actions={
          <Button onClick={() => setCollectOpen(true)}>
            Collect offline payment
          </Button>
        }
      />
      {s && (
        <div className="admin-kpi-grid">
          <AdminKpiCard
            label="Total collected"
            value={rupees(s.total_collected_paise)}
            hint={`${s.paid_count} paid invoice${s.paid_count === 1 ? '' : 's'}`}
            icon="card"
            tone="good"
          />
          <AdminKpiCard
            label="Collected this month"
            value={rupees(s.paid_this_month_paise)}
            hint="Non-simulated settled revenue"
            icon="activity"
          />
          <AdminKpiCard
            label="Offline collected"
            value={rupees(s.offline_collected_paise)}
            hint={`${s.offline_count} bank / UPI / cash payment${s.offline_count === 1 ? '' : 's'}`}
            icon="check"
          />
          <AdminKpiCard
            label="Orders waiting"
            value={s.open_count}
            hint={`${rupees(s.open_paise)} awaiting settlement`}
            icon="clock"
            tone={s.open_count > 0 ? 'warn' : 'neutral'}
          />
        </div>
      )}

      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      <AdminTableCard
        toolbar={
          <>
            <SearchInput
              label="Search invoice number, workspace, UTR or payer"
              placeholder="Search number, workspace, UTR, UPI ID…"
              value={qText}
              onChange={setQText}
              onClear={() => setTerm('')}
            />
            <SegmentedTabs
              label="Invoice state"
              value={state}
              options={[
                { value: '', label: 'All' },
                { value: 'open', label: 'Waiting' },
                { value: 'paid', label: 'Paid' },
                { value: 'credited', label: 'Credited' },
                { value: 'void', label: 'Cancelled' },
              ]}
              onChange={(v) => {
                setState(v)
                setOffset(0)
              }}
            />
            <SelectField
              label="Payment method"
              hideLabel
              className="admin-filter-select"
              value={channel}
              onChange={(e) => {
                setChannel(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All methods</option>
              <option value="upi">UPI</option>
              <option value="bank">Bank transfer</option>
              <option value="cash">Cash</option>
              <option value="cheque">Cheque</option>
              <option value="card">Card / POS</option>
              <option value="gateway">Online gateway</option>
              <option value="other">Other offline</option>
            </SelectField>
            <SelectField
              label="Invoice kind"
              hideLabel
              className="admin-filter-select"
              value={kind}
              onChange={(e) => {
                setKind(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All types</option>
              <option value="subscription">Subscription</option>
              <option value="event_pass">Event pass</option>
              <option value="addon">Add-on</option>
              <option value="manual">Custom charge</option>
              <option value="credit_note">Credit note</option>
            </SelectField>
            {hasFilters && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQText('')
                  setTerm('')
                  setState('')
                  setChannel('')
                  setKind('')
                  if (orgFilter) setSearchParams({})
                  setOffset(0)
                }}
              >
                Reset
              </Button>
            )}
          </>
        }
        footer={
          q.data && (
            <Pager
              offset={offset}
              limit={limit}
              total={q.data.total}
              onPage={setOffset}
              pageSizeOptions={[25, 50, 100]}
              onLimitChange={setLimit}
            />
          )
        }
      >
        {q.isPending ? (
          <div className="p-8"><PageSpinner /></div>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Number</th>
                <th>Workspace</th>
                <th>For</th>
                <th>Method & Reference</th>
                <th>Date</th>
                <th className="text-right">Total</th>
                <th>State</th>
                <th />
              </tr>
            </thead>
            <tbody>
              {(q.data?.items ?? []).map((i) => (
                <tr key={i.id}>
                  <td className="font-medium whitespace-nowrap">
                    <Link className="admin-link-primary" to={`/admin/invoices/${i.id}`}>
                      {i.number ?? 'Open order'}
                    </Link>
                    {i.simulated && <Badge tone="warn" className="ml-2">Simulated</Badge>}
                  </td>
                  <td>
                    {i.org_id ? (
                      <Link className="admin-link-primary" to={`/admin/workspaces/${i.org_id}`}>
                        {i.org_name ?? i.org_id}
                      </Link>
                    ) : (
                      '—'
                    )}
                  </td>
                  <td className="text-xs text-muted">
                    <span className="text-ink">{i.description ?? i.kind}</span>
                  </td>
                  <td className="text-xs text-muted">
                    <span className="font-medium text-ink">{paymentMethodSummary(i)}</span>
                    {i.payment_ref && <span className="block font-mono">{i.payment_ref}</span>}
                    {i.payer_name && <span className="block">{i.payer_name}</span>}
                  </td>
                  <td className="whitespace-nowrap text-xs text-muted">{formatDate(i.paid_at ?? i.created_at)}</td>
                  <td className="text-right font-medium tabular-nums">{rupees(i.total_paise)}</td>
                  <td>
                    <StatusDot tone={i.state === 'paid' ? 'good' : i.state === 'open' ? 'warn' : 'neutral'}>
                      {invoiceStateText(i)}
                    </StatusDot>
                  </td>
                  <td className="whitespace-nowrap space-x-2 text-right">
                    <Link to={`/admin/invoices/${i.id}`} className="text-xs font-medium text-brand-700 hover:underline">
                      View
                    </Link>
                    {i.state === 'open' && (
                      <>
                        <Button size="sm" variant="secondary" onClick={() => setSettleTarget(i)}>
                          Mark paid
                        </Button>
                        <Button size="sm" variant="ghost" onClick={() => setInvAct({ id: i.id, kind: 'void' })}>
                          Void
                        </Button>
                      </>
                    )}
                    {i.state === 'paid' && i.series === 'INV' && (
                      <Button size="sm" variant="secondary" onClick={() => setInvAct({ id: i.id, kind: 'credit' })}>
                        Credit note
                      </Button>
                    )}
                  </td>
                </tr>
              ))}
              {q.data && q.data.items.length === 0 && (
                <tr>
                  <td colSpan={8} className="py-10 text-center text-sm text-muted">
                    No invoices match your current filters.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </AdminTableCard>

      <CollectPaymentDialog
        open={collectOpen}
        onClose={() => setCollectOpen(false)}
        fixedOrgId={orgFilter || undefined}
      />
      <CollectPaymentDialog
        open={!!settleTarget}
        onClose={() => setSettleTarget(null)}
        settleInvoice={settleTarget}
      />
      <ReasonDialog
        open={!!invAct}
        title={invAct?.kind === 'void' ? 'Void unpaid order' : 'Issue a credit note'}
        confirm={invAct?.kind === 'void' ? 'Void order' : 'Issue credit note'}
        busy={voidInv.isPending || credit.isPending}
        error={voidInv.error?.message ?? credit.error?.message}
        onClose={() => setInvAct(null)}
        onSubmit={(r) => {
          if (!invAct) return
          ;(invAct.kind === 'void' ? voidInv : credit).mutate({ id: invAct.id, reason: r })
        }}
      />
    </>
  )
}

// ---- the platform's own details ----------------------------------------------------------------------------------
export function AdminSettings() {
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'settings'], queryFn: adminApi.settings })
  const [f, setF] = useState<PlatformSettings | null>(null)
  const [ask, setAsk] = useState(false)
  useEffect(() => {
    if (q.data && !f) setF(q.data)
  }, [q.data, f])
  const save = useMutation({
    mutationFn: (reason: string) =>
      adminApi.saveSettings({
        supplier_name: f?.supplier_name || null,
        supplier_gstin: f?.supplier_gstin || null,
        supplier_address: f?.supplier_address || null,
        sac_code: f?.sac_code || null,
        invoice_footer: f?.invoice_footer || null,
        grace_days: f?.grace_days ?? 7,
        free_workspace_limit: f?.free_workspace_limit,
        reason,
      }),
    onSuccess: (r) => {
      setF(r)
      setAsk(false)
      toast.show('Saved. New invoices use these details.', 'success')
      void qc.invalidateQueries({ queryKey: ['admin', 'settings'] })
    },
  })
  const set = (k: keyof PlatformSettings, v: string) => setF((p) => ({ ...(p as PlatformSettings), [k]: v }))
  const readyForTax = !!(f?.supplier_name && f?.supplier_gstin && f?.supplier_address)
  return (
    <>
      <PageHeader title="Platform settings" subtitle="The supplier details printed on every invoice, and how long a lapsed plan keeps working." />
      <Alert tone="warn" className="mb-5">
        An invoice is a certified tax invoice only when the supplier’s name, GST number and address are set and have been checked by your accountant (open decision D19). Until then every invoice says so.
      </Alert>
      {q.isPending && <PageSpinner />}
      {f && (
        <div className="space-y-5">
          <Card>
            <div className="mb-4 flex items-center justify-between gap-2">
              <div>
                <h2 className="font-medium">Supplier legal identity & GST</h2>
                <p className="text-xs text-muted">Printed on every new invoice and credit note.</p>
              </div>
              <StatusDot tone={readyForTax ? 'good' : 'warn'}>
                {readyForTax ? 'Tax details filled' : 'Draft / incomplete'}
              </StatusDot>
            </div>
            <div className="grid gap-3 sm:grid-cols-2">
              <TextField label="Supplier legal name" value={f.supplier_name ?? ''} onChange={(e) => set('supplier_name', e.target.value)} maxLength={150} />
              <TextField label="Supplier GST number" value={f.supplier_gstin ?? ''} onChange={(e) => set('supplier_gstin', e.target.value.toUpperCase())} maxLength={15} />
              <TextField label="Service code (SAC)" value={f.sac_code ?? ''} onChange={(e) => set('sac_code', e.target.value)} maxLength={12} />
              <TextField className="sm:col-span-2" label="Supplier address" value={f.supplier_address ?? ''} onChange={(e) => set('supplier_address', e.target.value)} maxLength={400} />
              <TextField className="sm:col-span-2" label="Invoice footer" value={f.invoice_footer ?? ''} onChange={(e) => set('invoice_footer', e.target.value)} maxLength={400} />
            </div>
          </Card>

          <Card>
            <h2 className="font-medium">Subscription lifecycle</h2>
            <p className="mb-3 text-xs text-muted">How long a workspace keeps active limits while a renewal payment is overdue.</p>
            <div className="max-w-xs">
              <TextField label="Grace days after a plan ends" type="number" min={0} max={60} value={f.grace_days} onChange={(e) => setF({ ...f, grace_days: Number(e.target.value) || 0 })} />
              <TextField label="Free workspaces one person may own" type="number" min={1} max={10} value={f.free_workspace_limit ?? 2} onChange={(e) => setF({ ...f, free_workspace_limit: Number(e.target.value) || 1 })} />
            </div>
          </Card>

          <div>
            <Button onClick={() => setAsk(true)}>Save settings</Button>
          </div>
        </div>
      )}
      <ReasonDialog platformWide open={ask} title="Save platform settings" confirm="Save" busy={save.isPending} error={save.error?.message} onClose={() => setAsk(false)} onSubmit={(r) => save.mutate(r)} />
    </>
  )
}

// ---- payment events --------------------------------------------------------------------------------------------------
export function AdminWebhooks() {
  const [qText, setQText] = useState('')
  const [term, setTerm] = useState('')
  const [provider, setProvider] = useState('')
  const [stateFilter, setStateFilter] = useState('')
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(25)

  useEffect(() => {
    const t = setTimeout(() => {
      setOffset(0)
      setTerm(qText.trim())
    }, 200)
    return () => clearTimeout(t)
  }, [qText])

  const q = useQuery({
    queryKey: ['admin', 'webhooks', term, provider, stateFilter, offset, limit],
    queryFn: () =>
      adminApi.webhooksPaged({
        q: term || undefined,
        provider: provider || undefined,
        state: stateFilter || undefined,
        offset,
        limit,
      }),
  })
  const hasFilters = !!(qText || provider || stateFilter)

  return (
    <>
      <PageHeader title="Payment events" subtitle="The messages the payment service sent, newest first. Only ids and amounts are kept." />
      {q.error && <ErrorState message={q.error.message} onRetry={() => q.refetch()} />}
      <AdminTableCard
        toolbar={
          <>
            <SearchInput
              label="Search event id, workspace, kind or note"
              placeholder="Search event, workspace or note…"
              value={qText}
              onChange={setQText}
              onClear={() => setTerm('')}
            />
            <SelectField
              label="Provider"
              hideLabel
              className="admin-filter-select"
              value={provider}
              onChange={(e) => {
                setProvider(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All providers</option>
              <option value="razorpay">Razorpay</option>
              <option value="fake">Simulated</option>
            </SelectField>
            <SelectField
              label="Result state"
              hideLabel
              className="admin-filter-select"
              value={stateFilter}
              onChange={(e) => {
                setStateFilter(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All results</option>
              <option value="applied">Applied</option>
              <option value="ignored">Ignored</option>
              <option value="failed">Failed</option>
              <option value="received">Received</option>
            </SelectField>
            {hasFilters && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQText('')
                  setTerm('')
                  setProvider('')
                  setStateFilter('')
                  setOffset(0)
                }}
              >
                Reset
              </Button>
            )}
          </>
        }
        footer={
          q.data && (
            <Pager
              offset={offset}
              limit={limit}
              total={q.data.total}
              onPage={setOffset}
              pageSizeOptions={[25, 50, 100]}
              onLimitChange={setLimit}
            />
          )
        }
      >
        {q.isPending ? (
          <div className="p-8"><PageSpinner /></div>
        ) : (
          <table className="admin-table">
            <thead>
              <tr>
                <th>Received</th>
                <th>Service</th>
                <th>Workspace</th>
                <th>Event</th>
                <th>Result</th>
                <th className="text-right">Amount</th>
              </tr>
            </thead>
            <tbody>
              {(q.data?.items ?? []).map((r) => (
                <tr key={r.id}>
                  <td className="whitespace-nowrap text-xs text-muted">{formatDateTime(r.received_at)}</td>
                  <td>
                    <Badge tone={r.provider === 'fake' ? 'warn' : 'neutral'}>
                      {r.provider === 'fake' ? 'Simulated' : r.provider}
                    </Badge>
                  </td>
                  <td>
                    {r.org_id ? (
                      <Link className="admin-link-primary" to={`/admin/workspaces/${r.org_id}`}>
                        {r.org_name ?? r.org_id}
                      </Link>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td className="font-mono text-xs">
                    <span className="block text-ink">{r.kind ?? '—'}</span>
                    <span className="text-[11px] text-muted">{r.event_id}</span>
                  </td>
                  <td>
                    <StatusDot tone={r.state === 'applied' || r.state === 'processed' ? 'good' : r.state === 'ignored' ? 'neutral' : 'warn'}>
                      {r.state}{r.note ? `: ${r.note}` : ''}
                    </StatusDot>
                  </td>
                  <td className="text-right font-medium tabular-nums">
                    {r.amount_paise != null ? rupees(r.amount_paise) : '—'}
                  </td>
                </tr>
              ))}
              {q.data && q.data.items.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-sm text-muted">
                    Nothing has arrived yet.
                  </td>
                </tr>
              )}
            </tbody>
          </table>
        )}
      </AdminTableCard>
    </>
  )
}
