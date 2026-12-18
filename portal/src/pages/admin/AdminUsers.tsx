import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link, useParams } from 'react-router'
import { adminApi } from '../../api/billing'
import { Alert, Badge, Button, Card, ErrorState, Icon, PageHeader, PageSpinner, SelectField, StatusDot, useClientPagination, useToast } from '../../components/ui'
import { formatBytes, formatDate, formatDateTime } from '../../lib/format'
import { useMe } from '../../lib/session'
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

const PAGE_SIZE = 50

const ROLE_LABELS: Record<string, string> = {
  owner: 'Studio owner',
  admin: 'Studio admin',
  photographer: 'Photographer',
  collaborator: 'Collaborator',
  organizer: 'Event organizer',
}

export function AdminUsers() {
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [accountType, setAccountType] = useState('')
  const [role, setRole] = useState('')
  const [statusFilter, setStatusFilter] = useState<'' | 'active' | 'disabled'>('')
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(PAGE_SIZE)

  useEffect(() => {
    const t = setTimeout(() => {
      setOffset(0)
      setTerm(q.trim())
    }, 200)
    return () => clearTimeout(t)
  }, [q])

  const list = useQuery({
    queryKey: ['admin', 'users', term, accountType, role, statusFilter, offset, limit],
    queryFn: () =>
      adminApi.users({
        q: term || undefined,
        account_type: accountType || undefined,
        role: role || undefined,
        status: statusFilter || undefined,
        offset,
        limit,
      }),
  })
  const s = list.data?.summary
  const hasFilters = !!(q || accountType || role || statusFilter)

  return (
    <>
      <PageHeader title="Users & access" subtitle="Track every user account, account type, workspace role, and session activity across the platform." />
      {s && (
        <div className="admin-kpi-grid">
          <AdminKpiCard
            label="Total users"
            value={s.total}
            hint={`${s.verified} verified · ${s.admins} admin${s.admins === 1 ? '' : 's'}`}
            icon="users"
          />
          <AdminKpiCard
            label="Active accounts"
            value={s.active}
            hint={s.disabled > 0 ? `${s.disabled} disabled` : 'All accounts active'}
            icon="check"
            tone={s.disabled > 0 ? 'warn' : 'good'}
          />
          <AdminKpiCard label="Photography studios" value={s.by_account_type.studio ?? 0} hint="Can create workspaces" icon="brand" />
          <AdminKpiCard label="Event organisers" value={s.by_account_type.organizer ?? 0} hint="Can create workspaces" icon="calendar" />
          <AdminKpiCard label="Photographers" value={s.by_account_type.photographer ?? 0} hint="Single-workspace accounts" icon="photo" />
        </div>
      )}

      {list.error && <ErrorState message={list.error.message} onRetry={() => list.refetch()} />}

      <AdminTableCard
        toolbar={
          <>
            <SearchInput
              label="Search by name or e-mail"
              placeholder="Search users by name or e-mail…"
              value={q}
              onChange={setQ}
              onClear={() => setTerm('')}
            />
            <SegmentedTabs
              label="Account status"
              value={statusFilter}
              options={[
                { value: '', label: 'All' },
                { value: 'active', label: 'Active' },
                { value: 'disabled', label: 'Disabled' },
              ]}
              onChange={(v) => {
                setStatusFilter(v)
                setOffset(0)
              }}
            />
            <SelectField
              label="Account type"
              hideLabel
              className="admin-filter-select"
              value={accountType}
              onChange={(e) => {
                setAccountType(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All account types</option>
              <option value="studio">Photography studio</option>
              <option value="organizer">Event organiser</option>
              <option value="photographer">Photographer</option>
              <option value="invited">Invited member</option>
            </SelectField>
            <SelectField
              label="Workspace role"
              hideLabel
              className="admin-filter-select"
              value={role}
              onChange={(e) => {
                setRole(e.target.value)
                setOffset(0)
              }}
            >
              <option value="">All workspace roles</option>
              {Object.entries(ROLE_LABELS).map(([k, label]) => (
                <option key={k} value={k}>
                  {label}
                </option>
              ))}
            </SelectField>
            {hasFilters && (
              <Button
                size="sm"
                variant="ghost"
                onClick={() => {
                  setQ('')
                  setTerm('')
                  setAccountType('')
                  setRole('')
                  setStatusFilter('')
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
            <caption className="sr-only">Users</caption>
            <thead>
              <tr>
                <th>User</th>
                <th>Account type</th>
                <th>Workspaces</th>
                <th>Roles held</th>
                <th>Sessions</th>
                <th>Status</th>
              </tr>
            </thead>
            <tbody>
              {(list.data?.items ?? []).map((u) => (
                <tr key={u.id}>
                  <td>
                    <div className="flex items-center gap-3">
                      <AvatarChip name={u.display_name} />
                      <div className="min-w-0">
                        <Link className="admin-link-primary block truncate" to={`/admin/users/${u.id}`}>
                          {u.display_name}
                        </Link>
                        <span className="block truncate text-xs text-muted">{u.email}</span>
                      </div>
                    </div>
                  </td>
                  <td>
                    <div className="flex flex-wrap items-center gap-1.5">
                      <span className="text-ink">{accountTypeLabel(u.account_type, u.is_platform_admin)}</span>
                      {u.is_platform_admin && u.account_type && <Badge tone="accent">Platform admin</Badge>}
                    </div>
                  </td>
                  <td className="tabular-nums">{u.workspaces_count}</td>
                  <td>
                    {u.roles.length > 0 ? (
                      <div className="flex flex-wrap gap-1">
                        {u.roles.map((r) => (
                          <Badge key={r} tone="neutral">
                            {ROLE_LABELS[r] ?? r}
                          </Badge>
                        ))}
                      </div>
                    ) : (
                      <span className="text-muted">—</span>
                    )}
                  </td>
                  <td className="tabular-nums">
                    <span className="inline-flex items-center gap-1.5">
                      <span
                        className={`size-2 rounded-full ${u.active_sessions_count > 0 ? 'bg-sage-700' : 'bg-line-strong'}`}
                        aria-hidden="true"
                      />
                      {u.active_sessions_count}
                    </span>
                  </td>
                  <td>
                    {!u.is_active ? (
                      <StatusDot tone="bad">Disabled</StatusDot>
                    ) : u.email_verified ? (
                      <StatusDot tone="good">Active</StatusDot>
                    ) : (
                      <StatusDot tone="warn">Unverified</StatusDot>
                    )}
                  </td>
                </tr>
              ))}
              {list.data && list.data.items.length === 0 && (
                <tr>
                  <td colSpan={6} className="py-10 text-center text-sm text-muted">
                    No user matches your current filters.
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

export function AdminUserDetail() {
  const { userId = '' } = useParams()
  const me = useMe()
  const qc = useQueryClient()
  const toast = useToast()
  const q = useQuery({ queryKey: ['admin', 'user', userId], queryFn: () => adminApi.user(userId) })
  const [act, setAct] = useState<'accountType' | 'status' | null>(null)
  const [nextType, setNextType] = useState<'photographer' | 'studio' | 'organizer'>('studio')
  const [expanded, setExpanded] = useState<Record<string, boolean>>({})

  const mutateType = useMutation({
    mutationFn: (reason: string) => adminApi.setUserAccountType(userId, { account_type: nextType, reason }),
    onSuccess: () => {
      toast.show('Account type updated.', 'success')
      setAct(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })

  const mutateStatus = useMutation({
    mutationFn: (reason: string) => adminApi.setUserStatus(userId, { is_active: !(q.data?.is_active ?? true), reason }),
    onSuccess: () => {
      toast.show('User status updated.', 'success')
      setAct(null)
      void qc.invalidateQueries({ queryKey: ['admin'] })
    },
  })

  const membershipsPage = useClientPagination(q.data?.memberships ?? [], 10)
  const actionsPage = useClientPagination(q.data?.admin_actions ?? [], 10)

  if (q.isPending) return <PageSpinner />
  if (q.error || !q.data) return <ErrorState message={q.error?.message} onRetry={() => q.refetch()} />
  const u = q.data
  const isSelf = me.data?.id === u.id
  return (
    <>
      <nav aria-label="Breadcrumb" className="mb-3 flex items-center gap-2 text-xs text-muted">
        <Link to="/admin/users" className="hover:text-ink hover:underline">Users & access</Link>
        <span aria-hidden="true">/</span>
        <span className="text-ink font-medium">{u.display_name}</span>
      </nav>

      <div className="admin-card mb-6 p-5">
        <div className="flex flex-wrap items-center justify-between gap-4">
          <div className="flex items-center gap-4">
            <AvatarChip name={u.display_name} size="lg" />
            <div>
              <div className="flex flex-wrap items-center gap-2">
                <h1 className="font-display text-2xl font-semibold tracking-tight">{u.display_name}</h1>
                {!u.is_active ? (
                  <Badge tone="bad">Disabled</Badge>
                ) : u.email_verified ? (
                  <Badge tone="good">Verified</Badge>
                ) : (
                  <Badge tone="warn">Unverified</Badge>
                )}
                {u.is_platform_admin && <Badge tone="accent">Platform admin</Badge>}
              </div>
              <p className="mt-1 text-sm text-muted">
                {u.email} · Joined {formatDate(u.created_at)}
              </p>
            </div>
          </div>
          <div className="flex flex-wrap gap-2">
            <Button
              variant="secondary"
              onClick={() => {
                setNextType((u.account_type as 'photographer' | 'studio' | 'organizer') || 'studio')
                setAct('accountType')
              }}
            >
              <Icon name="edit" />
              Change account type
            </Button>
            {!isSelf && (
              <Button variant={u.is_active ? 'danger' : 'primary'} onClick={() => setAct('status')}>
                {u.is_active ? 'Deactivate user' : 'Reactivate user'}
              </Button>
            )}
          </div>
        </div>
      </div>

      {!u.is_active && (
        <Alert tone="bad" className="mb-5">
          This account is disabled and all active sessions have been signed out.
        </Alert>
      )}

      <div className="admin-kpi-grid">
        <AdminKpiCard
          label="Account type"
          value={accountTypeLabel(u.account_type, u.is_platform_admin)}
          hint={u.can_create_workspace ? 'Can create workspaces' : 'Cannot create extra workspaces'}
          icon="user"
        />
        <AdminKpiCard label="Workspaces" value={u.memberships.length} hint="Active memberships" icon="grid" />
        <AdminKpiCard label="Active sessions" value={u.active_sessions_count} hint="Currently signed-in devices" icon="clock" />
        <AdminKpiCard
          label="Account status"
          value={u.is_active ? 'Active' : 'Disabled'}
          hint={u.email_verified ? 'E-mail confirmed' : 'Awaiting e-mail confirmation'}
          icon="check"
          tone={u.is_active ? 'good' : 'bad'}
        />
      </div>

      {u.storage && (
        <Card className="mb-6">
          <div className="flex flex-wrap items-center justify-between gap-2">
            <div>
              <h2 className="font-medium">Storage utilised on disk / cloud</h2>
              <p className="text-xs text-muted">
                {u.storage.files_count.toLocaleString('en-IN')} files uploaded ({u.storage.trashed_files_count} trashed)
              </p>
            </div>
            <div className="text-right">
              <strong className="text-lg tabular-nums">{formatBytes(u.storage.total_bytes)}</strong>
              <Link to="/admin/storage" className="ml-3 text-xs text-brand-700 hover:underline">
                View platform storage
              </Link>
            </div>
          </div>
          <div className="mt-3 grid grid-cols-2 gap-2.5 text-sm sm:grid-cols-5">
            <div className="rounded-lg border border-line px-3 py-2">
              <span className="block text-xs text-muted">Originals</span>
              <strong className="tabular-nums">{formatBytes(u.storage.original_bytes)}</strong>
            </div>
            <div className="rounded-lg border border-line px-3 py-2">
              <span className="block text-xs text-muted">Previews</span>
              <strong className="tabular-nums">{formatBytes(u.storage.preview_bytes)}</strong>
            </div>
            <div className="rounded-lg border border-line px-3 py-2">
              <span className="block text-xs text-muted">Thumbnails</span>
              <strong className="tabular-nums">{formatBytes(u.storage.small_bytes)}</strong>
            </div>
            <div className="rounded-lg border border-line px-3 py-2">
              <span className="block text-xs text-muted">ZIP exports</span>
              <strong className="tabular-nums">{formatBytes(u.storage.export_bytes)}</strong>
            </div>
            <div className="rounded-lg border border-line px-3 py-2">
              <span className="block text-xs text-muted">In trash</span>
              <strong className="tabular-nums">{formatBytes(u.storage.trashed_bytes)}</strong>
            </div>
          </div>
          {Object.keys(u.storage.by_backend).length > 0 && (
            <div className="mt-3 flex flex-wrap gap-1.5">
              {Object.entries(u.storage.by_backend).map(([b, bytes]) => (
                <Badge key={b} tone={b === 'b2' ? 'accent' : 'neutral'}>
                  {b}: {formatBytes(bytes)}
                </Badge>
              ))}
            </div>
          )}
        </Card>
      )}

      <Card className="mb-6">
        <div className="flex items-center justify-between gap-2">
          <h2 className="font-medium">Workspace memberships & effective permissions</h2>
          <span className="text-xs text-muted">{u.memberships.length} workspace{u.memberships.length === 1 ? '' : 's'}</span>
        </div>
        {u.memberships.length === 0 ? (
          <p className="mt-3 text-sm text-muted">No workspace memberships.</p>
        ) : (
          <div className="mt-4 space-y-3">
            {membershipsPage.items.map((m) => {
              const isOpen = !!expanded[m.org_id]
              return (
                <div key={m.org_id} className="rounded-xl border border-line bg-[#fcfdff] p-4">
                  <div className="flex flex-wrap items-center justify-between gap-3">
                    <div className="flex items-center gap-3">
                      <AvatarChip name={m.org_name} />
                      <div>
                        <div className="flex flex-wrap items-center gap-2">
                          <Link className="admin-link-primary" to={`/admin/workspaces/${m.org_id}`}>
                            {m.org_name}
                          </Link>
                          <Badge tone="neutral">{m.plan_name}</Badge>
                          {m.suspended && <Badge tone="bad">Suspended</Badge>}
                        </div>
                        <p className="mt-0.5 text-xs text-muted">Joined {formatDate(m.joined_at)}</p>
                      </div>
                    </div>
                    <div className="flex flex-wrap items-center gap-2 text-xs">
                      <Badge tone="accent">{m.role_label}</Badge>
                      <Badge tone="neutral">{m.effective_permissions.length} permissions</Badge>
                      {(m.role === 'collaborator' || m.role === 'organizer' || m.event_assignments_count > 0) && (
                        <Badge tone="warn">{m.event_assignments_count} assigned events</Badge>
                      )}
                      <Button
                        size="sm"
                        variant="secondary"
                        onClick={() => setExpanded((prev) => ({ ...prev, [m.org_id]: !prev[m.org_id] }))}
                      >
                        {isOpen ? 'Hide permissions' : 'Show permissions'}
                      </Button>
                    </div>
                  </div>
                  {isOpen && (
                    <div className="mt-3 flex flex-wrap gap-1.5 border-t border-line pt-3">
                      {m.effective_permissions.map((perm) => (
                        <span key={perm} className="rounded-md border border-line bg-white px-2 py-0.5 font-mono text-xs text-ink">
                          {perm}
                        </span>
                      ))}
                    </div>
                  )}
                </div>
              )
            })}
            <Pager
              className="mt-2 border-t border-line pt-3 px-0"
              offset={membershipsPage.offset}
              limit={membershipsPage.limit}
              total={membershipsPage.total}
              onPage={membershipsPage.setOffset}
            />
          </div>
        )}
      </Card>

      <Card>
        <h2 className="font-medium">Admin actions on this account</h2>
        <ul role="list" className="mt-3 divide-y divide-line text-sm">
          {actionsPage.items.map((a, i) => (
            <li key={i} className="flex flex-wrap items-center justify-between gap-2 py-2.5 first:pt-0 last:pb-0">
              <div className="flex items-center gap-2">
                <Badge tone="neutral">{a.action.replace('admin.', '').replace(/_/g, ' ')}</Badge>
                <span className="text-ink">{a.reason ?? '—'}</span>
              </div>
              <span className="text-xs text-muted">{formatDateTime(a.at)}</span>
            </li>
          ))}
          {u.admin_actions.length === 0 && <li className="text-sm text-muted">Nothing yet.</li>}
        </ul>
        <Pager
          className="mt-3 border-t border-line pt-3 px-0"
          offset={actionsPage.offset}
          limit={actionsPage.limit}
          total={actionsPage.total}
          onPage={actionsPage.setOffset}
        />
      </Card>

      <ReasonDialog
        platformWide
        open={act === 'accountType'}
        title="Change account type"
        confirm="Save account type"
        busy={mutateType.isPending}
        error={mutateType.error?.message}
        onClose={() => setAct(null)}
        onSubmit={(r) => mutateType.mutate(r)}
      >
        <SelectField label="Account type" value={nextType} onChange={(e) => setNextType(e.target.value as 'photographer' | 'studio' | 'organizer')}>
          <option value="studio">Photography studio (can create workspaces)</option>
          <option value="organizer">Event organiser (can create workspaces)</option>
          <option value="photographer">Photographer (single workspace only)</option>
        </SelectField>
      </ReasonDialog>

      <ReasonDialog
        platformWide
        open={act === 'status'}
        title={u.is_active ? 'Deactivate user account' : 'Reactivate user account'}
        confirm={u.is_active ? 'Deactivate' : 'Reactivate'}
        busy={mutateStatus.isPending}
        error={mutateStatus.error?.message}
        onClose={() => setAct(null)}
        onSubmit={(r) => mutateStatus.mutate(r)}
      >
        <p className="text-sm text-muted">
          {u.is_active
            ? 'Deactivating revokes all active login sessions immediately. Their workspaces and photos are untouched.'
            : 'Reactivating allows the user to sign in again.'}
        </p>
      </ReasonDialog>
    </>
  )
}
