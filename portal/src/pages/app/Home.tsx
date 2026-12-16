import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router'
import { activityApi, dashboardApi } from '../../api/photographer'
import { Alert, Card, Icon, PageHeader, PermissionDenied, SectionHeading, Skeleton } from '../../components/ui'
import type { IconName } from '../../components/ui'
import { describeActivity } from '../../lib/activity'
import { useAccountUsage } from '../../lib/account'
import { dateRange, eventTypeLabel } from '../../lib/events'
import { formatBytes, formatDate, formatDateTime } from '../../lib/format'
import { StatusBadge } from '../../features/events/EventBits'
import { useActiveWorkspace, useWorkspaceProfile } from '../../lib/workspace'

function QuickAction({ to, icon, title, hint }: { to: string; icon: IconName; title: string; hint: string }) {
  return (
    <Link to={to} className="quick-action">
      <Icon name={icon} />
      <span>
        {title}
        <small>{hint}</small>
      </span>
    </Link>
  )
}

export default function Home() {
  const { me, active, can } = useActiveWorkspace()
  const profile = useWorkspaceProfile()
  const canWrite = can('events.write')
  const dash = useQuery({ queryKey: ['dashboard'], queryFn: dashboardApi.get })
  const usage = useAccountUsage()
  const d = dash.data
  const used = usage.data?.organizations.find((o) => o.org_id === active?.org_id)
  const log = useQuery({
    queryKey: ['activity', 'home'],
    queryFn: () => activityApi.list({}),
    enabled: can('activity.view'),
  })
  const first = me?.display_name.split(' ')[0]
  return (
    <>
      <PageHeader
        title={first ? `Welcome back, ${first}` : 'Welcome back'}
        subtitle={active ? `You are working in ${active.org_name} as ${active.role_label ?? active.role}.` : undefined}
      />

      {can('workspace.manage') && profile.data && profile.data.completeness < 100 && (
        <Card className="mb-6">
          <SectionHeading icon="brand" title="Complete your studio profile">
            Your profile is {profile.data.completeness}% complete. A full profile makes your studio easier to
            recognise for clients and teammates.
          </SectionHeading>
          <div
            className="progress-bar"
            role="progressbar"
            aria-label="Studio profile completeness"
            aria-valuemin={0}
            aria-valuemax={100}
            aria-valuenow={profile.data.completeness}
          >
            <span style={{ width: `${profile.data.completeness}%` }} />
          </div>
          <ul className="check-list">
            {profile.data.missing.slice(0, 4).map((m) => (
              <li key={m}>
                <Link to="/app/brand" className="text-brand-700 underline">
                  Add: {m.toLowerCase()}
                </Link>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <section aria-label="Quick actions" className="mb-8">
        <div className="quick-actions">
          {canWrite && <QuickAction to="/app/events/new" icon="plus" title="Create event" hint="Start a new gallery" />}
          {canWrite && (
            <QuickAction
              to={d?.recent_events.find((e) => e.state === 'active') ? `/app/events/${d.recent_events.find((e) => e.state === 'active')!.id}/photos` : '/app/events'}
              icon="upload"
              title="Upload photos"
              hint={d?.recent_events.find((e) => e.state === 'active') ? `To ${d.recent_events.find((e) => e.state === 'active')!.name}` : 'Open an event to add photos'}
            />
          )}
          {can('team.view') && <QuickAction to="/app/team" icon="users" title="Manage team" hint="Invite people and set roles" />}
          <QuickAction
            to={can('workspace.manage') ? '/app/brand' : '/app/settings'}
            icon="settings"
            title="Studio settings"
            hint={can('workspace.manage') ? 'Profile, logo and brand' : 'Your account and notifications'}
          />
        </div>
      </section>

      {dash.error && <Alert className="mb-6">{dash.error.message}</Alert>}

      {d && !canWrite && d.events_total === 0 && active && (
        <PermissionDenied title="No events are assigned to you yet">
          As a {active.role_label ?? active.role} in {active.org_name} you see the events an owner or admin assigns to you.
          When that happens the event appears here and you get a notification.
        </PermissionDenied>
      )}

      {d && (d.events_total > 0 || canWrite) && (
        <section aria-label="Overview" className="mb-8">
          <div className="workspace-metrics">
            {(
              [
                ['Events', d.events_total, `${d.events_active} active · ${d.events_archived} archived${d.galleries_total ? ` · ${d.galleries_total} galler${d.galleries_total === 1 ? 'y' : 'ies'} apart` : ''}`, 'grid'],
                ['Published', d.events_published, `${d.events_unpublished} not published yet`, 'share'],
                ['Photographs', d.photos_total, `${d.photos_ready} ready`, 'photo'],
                [
                  'Storage used',
                  used ? formatBytes(used.total_bytes) : usage.error ? 'Unavailable' : '—',
                  used?.quota_bytes ? `of ${formatBytes(used.quota_bytes)}` : 'No limit set',
                  'storage',
                ],
              ] as const
            ).map(([label, value, note, icon]) => (
              <div className="metric" key={label}>
                <span className="metric-icon">
                  <Icon name={icon} />
                </span>
                <span>
                  <small>{label}</small>
                  <strong>{value}</strong>
                  <small>{note}</small>
                </span>
              </div>
            ))}
          </div>
          {d.guest_activity && (
            <p className="mt-3 text-sm text-muted" aria-label="Guest activity">
              Guests, last {d.guest_activity.days} days: <strong>{d.guest_activity.visits.toLocaleString()}</strong> visits · <strong>{d.guest_activity.searches.toLocaleString()}</strong> searches · <strong>{d.guest_activity.downloads.toLocaleString()}</strong> downloads · <strong>{d.guest_activity.shares.toLocaleString()}</strong> shares. Open an event’s Analytics tab for the detail.
            </p>
          )}
          {(d.uploads_in_progress > 0 || d.photos_processing > 0) && (
            <p className="mt-3 text-sm text-muted" role="status">
              {d.uploads_in_progress > 0 && `${d.uploads_in_progress} upload${d.uploads_in_progress === 1 ? '' : 's'} in progress`}
              {d.uploads_in_progress > 0 && d.photos_processing > 0 && ' · '}
              {d.photos_processing > 0 && `${d.photos_processing} photo${d.photos_processing === 1 ? '' : 's'} being prepared`}
            </p>
          )}
        </section>
      )}

      {d && d.failed_assets.length > 0 && (
        <section aria-label="Needs attention" className="mb-8">
          <Alert tone="warn">
            <strong>
              {d.photos_failed} photo{d.photos_failed === 1 ? '' : 's'} could not be processed.
            </strong>
            <ul className="mt-2 list-disc pl-5">
              {d.failed_assets.map((f) => (
                <li key={f.id}>
                  <Link to={`/app/events/${f.event_id}/processing`} className="underline">
                    {f.filename}
                  </Link>{' '}
                  in {f.event_name}
                  {f.reason ? ` (${f.reason})` : ''}
                </li>
              ))}
            </ul>
          </Alert>
        </section>
      )}

      {dash.isPending && <Skeleton lines={3} />}

      {d && d.recent_events.length > 0 && (
        <section aria-label="Recent events" className="mb-8">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-lg font-semibold">Recent events</h2>
            <Link to="/app/events" className="text-sm text-brand-700 underline">
              All events
            </Link>
          </div>
          <ul className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
            {d.recent_events.slice(0, 3).map((ev) => (
              <li key={ev.id}>
                <Link to={`/app/events/${ev.id}`} className="quick-action">
                  <Icon name="folder" />
                  <span>
                    {ev.name}
                    <small>
                      {[eventTypeLabel(ev.event_type), dateRange(ev, formatDate) ?? 'Date to be confirmed'].filter(Boolean).join(' · ')} ·{' '}
                      {ev.asset_count} photo{ev.asset_count === 1 ? '' : 's'}
                    </small>
                  </span>
                  <StatusBadge ev={ev} />
                </Link>
              </li>
            ))}
          </ul>
        </section>
      )}

      {d && d.upcoming_events.length > 0 && (
        <section aria-label="Upcoming events" className="mb-8">
          <h2 className="mb-3 text-lg font-semibold">Upcoming events</h2>
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {d.upcoming_events.map((ev) => (
              <li key={ev.id} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 text-[15px]">
                <Link to={`/app/events/${ev.id}`} className="font-medium hover:underline">
                  {ev.name}
                </Link>
                <span className="text-sm text-muted">{dateRange(ev, formatDate)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}

      {d && canWrite && d.events_total === 0 && (
        <Card className="mb-8">
          <SectionHeading icon="plus" title="Create your first event">
            An event holds the photos you upload, the albums, your team and the links you share with guests.
          </SectionHeading>
          <Link to="/app/events/new" className="mt-3 inline-block text-brand-700 underline">
            Start the event wizard
          </Link>
        </Card>
      )}

      {can('activity.view') && (
        <section aria-label="Recent activity">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="text-lg font-semibold">Recent activity</h2>
            <Link to="/app/activity" className="text-sm text-brand-700 underline">
              Full activity log
            </Link>
          </div>
          {log.isPending && <Skeleton lines={3} />}
          {log.data?.items.length === 0 && <p className="text-[15px] text-muted">Nothing has happened yet.</p>}
          <ul className="divide-y divide-line rounded-2xl border border-line bg-surface">
            {log.data?.items.slice(0, 5).map((a) => (
              <li key={a.id} className="flex flex-wrap items-baseline justify-between gap-2 px-4 py-3 text-[15px]">
                <span>
                  {describeActivity(a)}
                  {a.event_name && <span className="text-muted"> · {a.event_name}</span>}
                </span>
                <span className="text-sm text-muted">{formatDateTime(a.created_at)}</span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </>
  )
}
