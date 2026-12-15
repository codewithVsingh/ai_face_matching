import { Link } from 'react-router'
import { Alert, Card, ErrorState, PageHeader, SectionHeading, Skeleton } from '../../components/ui'
import { useAccountUsage } from '../../lib/account'
import { formatBytes } from '../../lib/format'
import { useActiveWorkspace, useWorkspaceProfile } from '../../lib/workspace'

/** What this workspace actually has today. There is no billing engine yet, so nothing here is a price or a plan. */
export default function Subscription() {
  const { active } = useActiveWorkspace()
  const usage = useAccountUsage()
  const profile = useWorkspaceProfile()
  const w = usage.data?.organizations[0]
  return (
    <>
      <PageHeader title="Subscription" subtitle={`Entitlements and usage of ${active?.org_name ?? 'this workspace'}.`} />
      <Alert tone="neutral" className="mb-6">
        Plans, invoices and payments are not part of this version yet. This page only shows what your workspace is
        allowed and using right now.
      </Alert>
      {usage.error && <ErrorState message={usage.error.message} onRetry={() => usage.refetch()} />}
      {usage.isPending && <Skeleton lines={3} />}
      {w && (
        <>
          <div className="stat-row">
            <div className="stat">
              <small>Storage used</small>
              <strong>{formatBytes(w.total_bytes)}</strong>
            </div>
            <div className="stat">
              <small>Storage limit</small>
              <strong>{w.quota_bytes != null ? formatBytes(w.quota_bytes) : 'No limit set'}</strong>
            </div>
            <div className="stat">
              <small>Events</small>
              <strong>{w.event_count}</strong>
            </div>
            <div className="stat">
              <small>Photos</small>
              <strong>{w.photo_count}</strong>
            </div>
            <div className="stat">
              <small>Team members</small>
              <strong>{profile.data?.member_count ?? '—'}</strong>
            </div>
          </div>
          <Card>
            <SectionHeading icon="card" title="Your current entitlements" />
            <ul className="check-list">
              <li>Unlimited team members and events; there is no seat or event limit in this version.</li>
              <li>
                {w.quota_bytes != null
                  ? `Storage is limited to ${formatBytes(w.quota_bytes)}; ${formatBytes(w.available_bytes ?? 0)} is still free.`
                  : 'No storage limit has been configured for this workspace.'}
              </li>
              <li>Face matching is switched on per event, in the event’s settings.</li>
            </ul>
            <p className="mt-4 text-sm text-muted">
              See <Link to="/app/storage" className="text-brand-700 underline">Storage</Link> for the breakdown.
            </p>
          </Card>
        </>
      )}
    </>
  )
}
