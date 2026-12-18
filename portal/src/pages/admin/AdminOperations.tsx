import { useQuery } from '@tanstack/react-query'
import { useEffect, useState } from 'react'
import { Link } from 'react-router'
import { adminApi } from '../../api/billing'
import { Badge, Button, Card, ErrorState, PageHeader, PageSpinner, StatusDot, useClientPagination } from '../../components/ui'
import { formatBytes, formatDateTime } from '../../lib/format'
import { AdminKpiCard, AdminTableCard, Pager, SearchInput } from './AdminShared'

const AUDIT_PAGE_SIZE = 30

export function AdminOperations() {
  const [q, setQ] = useState('')
  const [term, setTerm] = useState('')
  const [offset, setOffset] = useState(0)
  const [limit, setLimit] = useState(AUDIT_PAGE_SIZE)

  useEffect(() => {
    const t = setTimeout(() => {
      setOffset(0)
      setTerm(q.trim())
    }, 200)
    return () => clearTimeout(t)
  }, [q])

  const ops = useQuery({ queryKey: ['admin', 'operations'], queryFn: adminApi.operations })
  const audit = useQuery({
    queryKey: ['admin', 'audit', term, offset, limit],
    queryFn: () => adminApi.audit({ q: term || undefined, offset, limit }),
  })

  const d = ops.data
  const workersPage = useClientPagination(d?.workers ?? [], 10)
  const onlineWorkers = d ? d.workers.filter((w) => w.online).length : 0
  return (
    <>
      <PageHeader title="Operations & health" subtitle="Worker heartbeats, processing queues, outbox health, storage totals and platform-admin audit log." />
      {ops.isPending && <PageSpinner />}
      {ops.error && <ErrorState message={ops.error.message} onRetry={() => ops.refetch()} />}
      {d && (
        <>
          <div className="admin-kpi-grid">
            <AdminKpiCard
              label="Workers online"
              value={`${onlineWorkers} / ${d.workers.length}`}
              hint={onlineWorkers > 0 ? 'Processing healthy' : 'No active heartbeat'}
              icon="activity"
              tone={onlineWorkers > 0 ? 'good' : 'warn'}
            />
            <AdminKpiCard
              label="Quarantined assets"
              value={d.queue.quarantined_assets}
              hint="Flagged uploads"
              icon="alert"
              tone={d.queue.quarantined_assets > 0 ? 'warn' : 'good'}
            />
            <AdminKpiCard
              label="Pending tombstones"
              value={d.storage.pending_tombstones}
              hint="Queued file deletions"
              icon="trash"
            />
            <AdminKpiCard
              label="Active ZIP exports"
              value={d.storage.active_exports}
              hint="Queued, building or ready"
              icon="download"
            />
            <AdminKpiCard
              label="Desktop uploaders"
              value={d.desktop_devices.active}
              hint={`${d.desktop_devices.revoked} revoked`}
              icon="upload"
            />
          </div>

          <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <div className="flex items-center justify-between">
                <h2 className="font-medium">Background workers</h2>
                <Badge tone={onlineWorkers > 0 ? 'good' : 'warn'}>
                  {onlineWorkers} online
                </Badge>
              </div>
              {d.workers.length === 0 ? (
                <p className="mt-3 text-sm text-muted">No worker heartbeat recorded yet.</p>
              ) : (
                <div className="mt-3 overflow-x-auto">
                  <table className="admin-table">
                    <thead><tr><th>Worker</th><th>Last seen</th><th>State</th></tr></thead>
                    <tbody>
                      {workersPage.items.map((w) => (
                        <tr key={w.worker_id}>
                          <td className="font-mono text-xs">{w.worker_id}</td>
                          <td className="text-xs text-muted">{formatDateTime(w.seen_at)}</td>
                          <td>{w.online ? <StatusDot tone="good">Online</StatusDot> : <StatusDot tone="warn">Stale</StatusDot>}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  <Pager
                    className="mt-2 border-t border-line pt-2 px-0"
                    offset={workersPage.offset}
                    limit={workersPage.limit}
                    total={workersPage.total}
                    onPage={workersPage.setOffset}
                  />
                </div>
              )}
            </Card>

            <Card>
              <div className="flex items-center justify-between">
                <h2 className="font-medium">Email outbox</h2>
                <StatusDot tone={d.mail.configured ? 'good' : 'warn'}>
                  {d.mail.configured ? 'SMTP configured' : 'Not configured'}
                </StatusDot>
              </div>
              {d.mail.problem && <p className="mt-1.5 text-xs text-muted">{d.mail.problem}</p>}
              <div className="mt-4 grid grid-cols-2 gap-2.5 sm:grid-cols-4">
                {Object.entries(d.mail.by_state).map(([st, n]) => (
                  <div key={st} className="rounded-xl border border-line bg-[#fcfdff] px-3 py-2.5">
                    <span className="block text-[11px] font-semibold uppercase tracking-wide text-muted">{st}</span>
                    <strong className="mt-0.5 block text-lg tabular-nums">{n}</strong>
                  </div>
                ))}
                {Object.keys(d.mail.by_state).length === 0 && (
                  <p className="col-span-full text-sm text-muted">No outbox messages recorded.</p>
                )}
              </div>
              {Object.keys(d.mail.failures).length > 0 && (
                <p className="mt-3 text-xs text-rose-700">
                  Failures: {Object.entries(d.mail.failures).map(([c, n]) => `${c} (${n})`).join(' · ')}
                </p>
              )}
            </Card>
          </div>

          <div className="mb-6 grid grid-cols-1 gap-4 lg:grid-cols-2">
            <Card>
              <h2 className="font-medium">Processing queue</h2>
              <div className="mt-3 space-y-2.5 text-sm">
                {Object.entries(d.queue.states ?? {}).map(([kind, states]) => (
                  <div key={kind} className="flex flex-wrap items-center justify-between gap-2 rounded-xl border border-line bg-[#fcfdff] px-3.5 py-2.5">
                    <span className="font-medium text-ink">{kind}</span>
                    <div className="flex flex-wrap gap-1.5">
                      {Object.entries(states).map(([st, n]) => (
                        <Badge key={st} tone={st === 'failed' ? 'bad' : st === 'succeeded' ? 'good' : 'neutral'}>
                          {st}: {n}
                        </Badge>
                      ))}
                    </div>
                  </div>
                ))}
                {Object.keys(d.queue.states ?? {}).length === 0 && <p className="text-sm text-muted">No processing jobs yet.</p>}
                {(d.queue.durations_p50_s != null || d.queue.retried_jobs != null) && (
                  <div className="flex flex-wrap gap-4 border-t border-line pt-3 text-xs text-muted">
                    <span>p50 latency: <strong className="text-ink">{d.queue.durations_p50_s ?? '—'}s</strong></span>
                    <span>p95 latency: <strong className="text-ink">{d.queue.durations_p95_s ?? '—'}s</strong></span>
                    <span>Retried jobs: <strong className="text-ink">{d.queue.retried_jobs ?? 0}</strong></span>
                  </div>
                )}
              </div>
            </Card>

            <Card>
              <h2 className="font-medium">Platform storage by backend & kind</h2>
              {d.storage.by_backend_kind.length === 0 ? (
                <p className="mt-3 text-sm text-muted">No stored objects recorded.</p>
              ) : (
                <div className="mt-3 overflow-x-auto">
                  <table className="admin-table">
                    <thead><tr><th>Backend</th><th>Kind</th><th className="text-right">Objects</th><th className="text-right">Size</th></tr></thead>
                    <tbody>
                      {d.storage.by_backend_kind.map((r) => (
                        <tr key={`${r.backend}-${r.kind}`}>
                          <td className="font-medium">{r.backend}</td>
                          <td><Badge tone="neutral">{r.kind}</Badge></td>
                          <td className="text-right tabular-nums">{r.objects.toLocaleString('en-IN')}</td>
                          <td className="text-right font-medium tabular-nums">{formatBytes(r.bytes)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </Card>
          </div>
        </>
      )}

      <AdminTableCard
        toolbar={
          <>
            <div className="mr-auto">
              <h2 className="font-medium">Platform admin audit log</h2>
              <p className="text-xs text-muted">Every administrative action across workspaces, users, plans and settings.</p>
            </div>
            <SearchInput
              label="Filter action or reason"
              placeholder="Filter action or reason…"
              value={q}
              onChange={setQ}
              onClear={() => setTerm('')}
            />
            {q && (
              <Button size="sm" variant="ghost" onClick={() => { setQ(''); setTerm(''); setOffset(0) }}>
                Reset
              </Button>
            )}
          </>
        }
        footer={
          audit.data && (
            <Pager
              offset={offset}
              limit={limit}
              total={audit.data.total}
              onPage={setOffset}
              pageSizeOptions={[25, 30, 50, 100]}
              onLimitChange={setLimit}
            />
          )
        }
      >
        {audit.isPending ? (
          <div className="p-8"><PageSpinner /></div>
        ) : audit.error ? (
          <div className="p-6"><ErrorState message={audit.error.message} onRetry={() => audit.refetch()} /></div>
        ) : (
          <table className="admin-table">
            <thead><tr><th>When</th><th>Action</th><th>Target</th><th>Actor</th><th>Reason</th></tr></thead>
            <tbody>
              {(audit.data?.items ?? []).map((a) => (
                <tr key={a.id}>
                  <td className="whitespace-nowrap text-xs text-muted">{formatDateTime(a.at)}</td>
                  <td><Badge tone="neutral">{a.action.replace('admin.', '').replace(/_/g, ' ')}</Badge></td>
                  <td>
                    {a.org_id ? (
                      <Link className="admin-link-primary" to={`/admin/workspaces/${a.org_id}`}>
                        {a.org_name ?? a.org_id}
                      </Link>
                    ) : a.object_type === 'user' && a.object_id ? (
                      <Link className="admin-link-primary" to={`/admin/users/${a.object_id}`}>
                        User {a.object_id.slice(0, 8)}
                      </Link>
                    ) : (
                      <span className="text-muted">{a.object_type ?? '—'}</span>
                    )}
                  </td>
                  <td className="text-xs text-muted">{a.actor_email ?? 'CLI'}</td>
                  <td>{a.reason ?? '—'}</td>
                </tr>
              ))}
              {audit.data && audit.data.items.length === 0 && (
                <tr>
                  <td colSpan={5} className="py-10 text-center text-sm text-muted">
                    No admin actions recorded yet.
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
